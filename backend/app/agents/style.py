"""ChannelAnalyst: reads transcripts of the creator's own videos → style guide + what each video covers."""

from __future__ import annotations

import asyncio
import logging
from collections import Counter
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.collectors import youtube
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, OwnVideo, utcnow
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt, untrusted
from app.services import asr
from app.services.embeddings import forget

log = logging.getLogger("ytcreator.style")

STYLE_VIDEOS = 6  # transcripts analysed per run (top by views + most recent)
OPENING_CHARS = 3500
CLOSING_CHARS = 1500

Address = Literal["ty", "wy", "bezosobowo"]

GUIDE_LABELS = {
    "tone": "Ton",
    "address": "Zwracanie się do widza",
    "opening": "Początek filmu",
    "closing": "Zakończenie",
    "phrases": "Charakterystyczne zwroty",
    "pacing": "Tempo i budowa",
    "explaining": "Sposób tłumaczenia",
    "avoid": "Unikaj",
}


ADDRESS_TEXT = {
    "ty": "na „Ty” (np. „zobacz”, „jeśli chcesz”) — konsekwentnie, bez „Wy”",
    "wy": "na „Wy” (np. „zobaczcie”, „jeśli chcecie”) — konsekwentnie",
    "bezosobowo": "bezosobowo (np. „warto”, „można”)",
}


class OwnVideoNotes(BaseModel):
    summary: str
    topics: list[str] = Field(max_length=8)
    opening: str
    closing: str = ""
    phrases: list[str] = Field(default_factory=list, max_length=6)
    address: Address = "ty"


class StyleGuide(BaseModel):
    tone: str
    address: Address
    opening: str
    closing: str
    phrases: list[str] = Field(max_length=10)
    pacing: str
    explaining: str
    avoid: list[str] = Field(default_factory=list, max_length=6)


def pick_videos(videos: list[OwnVideo], n: int = STYLE_VIDEOS) -> list[OwnVideo]:
    """Half the most watched, half the most recent — style changes over time, hits show what works."""
    by_views = sorted(videos, key=lambda v: v.views or 0, reverse=True)
    by_date = sorted(videos, key=lambda v: v.published_at.timestamp() if v.published_at else 0, reverse=True)
    picked: dict[int | None, OwnVideo] = {}
    for a, b in zip(by_views, by_date, strict=True):
        for v in (a, b):
            if len(picked) < n:
                picked.setdefault(v.id, v)
    return list(picked.values())


def style_text(profile: ChannelProfile) -> str:
    """Style description for script prompts: the analysed guide if present, plus the creator's own notes."""
    guide = profile.style_guide or {}
    lines = []
    for key, label in GUIDE_LABELS.items():
        value = guide.get(key)
        if key == "address" and value in ADDRESS_TEXT:
            value = ADDRESS_TEXT[str(value)]
        if isinstance(value, list):
            value = "; ".join(str(x) for x in value if x)
            if key == "phrases" and value:
                value += " — wpleć najwyżej 1–2 w całym fragmencie i tylko tam, gdzie naturalnie pasują"
        if value:
            lines.append(f"- {label}: {value}")
    if profile.style_notes:
        lines.append(f"- Uwagi: {profile.style_notes}")
    return "\n".join(lines)


LISTEN_MODEL = "base"  # small speech recognition model (also used for the voice consent)
LISTEN_MINUTES = 12  # the creator's videos: opening and closing are what the style needs


def _listen(video_id: str, lang: str) -> str | None:
    """The video's words from its audio (faster-whisper on CPU), when captions are not available."""
    if not asr.package_available():
        return None
    name = asr.ready()
    if name is None:
        try:
            if not asr.downloaded(LISTEN_MODEL):
                asr.download(LISTEN_MODEL)
        except Exception as exc:  # noqa: BLE001 — offline: no fallback
            log.warning("Model rozpoznawania mowy: %s", exc)
            return None
        name = LISTEN_MODEL
    return asr.transcribe_video(video_id, lang, name, LISTEN_MINUTES)


async def analyze_style(
    ctx: JobContext, profile_id: int, start: float = 0.0, span: float = 1.0
) -> dict[str, Any]:
    def step(frac: float, msg: str) -> None:
        ctx.progress(start + span * frac, msg, force=True)

    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        channel_name, niche, lang = profile.name, profile.niche, profile.language or "pl"
        videos = pick_videos(list(s.exec(select(OwnVideo).where(OwnVideo.profile_id == profile_id))))

    notes: list[dict[str, Any]] = []
    for i, v in enumerate(videos):
        ctx.check()
        step(0.85 * i / max(len(videos), 1), f"Poznaję Twój styl: {v.title[:60]}…")
        fetched: str | None = v.transcript or await asyncio.to_thread(
            youtube.transcript, v.youtube_id, [lang], 20_000
        )
        if not fetched:  # no captions (or YouTube refuses them): listen to the video on this computer
            step(0.85 * i / max(len(videos), 1), f"Słucham Twojego filmu (bez napisów): {v.title[:50]}…")
            fetched = await asyncio.to_thread(_listen, v.youtube_id, lang)
        if not fetched:
            continue
        text = fetched
        prompt = render_prompt(
            "own_video_notes",
            channel_name=channel_name,
            title=v.title,
            opening=untrusted(text[:OPENING_CHARS], OPENING_CHARS),
            closing=untrusted(text[-CLOSING_CHARS:], CLOSING_CHARS) if len(text) > OPENING_CHARS else "",
        )
        async with ctx.llm():
            ctx.check()
            result, _ = await chat_json(Role.FAST, prompt, OwnVideoNotes, temperature=0.2)
        with Session(get_engine()) as s:
            row = s.get(OwnVideo, v.id)
            if row:
                row.transcript = text
                row.summary = result.summary
                row.topics = result.topics[:6]
                s.add(row)
                s.commit()
        if v.id is not None:
            forget("own_video", v.id)  # the summary changes what the video is "about"
        notes.append({"title": v.title, **result.model_dump()})

    if not notes:
        reason = (
            "YouTube chwilowo blokuje pobieranie napisów (za dużo zapytań), a rozpoznawanie mowy "
            "się nie udało. Spróbuj za godzinę albo uzupełnij styl ręcznie."
            if youtube.captions_blocked()
            else "Nie udało się przeczytać żadnego Twojego filmu (brak napisów i rozpoznawania mowy). "
            "Styl możesz uzupełnić ręcznie."
        )
        step(1.0, reason)
        return {"videos": 0, "reason": reason}

    step(0.88, "AI opisuje Twój styl…")
    prompt = render_prompt("style_guide", channel_name=channel_name, niche=niche, notes=notes)
    async with ctx.llm():
        ctx.check()
        guide, _ = await chat_json(Role.MAIN, prompt, StyleGuide, temperature=0.3)
    data = guide.model_dump()
    # facts the notes settle better than the model: majority address, short habitual phrases
    data["address"] = Counter(n["address"] for n in notes).most_common(1)[0][0]
    data["phrases"] = [
        p for p in dict.fromkeys(x.strip(" „”\"'") for x in guide.phrases) if p and len(p.split()) <= 8
    ]
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        profile.style_guide = data
        profile.style_analyzed_at = utcnow()
        profile.updated_at = utcnow()
        s.add(profile)
        s.commit()
    step(1.0, f"Styl opisany na podstawie {len(notes)} filmów")
    return {"videos": len(notes)}
