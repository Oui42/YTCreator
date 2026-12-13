"""Stage 7 API: the creator's voice (add-on, consent, reference sample), voice-overs and avatars."""

from __future__ import annotations

import asyncio
import base64
import binascii
import shutil
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlmodel import col, select

from app.agents import voiceover as vo_agent
from app.api.content import SessionDep, _own_script
from app.core.jobs import PRIORITY_INTERACTIVE, jobs
from app.db.models import ChannelProfile, Job, OwnVideo, RoughCut, Voiceover
from app.db.session import get_engine
from app.services import ai_runtime as rt
from app.services import avatar as av
from app.services import speech_text as stx
from app.services import voice as vc
from app.services.profiles import require_profile

router = APIRouter(prefix="/api")

MAX_UPLOAD_MB = 60
AVATAR_PUBLIC = ("status", "error", "source_name", "duration", "start_s", "end_s", "youtube_id")
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".webm"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".m4v"}


def _profile_id(session: SessionDep) -> int:
    p = require_profile(session)
    assert p.id is not None
    return p.id


def _save_voice(profile_id: int, voice: dict[str, Any]) -> None:
    from sqlmodel import Session

    with Session(get_engine()) as s:
        p = s.get(ChannelProfile, profile_id)
        assert p is not None
        p.voice = voice
        s.add(p)
        s.commit()


def _voice_of(profile_id: int) -> dict[str, Any]:
    from sqlmodel import Session

    with Session(get_engine()) as s:
        p = s.get(ChannelProfile, profile_id)
        assert p is not None
        return dict(p.voice or {})


def _busy(profile_id: int) -> None:
    if jobs.active("voice", profile_id) or jobs.active("voice-install"):
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się bieżące zadanie głosu.")


# ---------------- add-on and voice ----------------


@router.get("/voice")
def voice_status(session: SessionDep) -> dict[str, Any]:
    p = require_profile(session)
    return {
        "addon": vc.status() | {"installing": jobs.active("voice-install") is not None},
        "avatar": av.status() | {"installing": jobs.active("avatar-install") is not None},
        "voice": vc.public(p.voice),
        "busy": jobs.active("voice", p.id) is not None,
        "preview": (vc.voice_dir(p.id or 0) / "odsluch.wav").is_file(),
    }


@router.post("/voice/install")
async def install_voice() -> Job:
    from app.core.hardware import detect_hardware

    if jobs.active("voice-install"):
        raise HTTPException(status_code=409, detail="Dodatek już się instaluje.")
    if not vc.status()["supported"]:
        raise HTTPException(
            status_code=422, detail="Dodatek jest na razie dostępny tylko w systemie Windows."
        )
    gpu = detect_hardware().best_gpu
    cuda = bool(gpu and gpu.vendor == "nvidia")

    async def fn(ctx: Any) -> dict[str, Any]:
        return await vc.install(ctx, cuda)

    return jobs.submit("voice-install", "Instalacja dodatku „Głos i avatar”", fn)


@router.delete("/voice/addon")
def remove_voice_addon() -> dict[str, bool]:
    if jobs.active("voice-install") or jobs.active("voice") or jobs.active("imagegen"):
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się bieżące zadanie.")
    rt.remove()
    return {"ok": True}


@router.post("/voice/consent/phrase")
def new_consent_phrase(session: SessionDep) -> dict[str, Any]:
    p = require_profile(session)
    pending = vc.consent_phrase(p.name)
    p.voice = {**(p.voice or {}), "pending": pending}
    session.add(p)
    session.commit()
    return {"text": pending["text"]}


class RecordingIn(BaseModel):
    """A recording: a local file path (desktop program) or the file itself as base64 (microphone, browser)."""

    path: str | None = Field(default=None, max_length=1000)
    filename: str = Field(default="nagranie.webm", max_length=300)
    content_b64: str | None = None
    start_s: float = Field(default=0.0, ge=0, le=36_000)


def _recording(profile_id: int, body: RecordingIn) -> Path:
    if body.content_b64:
        try:
            data = base64.b64decode(body.content_b64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=422, detail="Uszkodzony plik.") from exc
        if len(data) > MAX_UPLOAD_MB * 1024 * 1024:
            raise HTTPException(status_code=413, detail=f"Plik może mieć najwyżej {MAX_UPLOAD_MB} MB.")
        ext = Path(body.filename).suffix.lower() or ".webm"
        if ext not in AUDIO_EXT | VIDEO_EXT:
            raise HTTPException(
                status_code=422, detail="Wybierz plik dźwiękowy (np. WAV, MP3) albo nagranie."
            )
        folder = vc.voice_dir(profile_id) / "uploads"
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{uuid.uuid4().hex}{ext}"
        path.write_bytes(data)
        return path
    path = Path((body.path or "").strip().strip('"'))
    if not body.path or path.suffix.lower() not in AUDIO_EXT | VIDEO_EXT or not path.is_file():
        raise HTTPException(status_code=422, detail="Nie znalazłem pliku nagrania.")
    return path


def _need_addon() -> None:
    if not rt.component_ready(vc.COMPONENT):
        raise HTTPException(status_code=409, detail="Najpierw zainstaluj dodatek „Głos i avatar”.")


@router.post("/voice/consent")
async def verify_consent(body: RecordingIn, session: SessionDep) -> Job:
    pid = _profile_id(session)
    _need_addon()
    _busy(pid)
    if not ((require_profile(session).voice or {}).get("pending") or {}).get("text"):
        raise HTTPException(status_code=409, detail="Najpierw wylosuj zdanie zgody.")
    recording = await asyncio.to_thread(_recording, pid, body)

    async def fn(ctx: Any) -> dict[str, Any]:
        voice = await vc.verify_consent(ctx, pid, _voice_of(pid), recording)
        _save_voice(pid, voice)
        return vc.public(voice)

    return jobs.submit("voice", "Sprawdzenie zgody na klonowanie głosu", fn, pid, PRIORITY_INTERACTIVE)


class OwnVideoRefIn(BaseModel):
    own_video_id: int
    start_s: float = Field(default=60.0, ge=0, le=36_000)


@router.post("/voice/reference")
async def set_reference(body: RecordingIn, session: SessionDep) -> Job:
    pid = _profile_id(session)
    _need_addon()
    _busy(pid)
    recording = await asyncio.to_thread(_recording, pid, body)
    start = body.start_s

    async def fn(ctx: Any) -> dict[str, Any]:
        voice = await vc.set_reference(ctx, pid, _voice_of(pid), recording, "file", start)
        _save_voice(pid, voice)
        return vc.public(voice)

    return jobs.submit("voice", "Nowa próbka głosu", fn, pid, PRIORITY_INTERACTIVE)


@router.post("/voice/reference/own-video")
async def set_reference_from_video(body: OwnVideoRefIn, session: SessionDep) -> Job:
    from app.services import asr

    pid = _profile_id(session)
    _need_addon()
    _busy(pid)
    video = session.get(OwnVideo, body.own_video_id)
    if video is None or video.profile_id != pid:
        raise HTTPException(status_code=404, detail="Nie ma takiego filmu na Twoim kanale.")
    youtube_id, start = video.youtube_id, body.start_s

    async def fn(ctx: Any) -> dict[str, Any]:
        ctx.progress(0.02, "Pobieram dźwięk filmu…", force=True)
        folder = vc.voice_dir(pid) / "uploads" / youtube_id
        folder.mkdir(parents=True, exist_ok=True)
        audio = await asyncio.to_thread(asr.fetch_audio, youtube_id, folder)
        if audio is None:
            raise RuntimeError("Nie udało się pobrać dźwięku tego filmu.")
        voice = await vc.set_reference(ctx, pid, _voice_of(pid), audio, f"youtube:{youtube_id}", start)
        _save_voice(pid, voice)
        return vc.public(voice)

    return jobs.submit("voice", "Próbka głosu z Twojego filmu", fn, pid, PRIORITY_INTERACTIVE)


@router.get("/voice/reference/audio")
def reference_audio(session: SessionDep) -> FileResponse:
    p = require_profile(session)
    path = Path(((p.voice or {}).get("reference") or {}).get("path") or "")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Nie ma jeszcze próbki głosu.")
    return FileResponse(path, media_type="audio/wav")


@router.get("/voice/preview/audio")
def preview_audio(session: SessionDep) -> FileResponse:
    path = vc.voice_dir(_profile_id(session)) / "odsluch.wav"
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Nie ma jeszcze odsłuchu.")
    return FileResponse(path, media_type="audio/wav")


class VoiceSettingsIn(BaseModel):
    exaggeration: float = Field(default=0.5, ge=0.25, le=1.5)
    cfg_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    temperature: float = Field(default=0.8, ge=0.3, le=1.2)
    lexicon: dict[str, str] | None = None


@router.put("/voice/settings")
def save_voice_settings(body: VoiceSettingsIn, session: SessionDep) -> dict[str, Any]:
    p = require_profile(session)
    voice = dict(p.voice or {})
    voice["settings"] = {
        "exaggeration": body.exaggeration,
        "cfg_weight": body.cfg_weight,
        "temperature": body.temperature,
    }
    if body.lexicon is not None:
        voice["lexicon"] = {
            k.strip()[:60]: v.strip()[:120] for k, v in body.lexicon.items() if k.strip() and v.strip()
        }
    p.voice = voice
    session.add(p)
    session.commit()
    return vc.public(voice)


@router.get("/voice/lexicon/default")
def default_lexicon() -> dict[str, str]:
    return dict(stx.DEFAULT_LEXICON)


@router.delete("/voice")
def forget_voice(session: SessionDep) -> dict[str, bool]:
    """The creator withdraws consent: the recordings, the sample and the voice data are deleted."""
    p = require_profile(session)
    assert p.id is not None
    _busy(p.id)
    vc.forget(p.id)
    keep = {k: v for k, v in (p.voice or {}).items() if k in ("lexicon", "settings")}
    p.voice = keep
    session.add(p)
    session.commit()
    return {"ok": True}


# ---------------- voice-overs ----------------


class VoiceoverOut(BaseModel):
    id: int
    script_id: int
    status: str
    settings: dict[str, Any]
    result: dict[str, Any]
    avatar: dict[str, Any]
    rough_cut_id: int | None
    error: str
    created_at: Any


def _vo_out(v: Voiceover) -> VoiceoverOut:
    assert v.id is not None
    result = {k: v2 for k, v2 in (v.result or {}).items() if k in ("duration", "chars", "timings")}
    avatar = {k: v2 for k, v2 in (v.avatar or {}).items() if k in AVATAR_PUBLIC}
    return VoiceoverOut(
        id=v.id,
        script_id=v.script_id,
        status=v.status,
        settings=v.settings,
        result=result,
        avatar=avatar,
        rough_cut_id=v.rough_cut_id,
        error=v.error,
        created_at=v.created_at,
    )


def _own_vo(session: SessionDep, vo_id: int) -> Voiceover:
    p = require_profile(session)
    vo = session.get(Voiceover, vo_id)
    if vo is None or vo.profile_id != p.id:
        raise HTTPException(status_code=404, detail="Nie ma takiego lektora.")
    return vo


@router.get("/scripts/{script_id}/speech")
def speech_plan(script_id: int, session: SessionDep) -> dict[str, Any]:
    """What the voice-over will read (after pronunciation rules) and roughly how long it takes."""
    p = require_profile(session)
    script = _own_script(session, script_id)
    chunks = vo_agent.plan(p, script)
    chars = sum(len(c.spoken) for c in chunks)
    return {
        "chunks": [c.to_dict() for c in chunks],
        "chars": chars,
        "estimated_s": round(chars / 14.0 + sum(c.pause_after for c in chunks), 1),
        "outline": (script.options or {}).get("mode") == "outline",
        "pause_s": vo_agent.pause_s(p),
    }


@router.get("/scripts/{script_id}/voiceovers")
def list_voiceovers(script_id: int, session: SessionDep) -> list[VoiceoverOut]:
    _own_script(session, script_id)
    rows = session.exec(
        select(Voiceover).where(Voiceover.script_id == script_id).order_by(col(Voiceover.id).desc())
    ).all()
    return [_vo_out(v) for v in rows]


def _need_voice(p: ChannelProfile) -> None:
    _need_addon()
    if not vc.ready(p.voice):
        raise HTTPException(status_code=409, detail="Najpierw nagraj zgodę i próbkę głosu.")


@router.post("/scripts/{script_id}/voice-preview")
async def voice_preview(script_id: int, session: SessionDep) -> Job:
    p = require_profile(session)
    assert p.id is not None
    script = _own_script(session, script_id)
    _need_voice(p)
    _busy(p.id)
    pid, sid = p.id, script.id
    assert sid is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        return await vo_agent.preview(ctx, pid, sid)

    return jobs.submit("voice", "Odsłuch lektora", fn, pid, PRIORITY_INTERACTIVE, ref_id=sid)


@router.post("/scripts/{script_id}/voiceovers")
async def create_voiceover(script_id: int, session: SessionDep) -> Job:
    p = require_profile(session)
    assert p.id is not None
    script = _own_script(session, script_id)
    _need_voice(p)
    _busy(p.id)
    if not vo_agent.plan(p, script):
        raise HTTPException(status_code=422, detail="Scenariusz nie ma tekstu do przeczytania.")
    assert script.id is not None
    vo = vo_agent.new_record(p.id, script.id)
    session.add(vo)
    session.commit()
    session.refresh(vo)
    vo_id = vo.id
    assert vo_id is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        return await vo_agent.generate(ctx, vo_id)

    return jobs.submit("voice", f"Lektor: {script.title[:60]}", fn, p.id, PRIORITY_INTERACTIVE, ref_id=vo_id)


@router.get("/voiceovers/{vo_id}")
def get_voiceover(vo_id: int, session: SessionDep) -> VoiceoverOut:
    return _vo_out(_own_vo(session, vo_id))


@router.get("/voiceovers/{vo_id}/audio")
def voiceover_audio(vo_id: int, session: SessionDep) -> FileResponse:
    vo = _own_vo(session, vo_id)
    path = Path(vo.audio_path)
    if vo.status != "done" or not path.is_file():
        raise HTTPException(status_code=409, detail="Lektor nie jest jeszcze gotowy.")
    return FileResponse(path, media_type="audio/wav", filename=f"lektor-{vo_id}.wav")


@router.get("/voiceovers/{vo_id}/srt")
def voiceover_srt(vo_id: int, session: SessionDep) -> Response:
    vo = _own_vo(session, vo_id)
    path = Path((vo.result or {}).get("srt_path") or "")
    if not path.is_file():
        raise HTTPException(status_code=409, detail="Napisy nie są jeszcze gotowe.")
    return Response(
        path.read_bytes(),
        media_type="application/x-subrip",
        headers={"Content-Disposition": f'attachment; filename="lektor-{vo_id}.srt"'},
    )


@router.delete("/voiceovers/{vo_id}")
def delete_voiceover(vo_id: int, session: SessionDep) -> dict[str, bool]:
    vo = _own_vo(session, vo_id)
    if vo.status == "processing" and jobs.active("voice", vo.profile_id):
        raise HTTPException(status_code=409, detail="Poczekaj, aż lektor się skończy, albo go anuluj.")
    cut = session.get(RoughCut, vo.rough_cut_id) if vo.rough_cut_id else None
    if cut is not None:  # the timeline plays the voice-over's files: it goes too
        from app.agents import broll

        if jobs.active("broll", vo.profile_id):
            raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się przygotowanie przebitek.")
        if cut.xml_path:
            Path(cut.xml_path).unlink(missing_ok=True)
        assert cut.id is not None
        shutil.rmtree(broll.broll_dir(cut.id), ignore_errors=True)
        vo.rough_cut_id = None
        session.add(vo)
        session.flush()
        session.delete(cut)
    vo_agent.remove(vo_id)
    session.delete(vo)
    session.commit()
    return {"ok": True}


# ---------------- avatar (stage 7c, experiment) ----------------


@router.post("/voice/avatar/install")
async def install_avatar() -> Job:
    if jobs.active("avatar-install") or jobs.active("voice-install"):
        raise HTTPException(status_code=409, detail="Dodatek już się instaluje.")
    _need_addon()

    async def fn(ctx: Any) -> dict[str, Any]:
        return await av.install(ctx)

    return jobs.submit("avatar-install", "Pobieranie modelu avatara", fn)


class TryIn(BaseModel):
    text: str = Field(min_length=1, max_length=vo_agent.TRY_MAX_CHARS)
    avatar: bool = False
    source_path: str = Field(default="", max_length=1000)
    youtube_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{11}$")
    start_s: float = Field(default=0.0, ge=0, le=36_000)
    end_s: float = Field(default=0.0, ge=0, le=36_000)


async def _face_source(
    session: Any, p: ChannelProfile, youtube_id: str | None, source_path: str
) -> Path | None:
    """The creator's own face only: a channel video of theirs or a local recording."""
    if youtube_id:
        own = {v.youtube_id for v in session.exec(select(OwnVideo).where(OwnVideo.profile_id == p.id))}
        own |= {str(v.get("youtube_id")) for v in (p.editing_style or {}).get("videos") or []}
        if youtube_id not in own:
            raise HTTPException(status_code=422, detail="Avatara robię tylko z filmów Twojego kanału.")
        return None
    source = Path(source_path.strip().strip('"'))
    if source.suffix.lower() not in av.VIDEO_EXT or not await asyncio.to_thread(source.is_file):
        raise HTTPException(status_code=422, detail="Wybierz plik nagrania (np. MP4, MOV, MKV).")
    return source


@router.post("/voice/try")
async def try_voice(body: TryIn, session: SessionDep) -> Job:
    """Typed text in the creator's voice (and avatar) — to play with before making a whole video."""
    p = require_profile(session)
    assert p.id is not None
    _need_voice(p)
    _busy(p.id)
    if jobs.active("avatar", p.id):
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się bieżące zadanie.")
    face: dict[str, Any] | None = None
    if body.avatar:
        if not av.status()["installed"]:
            raise HTTPException(status_code=409, detail="Najpierw pobierz model avatara.")
        source = await _face_source(session, p, body.youtube_id, body.source_path)
        face = {
            "youtube_id": body.youtube_id,
            "source_path": str(source) if source else "",
            "start_s": body.start_s,
            "end_s": body.end_s,
        }
    pid, text = p.id, body.text

    async def fn(ctx: Any) -> dict[str, Any]:
        return await vo_agent.try_text(ctx, pid, text, face)

    title = "Próba głosu i avatara" if face else "Próba głosu"
    return jobs.submit("voice", title, fn, pid, PRIORITY_INTERACTIVE, ref_id=0)


@router.get("/voice/try/{kind}")
def try_file(kind: str, session: SessionDep) -> FileResponse:
    names = {"audio": ("proba.wav", "audio/wav"), "video": ("proba.mp4", "video/mp4")}
    if kind not in names:
        raise HTTPException(status_code=404, detail="Nie ma takiego pliku.")
    name, media = names[kind]
    path = vo_agent.try_dir(_profile_id(session)) / name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Nie ma jeszcze próby.")
    return FileResponse(path, media_type=media)


@router.get("/voice/avatar/footage")
def avatar_footage(session: SessionDep) -> dict[str, Any]:
    """Talking-head fragments of the creator's own videos to make the avatar from (best first)."""
    p = require_profile(session)
    style = p.editing_style or {}
    return {"analyzed": bool(style.get("videos")), "items": av.footage(style)}


class AvatarIn(BaseModel):
    source_path: str = Field(default="", max_length=1000)
    youtube_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{11}$")
    preview: bool = True
    start_s: float = Field(default=0.0, ge=0, le=36_000)
    end_s: float = Field(default=0.0, ge=0, le=36_000)


@router.post("/voiceovers/{vo_id}/avatar")
async def make_avatar(vo_id: int, body: AvatarIn, session: SessionDep) -> Job:
    vo = _own_vo(session, vo_id)
    p = require_profile(session)
    _need_voice(p)  # consent first — the face belongs to the same creator
    if not av.status()["installed"]:
        raise HTTPException(status_code=409, detail="Najpierw pobierz model avatara.")
    if vo.status != "done":
        raise HTTPException(status_code=409, detail="Lektor nie jest jeszcze gotowy.")
    if jobs.active("avatar", vo.profile_id) or jobs.active("voice", vo.profile_id):
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończy się bieżące zadanie.")
    youtube_id = body.youtube_id
    source = await _face_source(session, p, youtube_id, body.source_path)
    vo_ref, preview, start, end = vo_id, body.preview, body.start_s, body.end_s

    async def fn(ctx: Any) -> dict[str, Any]:
        return await av.run(ctx, vo_ref, source, preview, start, end, youtube_id)

    title = "Podgląd avatara" if preview else "Avatar"
    return jobs.submit("avatar", title, fn, vo.profile_id, PRIORITY_INTERACTIVE, ref_id=vo_id)


@router.get("/voiceovers/{vo_id}/avatar/preview")
def avatar_video(vo_id: int, session: SessionDep) -> FileResponse:
    path = av.video_file(_own_vo(session, vo_id))
    if path is None:
        raise HTTPException(status_code=404, detail="Nie ma jeszcze avatara.")
    return FileResponse(path, media_type="video/mp4")
