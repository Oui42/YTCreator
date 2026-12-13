"""Stage 5 API: thumbnails, the image generator add-on and rough cuts for Premiere."""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import shutil
import uuid
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, Field
from sqlmodel import col, select

from app.agents import broll, rough_cut, thumbnails
from app.api.content import SessionDep, _own_script
from app.core.jobs import PRIORITY_INTERACTIVE, jobs
from app.db.models import Job, RoughCut, Script, Thumbnail, Voiceover
from app.services import thumbs
from app.services.profiles import require_profile

router = APIRouter(prefix="/api")

MAX_UPLOAD_MB = 25
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v", ".mts", ".mxf"}

# ---------------- thumbnails ----------------


class ThumbnailOut(BaseModel):
    id: int
    batch: int
    n: int
    concept: dict[str, Any]
    background: dict[str, Any]
    created_at: Any
    version: str  # changes after re-render (cache key for the image URL)


def _out(t: Thumbnail) -> ThumbnailOut:
    assert t.id is not None
    bg = {k: v for k, v in t.background.items() if k in ("kind", "time_s")}
    return ThumbnailOut(
        id=t.id,
        batch=t.batch,
        n=t.n,
        concept=t.concept,
        background=bg,
        created_at=t.created_at,
        version=Path(t.image_path).stem,
    )


def _own_thumb(session: SessionDep, thumb_id: int) -> Thumbnail:
    p = require_profile(session)
    thumb = session.get(Thumbnail, thumb_id)
    if thumb is None or thumb.profile_id != p.id:
        raise HTTPException(status_code=404, detail="Nie ma takiej miniatury.")
    return thumb


@router.get("/thumbnails/options")
def thumbnail_options() -> dict[str, Any]:
    from app.services import imagegen

    return {
        "layouts": thumbs.LAYOUTS,
        "palettes": {
            k: {"label": p.label, "bg": p.bg, "text": p.text, "accent": p.accent}
            for k, p in thumbs.PALETTES.items()
        },
        "generator": imagegen.status()["ready"],
        "size": [thumbs.WIDTH, thumbs.HEIGHT],
    }


@router.get("/scripts/{script_id}/thumbnails")
def list_thumbnails(script_id: int, session: SessionDep) -> list[ThumbnailOut]:
    _own_script(session, script_id)
    return [_out(t) for t in thumbnails.list_for_script(script_id)]


class BackgroundIn(BaseModel):
    kind: Literal["gradient", "photo", "frame", "generated"] = "gradient"
    path: str | None = Field(default=None, max_length=1000)
    time_s: float | None = Field(default=None, ge=0)


class DesignIn(BaseModel):
    background: BackgroundIn = BackgroundIn()
    title: str | None = Field(default=None, max_length=200)


def _check_background(bg: BackgroundIn) -> dict[str, Any]:
    if bg.kind in ("photo", "frame"):
        if not bg.path or not Path(bg.path).is_file():
            raise HTTPException(status_code=422, detail="Nie znaleziono wskazanego pliku.")
        if bg.kind == "frame" and Path(bg.path).suffix.lower() not in VIDEO_EXT:
            raise HTTPException(status_code=422, detail="To nie wygląda na plik wideo.")
        if bg.kind == "photo":
            try:
                with Image.open(bg.path) as img:
                    img.verify()
            except (UnidentifiedImageError, OSError) as exc:
                raise HTTPException(
                    status_code=422, detail="Tego pliku nie da się otworzyć jako obrazu."
                ) from exc
    if bg.kind == "generated":
        from app.services import imagegen

        if not imagegen.status()["ready"]:
            raise HTTPException(status_code=409, detail="Generator obrazów nie jest zainstalowany.")
    return bg.model_dump(exclude_none=True)


@router.post("/scripts/{script_id}/thumbnails")
async def design_thumbnails(script_id: int, body: DesignIn, session: SessionDep) -> Job:
    script = _own_script(session, script_id)
    if not script.draft_md.strip():
        raise HTTPException(status_code=409, detail="Scenariusz jest jeszcze pusty.")
    if jobs.active("thumbnails", script.profile_id):
        raise HTTPException(status_code=409, detail="AI już projektuje miniatury.")
    background = _check_background(body.background)
    title = body.title

    async def fn(ctx: Any) -> dict[str, Any]:
        return await thumbnails.design_thumbnails(ctx, script_id, background, title)

    label = f"Miniatury: {script.title[:50]}"
    return jobs.submit("thumbnails", label, fn, script.profile_id, PRIORITY_INTERACTIVE, ref_id=script_id)


class ThumbnailEdit(BaseModel):
    headline: str | None = Field(default=None, max_length=80)
    subline: str | None = Field(default=None, max_length=60)
    accent_word: str | None = Field(default=None, max_length=40)
    layout: str | None = None
    palette: str | None = None
    badge: str | None = Field(default=None, max_length=20)
    uppercase: bool | None = None


@router.put("/thumbnails/{thumb_id}")
def edit_thumbnail(thumb_id: int, body: ThumbnailEdit, session: SessionDep) -> ThumbnailOut:
    _own_thumb(session, thumb_id)
    changes = body.model_dump(exclude_none=True)
    if "layout" in changes and changes["layout"] not in thumbs.LAYOUTS:
        raise HTTPException(status_code=422, detail="Nieznany układ.")
    if "palette" in changes and changes["palette"] not in thumbs.PALETTES:
        raise HTTPException(status_code=422, detail="Nieznana paleta.")
    try:
        return _out(thumbnails.rerender(thumb_id, changes))
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=f"Nie udało się wyrenderować: {exc}") from exc


@router.delete("/thumbnails/{thumb_id}")
def delete_thumbnail(thumb_id: int, session: SessionDep) -> dict[str, bool]:
    thumb = _own_thumb(session, thumb_id)
    Path(thumb.image_path).unlink(missing_ok=True)
    session.delete(thumb)
    session.commit()
    return {"ok": True}


@router.get("/thumbnails/{thumb_id}/image")
def thumbnail_image(
    thumb_id: int,
    session: SessionDep,
    size: Literal["preview", "full"] = "preview",
    format: Literal["png", "jpg"] = "png",  # noqa: A002 — query parameter name
    v: str | None = Query(default=None),  # cache buster, ignored
) -> Response:
    thumb = _own_thumb(session, thumb_id)
    path = Path(thumb.image_path)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Plik miniatury zniknął — wyrenderuj ją ponownie.")
    with Image.open(path) as opened:
        img = thumbs.ensure_rgb(opened.copy())
    if size == "preview":
        img = thumbs.preview(img)
    buf = io.BytesIO()
    if format == "jpg":
        img.save(buf, "JPEG", quality=92, optimize=True)  # YouTube accepts thumbnails up to 2 MB
    else:
        img.save(buf, "PNG", optimize=size == "full")
    media = "image/jpeg" if format == "jpg" else "image/png"
    headers = {"Cache-Control": "max-age=31536000, immutable"} if v else {}
    return Response(content=buf.getvalue(), media_type=media, headers=headers)


class UploadIn(BaseModel):
    filename: str = Field(max_length=300)
    content_b64: str


@router.post("/thumbnails/upload")
def upload_photo(body: UploadIn) -> dict[str, str]:
    """Browser mode: the photo comes as base64 (the desktop program passes a file path instead)."""
    try:
        data = base64.b64decode(body.content_b64, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Uszkodzony plik.") from exc
    if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(status_code=413, detail=f"Zdjęcie może mieć najwyżej {MAX_UPLOAD_MB} MB.")
    try:
        with Image.open(io.BytesIO(data)) as opened:
            img = thumbs.ensure_rgb(opened.copy())
    except (UnidentifiedImageError, OSError) as exc:
        raise HTTPException(status_code=422, detail="Tego pliku nie da się otworzyć jako obrazu.") from exc
    folder = thumbnails.thumbs_dir() / "uploads"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{uuid.uuid4().hex}.png"
    img.save(path)
    return {"path": str(path)}


class FrameIn(BaseModel):
    path: str = Field(max_length=1000)
    time_s: float | None = Field(default=None, ge=0)


@router.post("/thumbnails/frame")
def frame_preview(body: FrameIn) -> dict[str, Any]:
    """A frame from a local recording (the sharpest one when no time is given), as a small preview."""
    path = Path(body.path)
    if not path.is_file() or path.suffix.lower() not in VIDEO_EXT:
        raise HTTPException(status_code=422, detail="Nie znaleziono pliku wideo.")
    try:
        img, t = thumbs.video_frame(path, body.time_s)
    except Exception as exc:  # noqa: BLE001 — unsupported codec etc.
        raise HTTPException(status_code=422, detail=f"Nie udało się odczytać nagrania: {exc}") from exc
    buf = io.BytesIO()
    thumbs.preview(img).save(buf, "JPEG", quality=85)
    return {
        "time_s": round(t, 2),
        "image": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode(),
    }


# ---------------- image generator add-on ----------------


@router.get("/imagegen")
def imagegen_status() -> dict[str, Any]:
    from app.services import imagegen

    return imagegen.status() | {"installing": jobs.active("imagegen") is not None}


class ImagegenIn(BaseModel):
    model: Literal["sdxl", "sdxl-turbo"] = "sdxl"


@router.post("/imagegen/install")
async def install_imagegen(body: ImagegenIn) -> Job:
    from app.core.hardware import detect_hardware
    from app.services import imagegen

    if jobs.active("imagegen"):
        raise HTTPException(status_code=409, detail="Dodatek już się instaluje.")
    if not imagegen.status()["supported"]:
        raise HTTPException(
            status_code=422, detail="Dodatek jest na razie dostępny tylko w systemie Windows."
        )
    gpu = detect_hardware().best_gpu
    cuda = bool(gpu and gpu.vendor == "nvidia")
    model = body.model

    async def fn(ctx: Any) -> dict[str, Any]:
        return await imagegen.install(ctx, model, cuda)

    return jobs.submit("imagegen", "Instalacja generatora obrazów", fn)


@router.delete("/imagegen")
def remove_imagegen() -> dict[str, bool]:
    from app.services import imagegen

    if jobs.active("imagegen") or jobs.active("thumbnails"):
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się bieżące zadanie.")
    imagegen.remove()
    return {"ok": True}


# ---------------- rough cuts (Premiere) ----------------

AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac"}


class RoughCutOut(BaseModel):
    id: int
    script_id: int | None
    script_title: str | None
    source_path: str
    source_name: str
    status: str
    settings: dict[str, Any]
    media: dict[str, Any]
    result: dict[str, Any]
    broll: dict[str, Any]
    xml_path: str
    created_at: Any


def _cut_out(session: SessionDep, cut: RoughCut) -> RoughCutOut:
    assert cut.id is not None
    script = session.get(Script, cut.script_id) if cut.script_id else None
    return RoughCutOut(
        id=cut.id,
        script_id=cut.script_id,
        script_title=script.title if script else None,
        source_path=cut.source_path,
        source_name=Path(cut.source_path).name,
        status=cut.status,
        settings=cut.settings,
        media=cut.media,
        result={k: v for k, v in (cut.result or {}).items() if k != "words"},
        broll=cut.broll or {},
        xml_path=cut.xml_path,
        created_at=cut.created_at,
    )


def _own_cut(session: SessionDep, cut_id: int) -> RoughCut:
    p = require_profile(session)
    cut = session.get(RoughCut, cut_id)
    if cut is None or cut.profile_id != p.id:
        raise HTTPException(status_code=404, detail="Nie ma takiego montażu.")
    return cut


@router.get("/roughcuts/defaults")
def rough_cut_defaults(session: SessionDep) -> dict[str, Any]:
    return rough_cut.defaults(require_profile(session))


@router.get("/roughcuts")
def list_rough_cuts(session: SessionDep, script_id: int | None = None) -> list[RoughCutOut]:
    p = require_profile(session)
    q = select(RoughCut).where(RoughCut.profile_id == p.id)
    if script_id is not None:
        q = q.where(RoughCut.script_id == script_id)
    rows = session.exec(q.order_by(col(RoughCut.id).desc()).limit(50)).all()
    return [_cut_out(session, c) for c in rows]


class RoughCutIn(BaseModel):
    source_path: str = Field(min_length=3, max_length=1000)
    script_id: int | None = None
    max_pause_s: float | None = Field(default=None, ge=0.1, le=3.0)
    padding_s: float | None = Field(default=None, ge=0.0, le=0.5)
    remove_retakes: bool = True
    use_asr: bool = True


@router.post("/roughcuts")
async def create_rough_cut(body: RoughCutIn, session: SessionDep) -> Job:
    p = require_profile(session)
    assert p.id is not None
    source = Path(body.source_path.strip().strip('"'))
    if source.suffix.lower() not in VIDEO_EXT | AUDIO_EXT:
        raise HTTPException(status_code=422, detail="Wybierz plik nagrania (np. MP4, MOV, MKV albo WAV).")
    if not await asyncio.to_thread(source.is_file):
        raise HTTPException(status_code=422, detail="Nie znalazłem tego pliku.")
    if body.script_id is not None:
        _own_script(session, body.script_id)
    settings = {
        k: v
        for k, v in {
            "max_pause_s": body.max_pause_s,
            "padding_s": body.padding_s,
            "remove_retakes": body.remove_retakes,
            "use_asr": body.use_asr,
        }.items()
        if v is not None
    }
    cut = RoughCut(profile_id=p.id, script_id=body.script_id, source_path=str(source), settings=settings)
    session.add(cut)
    session.commit()
    session.refresh(cut)
    cut_id = cut.id
    assert cut_id is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        return await rough_cut.run_rough_cut(ctx, cut_id)

    return jobs.submit(
        "roughcut",
        f"Wstępny montaż: {source.name}",
        fn,
        profile_id=p.id,
        priority=PRIORITY_INTERACTIVE,
        ref_id=cut_id,
    )


@router.get("/roughcuts/{cut_id}")
def get_rough_cut(cut_id: int, session: SessionDep) -> RoughCutOut:
    return _cut_out(session, _own_cut(session, cut_id))


def _download_name(session: SessionDep, cut: RoughCut, ext: str) -> str:
    script = session.get(Script, cut.script_id) if cut.script_id else None
    base = rough_cut._slug(script.title if script else Path(cut.source_path).stem)
    return f"{base}-montaz.{ext}"


@router.get("/roughcuts/{cut_id}/xml")
def rough_cut_xml(cut_id: int, session: SessionDep) -> Response:
    cut = _own_cut(session, cut_id)
    path = Path(cut.xml_path) if cut.xml_path else None
    if cut.status != "done" or path is None or not path.is_file():
        raise HTTPException(status_code=409, detail="Montaż nie jest jeszcze gotowy.")
    name = _download_name(session, cut, "xml")
    return Response(
        path.read_bytes(),
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.get("/roughcuts/{cut_id}/shotlist")
def rough_cut_shot_list(cut_id: int, session: SessionDep) -> Response:
    cut = _own_cut(session, cut_id)
    script = session.get(Script, cut.script_id) if cut.script_id else None
    title = script.title if script else Path(cut.source_path).name
    name = _download_name(session, cut, "md")
    return Response(
        rough_cut.shot_list_markdown(cut, title),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.delete("/roughcuts/{cut_id}")
def delete_rough_cut(cut_id: int, session: SessionDep) -> dict[str, bool]:
    cut = _own_cut(session, cut_id)
    if cut.status == "processing" and jobs.active("roughcut", cut.profile_id):
        raise HTTPException(status_code=409, detail="Poczekaj, aż montaż się skończy, albo go anuluj.")
    if jobs.active("broll", cut.profile_id):
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się przygotowanie przebitek.")
    if cut.xml_path:
        Path(cut.xml_path).unlink(missing_ok=True)
    assert cut.id is not None
    shutil.rmtree(broll.broll_dir(cut.id), ignore_errors=True)
    for vo in session.exec(select(Voiceover).where(Voiceover.rough_cut_id == cut.id)):
        vo.rough_cut_id = None  # stage 7: the voice-over stays, it can make a new timeline
        session.add(vo)
    session.flush()
    session.delete(cut)
    session.commit()
    return {"ok": True}


# ---------------- b-roll (stage 6) ----------------


def _broll_job(session: SessionDep, cut: RoughCut, title: str, fn: Any) -> Job:
    if jobs.active("broll", cut.profile_id):
        raise HTTPException(status_code=409, detail="Przebitki już się przygotowują — poczekaj chwilę.")
    return jobs.submit(
        "broll", title, fn, profile_id=cut.profile_id, priority=PRIORITY_INTERACTIVE, ref_id=cut.id
    )


@router.post("/roughcuts/{cut_id}/broll")
async def plan_broll(cut_id: int, session: SessionDep) -> Job:
    cut = _own_cut(session, cut_id)
    if cut.status != "done":
        raise HTTPException(status_code=409, detail="Najpierw musi się skończyć wstępny montaż.")
    if cut.script_id is None:
        raise HTTPException(
            status_code=422, detail="Przebitki dobieram do scenariusza — wybierz montaż ze scenariuszem."
        )

    async def fn(ctx: Any) -> dict[str, Any]:
        return await broll.plan_broll(ctx, cut_id)

    return _broll_job(session, cut, "Przebitki do montażu", fn)


def _broll_item(cut: RoughCut, n: int) -> dict[str, Any]:
    item: dict[str, Any] | None = next(
        (it for it in (cut.broll or {}).get("items") or [] if it["n"] == n), None
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Nie ma takiej przebitki.")
    return item


@router.get("/roughcuts/{cut_id}/broll/{n}/image")
def broll_image(
    cut_id: int, n: int, session: SessionDep, size: Literal["full", "small"] = "small"
) -> Response:
    item = _broll_item(_own_cut(session, cut_id), n)
    path = Path(item.get("preview") or item.get("file") or "")  # a clip from a video: its frame
    if item.get("status") != "ready" or path.suffix.lower() not in broll.IMAGE_EXT or not path.is_file():
        raise HTTPException(status_code=404, detail="Ta przebitka nie ma obrazu.")
    if size == "full":
        return Response(path.read_bytes(), media_type="image/png")
    img = Image.open(path)
    img.thumbnail((480, 270))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=82)
    return Response(buf.getvalue(), media_type="image/jpeg", headers={"Cache-Control": "no-cache"})


class BrollRedoIn(BaseModel):
    kind: Literal["web_page", "graphic", "screen_program", "photo", "video"] | None = None
    at: float | None = Field(default=None, ge=0)  # source video: start of the clip / the frame (seconds)
    mode: Literal["clip", "frame"] | None = None


@router.post("/roughcuts/{cut_id}/broll/{n}/redo")
async def redo_broll(cut_id: int, n: int, body: BrollRedoIn, session: SessionDep) -> Job:
    cut = _own_cut(session, cut_id)
    _broll_item(cut, n)

    async def fn(ctx: Any) -> dict[str, Any]:
        return await broll.redo_item(ctx, cut_id, n, body.kind, body.at, body.mode)

    return _broll_job(session, cut, f"Przebitka {n} od nowa", fn)


@router.delete("/roughcuts/{cut_id}/broll/{n}")
async def delete_broll(cut_id: int, n: int, session: SessionDep) -> RoughCutOut:
    cut = _own_cut(session, cut_id)
    _broll_item(cut, n)
    if jobs.active("broll", cut.profile_id):
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się przygotowanie przebitek.")
    await broll.remove_item(cut_id, n)
    session.refresh(cut)
    return _cut_out(session, cut)


class FolderIn(BaseModel):
    folder: str = Field(min_length=3, max_length=1000)


@router.post("/roughcuts/{cut_id}/broll/files")
async def attach_broll_files(cut_id: int, body: FolderIn, session: SessionDep) -> dict[str, Any]:
    cut = _own_cut(session, cut_id)
    if not (cut.broll or {}).get("items"):
        raise HTTPException(status_code=409, detail="Najpierw zaplanuj przebitki.")
    folder = Path(body.folder.strip().strip('"'))
    if not await asyncio.to_thread(folder.is_dir):
        raise HTTPException(status_code=422, detail="Nie znalazłem tego folderu.")
    got = await broll.attach_folder(cut_id, folder)
    session.refresh(cut)
    return {"matched": got, "cut": _cut_out(session, cut)}


@router.get("/roughcuts/{cut_id}/broll/todo")
def broll_todo(cut_id: int, session: SessionDep) -> Response:
    cut = _own_cut(session, cut_id)
    script = session.get(Script, cut.script_id) if cut.script_id else None
    title = script.title if script else Path(cut.source_path).name
    name = _download_name(session, cut, "md").replace("-montaz.", "-przebitki.")
    return Response(
        broll.todo_markdown(cut.broll or {}, title),
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


PANEL_DIR = Path(__file__).resolve().parent.parent / "premiere_panel"


def panel_package() -> bytes:
    """The Premiere panel as a .ccx (a zip with manifest.json at the top)."""
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(PANEL_DIR.rglob("*")):
            if f.is_file() and "__pycache__" not in f.parts:
                z.write(f, f.relative_to(PANEL_DIR).as_posix())
    return buf.getvalue()


@router.get("/premiere/panel")
def premiere_panel() -> Response:
    if not (PANEL_DIR / "manifest.json").is_file():
        raise HTTPException(status_code=404, detail="Brak plików panelu w tej instalacji.")
    return Response(
        panel_package(),
        media_type="application/octet-stream",
        headers={"Content-Disposition": 'attachment; filename="YTCreator-Premiere.ccx"'},
    )
