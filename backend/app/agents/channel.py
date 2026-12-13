"""Creator channel: resolve link, sync own videos, build a profile proposal (ProfileBuilder agent)."""

from __future__ import annotations

import asyncio
import logging
import statistics
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlmodel import Session, select

from app.agents import style
from app.collectors import youtube
from app.core.jobs import JobCancelled, JobContext
from app.db.models import ChannelProfile, OwnVideo, utcnow
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt, untrusted
from app.services.profiles import FORMATS, set_active

log = logging.getLogger(__name__)

FormatName = Literal[
    "Tutorial",
    "News",
    "Porównanie",
    "Poradnik / teoria",
    "Lista / ranking",
    "Recenzja",
    "Proces / speed art",
    "Ciekawostki",
]


class VideoFormat(BaseModel):
    id: str
    format: FormatName


class ProfileProposal(BaseModel):
    niche: str
    subtopics: list[str] = Field(max_length=10)
    keywords: list[str] = Field(max_length=20)
    keywords_en: list[str] = Field(max_length=20)
    channel_language: str
    audience: str
    style_notes: str
    video_formats: list[VideoFormat]
    suggested_search_languages: list[str] = Field(max_length=5)


def compute_format_weights(videos: list[OwnVideo]) -> list[dict[str, Any]]:
    """Weight 1–3 per format: how often it is used × how well it performs vs the channel median."""
    with_format = [v for v in videos if v.format]
    if not with_format:
        return []
    all_views = [v.views for v in with_format if v.views is not None]
    median_all = statistics.median(all_views) if all_views else 0
    raw: dict[str, float] = {}
    for name in {v.format for v in with_format if v.format}:
        group = [v for v in with_format if v.format == name]
        share = len(group) / len(with_format)
        views = [v.views for v in group if v.views is not None]
        perf = (statistics.median(views) / median_all) if views and median_all else 1.0
        raw[name] = share * (0.5 + 0.5 * min(perf, 2.0))
    top = max(raw.values())
    out = []
    for name, value in sorted(raw.items(), key=lambda kv: -kv[1]):
        norm = value / top
        out.append({"name": name, "weight": 3 if norm >= 0.66 else 2 if norm >= 0.33 else 1})
    return out


async def analyze_channel(ctx: JobContext, url: str) -> dict[str, Any]:
    ctx.progress(0.03, "Odczytuję kanał…", force=True)
    info = await asyncio.to_thread(youtube.resolve_channel, url)

    ctx.progress(0.12, f"Pobieram listę filmów kanału {info.name}…", force=True)
    listed = await asyncio.to_thread(youtube.list_channel_videos, info.channel_id, 50)
    try:
        rss = await asyncio.to_thread(youtube.channel_rss, info.channel_id)
    except Exception:  # noqa: BLE001 — RSS only adds descriptions and dates
        rss = []
    rss_by_id = {v.video_id: v for v in rss}

    with Session(get_engine()) as s:
        profile = s.exec(
            select(ChannelProfile).where(ChannelProfile.youtube_channel_id == info.channel_id)
        ).first()
        if profile is None:
            profile = ChannelProfile(youtube_channel_id=info.channel_id)
        profile.name = info.name
        profile.channel_url = info.url
        profile.thumbnail_url = info.thumbnail_url
        profile.subscribers = info.subscribers
        profile.updated_at = utcnow()
        s.add(profile)
        s.commit()
        s.refresh(profile)
        assert profile.id is not None
        profile_id = profile.id
        set_active(s, profile_id)

        existing = {
            v.youtube_id: v for v in s.exec(select(OwnVideo).where(OwnVideo.profile_id == profile_id))
        }
        for entry in listed:
            row = existing.get(entry.video_id) or OwnVideo(
                profile_id=profile_id, youtube_id=entry.video_id, title=entry.title
            )
            r = rss_by_id.get(entry.video_id)
            row.title = entry.title
            row.views = entry.views if entry.views is not None else row.views
            row.duration_s = entry.duration_s or row.duration_s
            row.published_at = entry.published_at or (r.published_at if r else row.published_at)
            if r and r.description:
                row.description = r.description[:3000]
            s.add(row)
        s.commit()
        videos = list(s.exec(select(OwnVideo).where(OwnVideo.profile_id == profile_id)))

    # transcripts of the most watched videos — they show how the creator talks
    top = sorted(videos, key=lambda v: v.views or 0, reverse=True)[:3]
    for i, v in enumerate(top):
        ctx.progress(0.25 + 0.15 * i / max(len(top), 1), f"Czytam transkrypcję: {v.title[:60]}…", force=True)
        if not v.transcript:
            text = await asyncio.to_thread(youtube.transcript, v.youtube_id, ["pl"], 20_000)
            if text:
                with Session(get_engine()) as s:
                    own_row = s.get(OwnVideo, v.id)
                    if own_row:
                        own_row.transcript = text
                        s.add(own_row)
                        s.commit()
                v.transcript = text

    if not videos:
        return {"profile_id": profile_id, "videos": 0}

    ctx.progress(0.45, "AI analizuje Twój kanał…", force=True)
    descriptions = "\n".join(f"- {v.title}: " + untrusted(v.description, 400) for v in top if v.description)
    transcripts = "\n".join(f"[{v.title}]\n" + untrusted(v.transcript, 2500) for v in top[:2] if v.transcript)
    prompt = render_prompt(
        "profile_builder",
        channel_name=info.name,
        videos=[
            {
                "id": v.youtube_id,
                "title": v.title,
                "views": v.views,
                "minutes": round(v.duration_s / 60) if v.duration_s else None,
            }
            for v in videos[:50]
        ],
        descriptions=descriptions,
        transcripts=transcripts,
        formats=FORMATS,
    )
    async with ctx.llm():
        ctx.check()
        proposal, _model = await chat_json(Role.MAIN, prompt, ProfileProposal, temperature=0.3)
    ctx.progress(0.55, "Zapisuję propozycję profilu…", force=True)

    fmt_by_id = {vf.id: vf.format for vf in proposal.video_formats}
    durations = [v.duration_s for v in videos if v.duration_s]
    with Session(get_engine()) as s:
        for v in videos:
            if v.youtube_id in fmt_by_id:
                fmt_row = s.get(OwnVideo, v.id)
                if fmt_row:
                    fmt_row.format = fmt_by_id[v.youtube_id]
                    s.add(fmt_row)
                    v.format = fmt_row.format
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        langs = [lang.lower()[:2] for lang in proposal.suggested_search_languages if lang]
        langs = [lang for lang in dict.fromkeys(langs) if lang != proposal.channel_language[:2]]
        profile.niche = proposal.niche
        profile.subtopics = proposal.subtopics[:8]
        profile.keywords = proposal.keywords[:15]
        profile.keywords_en = proposal.keywords_en[:15]
        profile.language = proposal.channel_language[:2] or "pl"
        profile.audience = proposal.audience
        profile.style_notes = proposal.style_notes
        profile.search_languages = (["en"] + langs if "en" not in langs else langs)[:4]
        profile.formats = compute_format_weights(videos)
        profile.typical_length_min = max(1, round(statistics.median(durations) / 60)) if durations else 10
        profile.profile_origin = "auto"
        profile.updated_at = utcnow()
        s.add(profile)
        s.commit()
    try:
        style_stats = await style.analyze_style(ctx, profile_id, 0.6, 0.4)
    except JobCancelled:
        raise
    except Exception as exc:  # noqa: BLE001 — the profile is useful without the style guide
        log.warning("Analiza stylu nie powiodła się: %s", exc)
        style_stats = {"error": str(exc)[:200]}
    return {"profile_id": profile_id, "videos": len(videos), "style": style_stats}
