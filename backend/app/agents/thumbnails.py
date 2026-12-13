"""ThumbnailDesigner: 3 thumbnail concepts from the LLM, rendered at 1920x1080 on a chosen background."""

from __future__ import annotations

import logging
import uuid
from pathlib import Path
from typing import Any

from PIL import Image
from pydantic import BaseModel, Field
from sqlmodel import Session, col, func, select

from app.agents.discovery import LANGUAGE_NAMES
from app.agents.titles import _script_digest
from app.core.config import get_settings
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, Script, Thumbnail
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt, untrusted
from app.services import imagegen, thumbs

log = logging.getLogger("ytcreator.thumbnails")

CONCEPTS = 3


class Concept(BaseModel):
    headline: str = Field(max_length=80)
    subline: str = Field(default="", max_length=60)
    accent_word: str = Field(default="", max_length=40)
    layout: str = "text_left"
    palette: str = "violet"
    badge: str = Field(default="", max_length=20)
    image_prompt: str = Field(default="", max_length=600)
    photo_hint: str = Field(default="", max_length=200)
    why: str = Field(default="", max_length=300)


class ConceptList(BaseModel):
    concepts: list[Concept] = Field(default_factory=list)


def thumbs_dir() -> Path:
    path = get_settings().resolved_data_dir / "thumbnails"
    path.mkdir(parents=True, exist_ok=True)
    return path


def clean_concept(c: Concept | dict[str, Any]) -> dict[str, Any]:
    data = c.model_dump() if isinstance(c, Concept) else dict(c)
    if data.get("layout") not in thumbs.LAYOUTS:
        data["layout"] = "text_left"
    if data.get("palette") not in thumbs.PALETTES:
        data["palette"] = "violet"
    words = str(data.get("headline", "")).split()
    data["headline"] = " ".join(words[:7])
    accent = str(data.get("accent_word", "")).strip()
    if accent and accent.lower() not in (w.strip(".,!?:;").lower() for w in words):
        data["accent_word"] = words[-1] if words else ""
    return data


def load_background(background: dict[str, Any]) -> Image.Image | None:
    """photo / generated: an image file; frame: a frame from a local video; gradient: None."""
    kind = background.get("kind", "gradient")
    path = background.get("path")
    if kind in ("photo", "generated") and path:
        with Image.open(path) as opened:
            return thumbs.ensure_rgb(opened.copy())
    if kind == "frame" and path:
        img, t = thumbs.video_frame(Path(path), background.get("time_s"))
        background["time_s"] = round(t, 2)
        return img
    return None


def save_render(thumb: Thumbnail, image: Image.Image | None) -> str:
    """Render the thumbnail's concept on its background and store the PNG; returns the path."""
    canvas = thumbs.render(thumb.concept, image)
    folder = thumbs_dir() / str(thumb.script_id)
    folder.mkdir(parents=True, exist_ok=True)
    # a new name on every render: the image URL is cached by this name
    path = folder / f"{thumb.batch}_{thumb.n}_{thumb.id or 0}_{uuid.uuid4().hex[:8]}.png"
    canvas.save(path, optimize=True)
    return str(path)


async def design_thumbnails(
    ctx: JobContext, script_id: int, background: dict[str, Any], title: str | None = None
) -> dict[str, Any]:
    with Session(get_engine()) as s:
        script = s.get(Script, script_id)
        if script is None:
            raise ValueError("Nie ma takiego scenariusza.")
        profile = s.get(ChannelProfile, script.profile_id)
        assert profile is not None and profile.id is not None
        digest = _script_digest(script.draft_md, 1800)
        video_title = title or script.title
        profile_id = profile.id
        language = LANGUAGE_NAMES.get(profile.language, profile.language)
        niche = profile.niche
        batch = (
            s.exec(select(func.max(Thumbnail.batch)).where(Thumbnail.script_id == script_id)).one() or 0
        ) + 1

    hint = {
        "photo": "zdjęcie wybrane przez twórcę",
        "frame": "kadr z nagrania twórcy",
        "generated": "obraz wygenerowany przez AI na podstawie image_prompt",
    }.get(background.get("kind", "gradient"), "gradient w kolorach palety (bez zdjęcia)")
    prompt = render_prompt(
        "thumbnail_designer",
        niche=niche,
        language=language,
        title=video_title,
        digest=untrusted(digest, 2000),
        layouts=thumbs.LAYOUTS,
        palettes={k: p.label for k, p in thumbs.PALETTES.items()},
        background_hint=hint,
    )
    ctx.progress(0.1, "AI projektuje miniatury…", force=True)
    async with ctx.llm():
        result, _model = await chat_json(Role.MAIN, prompt, ConceptList, temperature=0.8)
    concepts = [clean_concept(c) for c in result.concepts[:CONCEPTS]]
    if not concepts:
        raise ValueError("AI nie zaproponowało żadnego projektu — spróbuj ponownie.")

    images: list[Image.Image | None]
    backgrounds: list[dict[str, Any]]
    if background.get("kind") == "generated":
        ctx.progress(0.35, "Rysuję obrazy w tle (to potrwa chwilę)…", force=True)
        async with ctx.llm():  # the image model takes the GPU; no LLM may run meanwhile
            paths = await imagegen.generate(
                ctx, [c.get("image_prompt") or video_title for c in concepts], thumbs_dir() / str(script_id)
            )
        backgrounds = [{"kind": "generated", "path": str(p)} for p in paths]
        images = [load_background(b) for b in backgrounds]
    else:
        shared = load_background(background)
        backgrounds = [dict(background) for _ in concepts]
        images = [shared for _ in concepts]

    ctx.progress(0.9, "Składam miniatury…", force=True)
    ids: list[int] = []
    with Session(get_engine()) as s:
        for n, (concept, bg, img) in enumerate(zip(concepts, backgrounds, images, strict=True), start=1):
            thumb = Thumbnail(
                profile_id=profile_id, script_id=script_id, batch=batch, n=n, concept=concept, background=bg
            )
            s.add(thumb)
            s.flush()
            thumb.image_path = save_render(thumb, img)
            s.add(thumb)
            assert thumb.id is not None
            ids.append(thumb.id)
        s.commit()
    return {"batch": batch, "thumbnails": ids}


def rerender(thumb_id: int, changes: dict[str, Any]) -> Thumbnail:
    """The creator edited the text/layout/colours: render again without AI."""
    with Session(get_engine()) as s:
        thumb = s.get(Thumbnail, thumb_id)
        if thumb is None:
            raise ValueError("Nie ma takiej miniatury.")
        thumb.concept = clean_concept({**thumb.concept, **changes})
        image = load_background(dict(thumb.background))
        old = thumb.image_path
        thumb.image_path = save_render(thumb, image)
        if old and old != thumb.image_path:
            Path(old).unlink(missing_ok=True)
        s.add(thumb)
        s.commit()
        s.refresh(thumb)
        return thumb


def list_for_script(script_id: int) -> list[Thumbnail]:
    with Session(get_engine()) as s:
        return list(
            s.exec(
                select(Thumbnail)
                .where(Thumbnail.script_id == script_id)
                .order_by(col(Thumbnail.batch).desc(), col(Thumbnail.n))
            )
        )
