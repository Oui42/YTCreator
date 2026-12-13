"""Stage 1 API: channel profile, sources, materials, ideas, scripts, jobs and live events."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, col, delete, select

from app.agents import assist, discovery, editing_style, run, scripts, titles, trends
from app.agents import channel as channel_agent
from app.agents import style as style_agent
from app.collectors import web, youtube
from app.core.events import bus
from app.core.jobs import PRIORITY_INTERACTIVE, jobs
from app.db.models import (
    ChannelProfile,
    Idea,
    IdeaSource,
    Item,
    ItemAnalysis,
    Job,
    OwnVideo,
    Script,
    ScriptVersion,
    Source,
    Trend,
    TrendItem,
    VideoMeta,
    utcnow,
)
from app.db.session import get_session
from app.services.profiles import FORMATS, active_profile, delete_profile, require_profile, set_active

log = logging.getLogger("ytcreator.api")

router = APIRouter(prefix="/api", tags=["content"])
SessionDep = Annotated[Session, Depends(get_session)]


def _busy(type_: str, profile_id: int | None) -> None:
    if jobs.active(type_, profile_id):
        raise HTTPException(status_code=409, detail="To zadanie już trwa.")


# ---------------- events & jobs ----------------


@router.get("/events")
async def events() -> StreamingResponse:
    return StreamingResponse(
        bus.subscribe(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/jobs")
def list_jobs(session: SessionDep, limit: int = 20) -> list[Job]:
    return list(session.exec(select(Job).order_by(col(Job.id).desc()).limit(limit)))


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: int) -> dict[str, bool]:
    if not jobs.cancel(job_id):
        raise HTTPException(status_code=404, detail="To zadanie już się nie wykonuje.")
    return {"ok": True}


# ---------------- channel profile ----------------


class ProfileOut(BaseModel):
    profile: ChannelProfile | None
    videos: list[OwnVideo]
    formats_catalog: list[str]
    language_names: dict[str, str]
    stats: dict[str, Any]


@router.get("/profile")
def get_profile(session: SessionDep) -> ProfileOut:
    p = active_profile(session)
    videos: list[OwnVideo] = []
    stats: dict[str, Any] = {}
    if p:
        videos = list(
            session.exec(
                select(OwnVideo)
                .where(OwnVideo.profile_id == p.id)
                .order_by(col(OwnVideo.published_at).desc())
            )
        )
        stats = {
            "sources_active": session.exec(
                select(func.count())
                .select_from(Source)
                .where(Source.profile_id == p.id, Source.status == "active")
            ).one(),
            "sources_proposed": session.exec(
                select(func.count())
                .select_from(Source)
                .where(Source.profile_id == p.id, Source.status == "proposed")
            ).one(),
            "ideas_new": session.exec(
                select(func.count()).select_from(Idea).where(Idea.profile_id == p.id, Idea.status == "new")
            ).one(),
            "items_analyzed": session.exec(
                select(func.count())
                .select_from(Item)
                .where(Item.profile_id == p.id, Item.status == "analyzed")
            ).one(),
            "scripts": session.exec(
                select(func.count()).select_from(Script).where(Script.profile_id == p.id)
            ).one(),
        }
    return ProfileOut(
        profile=p,
        videos=videos,
        formats_catalog=FORMATS,
        language_names=discovery.LANGUAGE_NAMES,
        stats=stats,
    )


class ProfileSummary(BaseModel):
    id: int
    name: str
    thumbnail_url: str | None
    niche: str
    status: str
    active: bool


@router.get("/profiles")
def list_profiles(session: SessionDep) -> list[ProfileSummary]:
    current = active_profile(session)
    rows = session.exec(select(ChannelProfile).order_by(col(ChannelProfile.id)))
    return [
        ProfileSummary(
            id=p.id or 0,
            name=p.name,
            thumbnail_url=p.thumbnail_url,
            niche=p.niche,
            status=p.status,
            active=current is not None and p.id == current.id,
        )
        for p in rows
    ]


@router.post("/profiles/{profile_id}/activate")
def activate_profile(profile_id: int, session: SessionDep) -> dict[str, bool]:
    if session.get(ChannelProfile, profile_id) is None:
        raise HTTPException(status_code=404, detail="Nie ma takiego profilu.")
    set_active(session, profile_id)
    return {"ok": True}


@router.delete("/profiles/{profile_id}")
def remove_profile(profile_id: int, session: SessionDep) -> dict[str, bool]:
    if session.get(ChannelProfile, profile_id) is None:
        raise HTTPException(status_code=404, detail="Nie ma takiego profilu.")
    if session.exec(
        select(Job.id).where(Job.profile_id == profile_id, col(Job.status).in_(["queued", "running"]))
    ).first():
        raise HTTPException(status_code=409, detail="Poczekaj, aż skończą się zadania tego kanału.")
    delete_profile(session, profile_id)
    return {"ok": True}


class AnalyzeChannelIn(BaseModel):
    url: str = Field(min_length=3, max_length=300)


@router.post("/profile/analyze")
async def analyze_channel(body: AnalyzeChannelIn) -> Job:
    _busy("channel", None)
    url = body.url.strip()

    async def fn(ctx: Any) -> dict[str, Any]:
        return await channel_agent.analyze_channel(ctx, url)

    return jobs.submit("channel", "Analiza kanału", fn, priority=PRIORITY_INTERACTIVE)


@router.post("/profile/editing")
async def analyze_editing(session: SessionDep) -> Job:
    """Pace of the creator's own videos (downloads a few at low quality, analyses locally, deletes them)."""
    p = require_profile(session)
    _busy("editing", p.id)
    pid = p.id
    assert pid is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        return await editing_style.analyze_editing_style(ctx, pid)

    return jobs.submit("editing", "Analiza stylu montażu", fn, profile_id=pid, priority=PRIORITY_INTERACTIVE)


@router.post("/profile/style")
async def analyze_style(session: SessionDep) -> Job:
    p = require_profile(session)
    _busy("style", p.id)
    pid = p.id
    assert pid is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        result = await style_agent.analyze_style(ctx, pid)
        if not result.get("videos"):  # shown on the "Your style" card instead of a silent success
            raise RuntimeError(result.get("reason") or "Nie udało się przeczytać Twoich filmów.")
        return result

    return jobs.submit("style", "Analiza Twojego stylu", fn, profile_id=pid, priority=PRIORITY_INTERACTIVE)


class FormatIn(BaseModel):
    name: str
    weight: int = Field(ge=1, le=3)


class ProfileUpdate(BaseModel):
    niche: str | None = None
    subtopics: list[str] | None = None
    keywords: list[str] | None = None
    keywords_en: list[str] | None = None
    search_languages: list[str] | None = None
    formats: list[FormatIn] | None = None
    typical_length_min: int | None = Field(default=None, ge=1, le=120)
    audience: str | None = None
    style_notes: str | None = None
    style_guide: dict[str, str | list[str]] | None = None
    status: Literal["draft", "active"] | None = None


@router.put("/profile")
def update_profile(body: ProfileUpdate, session: SessionDep) -> ChannelProfile:
    p = require_profile(session)
    data = body.model_dump(exclude_none=True)
    for list_field in ("subtopics", "keywords", "keywords_en", "search_languages"):
        if list_field in data:
            data[list_field] = [x.strip() for x in data[list_field] if x and x.strip()]
    for key, value in data.items():
        setattr(p, key, value)
    p.profile_origin = "manual" if p.profile_origin == "manual" else "auto+edited"
    p.updated_at = utcnow()
    session.add(p)
    session.commit()
    session.refresh(p)
    return p


# ---------------- sources ----------------


@router.get("/sources")
def list_sources(session: SessionDep) -> list[Source]:
    p = require_profile(session)
    return list(
        session.exec(select(Source).where(Source.profile_id == p.id).order_by(col(Source.score).desc()))
    )


@router.post("/sources/discover")
async def discover_sources(session: SessionDep) -> Job:
    p = require_profile(session)
    _busy("discovery", p.id)
    pid = p.id
    assert pid is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        return await discovery.discover(ctx, pid)

    return jobs.submit("discovery", "Szukanie źródeł", fn, profile_id=pid)


class SourceUpdate(BaseModel):
    status: Literal["active", "proposed", "blocked"]


@router.patch("/sources/{source_id}")
def update_source(source_id: int, body: SourceUpdate, session: SessionDep) -> Source:
    p = require_profile(session)
    src = session.get(Source, source_id)
    if src is None or src.profile_id != p.id:
        raise HTTPException(status_code=404)
    src.status = body.status
    src.enabled = body.status == "active"
    # the creator's choice wins: automatic upkeep never switches this source off again
    src.stats = {**(src.stats or {}), "pinned": body.status == "active"}
    session.add(src)
    session.commit()
    session.refresh(src)
    return src


class SourceIn(BaseModel):
    url: str = Field(min_length=3, max_length=500)


@router.post("/sources")
def add_source(body: SourceIn, session: SessionDep) -> Source:
    """Add a YouTube channel or a website (RSS feed is found automatically)."""
    p = require_profile(session)
    url = body.url.strip()
    if "youtube.com" in url or "youtu.be" in url or url.startswith("@"):
        try:
            info = youtube.resolve_channel(url)
        except youtube.YouTubeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        type_, name, ext, home = "yt_channel", info.name, info.channel_id, info.url
    else:
        if not url.startswith("http"):
            url = "https://" + url
        feed = web.discover_feed(url)
        if not feed:
            raise HTTPException(status_code=400, detail="Nie znalazłem kanału RSS na tej stronie.")
        try:
            info_feed = web.fetch_feed(feed, 3)
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(
                status_code=400, detail="Nie udało się odczytać kanału RSS tej strony."
            ) from exc
        type_, name, ext, home = "rss", info_feed.title or url, feed, url
    existing = session.exec(
        select(Source).where(Source.profile_id == p.id, Source.type == type_, Source.external_id == ext)
    ).first()
    src = existing or Source(profile_id=p.id, type=type_, name=name, url=home, external_id=ext)  # type: ignore[arg-type]
    src.status, src.enabled, src.origin = "active", True, "user"
    src.score_reason = src.score_reason or "Dodane przez Ciebie"
    session.add(src)
    session.commit()
    session.refresh(src)
    return src


@router.delete("/sources/{source_id}")
def delete_source(source_id: int, session: SessionDep) -> dict[str, bool]:
    p = require_profile(session)
    src = session.get(Source, source_id)
    if src is None or src.profile_id != p.id:
        raise HTTPException(status_code=404)
    src.status, src.enabled = "blocked", False  # keep it so discovery does not propose it again
    session.add(src)
    session.commit()
    return {"ok": True}


# ---------------- analysis run ----------------


@router.post("/runs")
async def start_run(session: SessionDep) -> Job:
    p = require_profile(session)
    _busy("run", p.id)
    assert p.id is not None
    return run.submit_run(p.id)


# ---------------- materials ----------------


class MaterialOut(BaseModel):
    id: int
    kind: str
    url: str
    title: str
    title_pl: str | None
    summary_pl: str | None
    tags: list[str]
    key_points: list[str]
    relevance: int | None
    author: str | None
    source_name: str | None
    language: str | None
    published_at: Any
    status: str
    video: dict[str, Any] | None
    extra: dict[str, Any]


@router.get("/materials")
def list_materials(
    session: SessionDep,
    kind: Literal["article", "video"] = "article",
    days: int = Query(default=14, ge=1, le=90),
    min_relevance: int = Query(default=0, ge=0, le=100),
    sort: Literal["relevance", "date", "outlier"] = "relevance",
    language: str | None = None,
    q: str | None = None,
) -> list[MaterialOut]:
    p = require_profile(session)
    since = utcnow() - timedelta(days=days)
    query = (
        select(Item, ItemAnalysis, VideoMeta, Source)
        .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id))
        .join(VideoMeta, col(VideoMeta.item_id) == col(Item.id), isouter=True)
        .join(Source, col(Source.id) == col(Item.source_id), isouter=True)
        .where(Item.profile_id == p.id, Item.kind == kind, ItemAnalysis.relevance >= min_relevance)
        .where((col(Item.published_at) >= since) | (col(Item.published_at).is_(None)))
    )
    if language:
        query = query.where(Item.lang == language)
    rows = session.exec(query).all()
    if q:
        needle = q.lower()
        rows = [
            r for r in rows if needle in (r[0].title + " " + r[1].title_pl + " " + r[1].summary_pl).lower()
        ]
    out = [_material(i, a, m, s) for i, a, m, s in rows]
    if sort == "date":
        out.sort(key=lambda x: str(x.published_at or ""), reverse=True)
    elif sort == "outlier":
        out.sort(key=lambda x: (x.video or {}).get("outlier_score") or 0, reverse=True)
    else:
        out.sort(key=lambda x: (x.relevance or 0, str(x.published_at or "")), reverse=True)
    return out[:200]


def _material(item: Item, an: ItemAnalysis | None, meta: VideoMeta | None, src: Source | None) -> MaterialOut:
    assert item.id is not None
    return MaterialOut(
        id=item.id,
        kind=item.kind,
        url=item.url,
        title=item.title,
        title_pl=an.title_pl if an else None,
        summary_pl=an.summary_pl if an else None,
        tags=an.tags if an else [],
        key_points=an.key_points if an else [],
        relevance=an.relevance if an else None,
        author=item.author,
        source_name=src.name if src else None,
        language=item.lang,
        published_at=item.published_at,
        status=item.status,
        video=(
            {
                "channel_title": meta.channel_title,
                "views": meta.views,
                "likes": meta.likes,
                "comments": meta.comments,
                "duration_s": meta.duration_s,
                "thumbnail_url": meta.thumbnail_url,
                "outlier_score": meta.outlier_score,
                "has_transcript": meta.transcript_status in ("ok", "asr"),
                "transcript_asr": meta.transcript_status == "asr",
            }
            if meta
            else None
        ),
        extra=an.extra if an else {},
    )


# ---------------- ideas ----------------


class IdeaOut(BaseModel):
    idea: Idea
    sources: list[MaterialOut]
    script_id: int | None


@router.get("/ideas")
def list_ideas(
    session: SessionDep, status: Literal["new", "saved", "rejected", "scripted", "all"] = "new"
) -> list[IdeaOut]:
    p = require_profile(session)
    query = select(Idea).where(Idea.profile_id == p.id)
    if status != "all":
        query = query.where(Idea.status == status)
    ideas = list(session.exec(query.order_by(col(Idea.created_at).desc()).limit(200)))
    return [_idea_out(session, i) for i in ideas]


def _idea_out(session: Session, idea: Idea) -> IdeaOut:
    rows = session.exec(
        select(Item, ItemAnalysis, VideoMeta, Source)
        .join(IdeaSource, col(IdeaSource.item_id) == col(Item.id))
        .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id), isouter=True)
        .join(VideoMeta, col(VideoMeta.item_id) == col(Item.id), isouter=True)
        .join(Source, col(Source.id) == col(Item.source_id), isouter=True)
        .where(IdeaSource.idea_id == idea.id)
    ).all()
    script_id = session.exec(
        select(Script.id).where(Script.idea_id == idea.id).order_by(col(Script.id).desc())
    ).first()
    return IdeaOut(idea=idea, sources=[_material(i, a, m, s) for i, a, m, s in rows], script_id=script_id)


class IdeaUpdate(BaseModel):
    status: Literal["new", "saved", "rejected"]
    reject_reason: str | None = Field(default=None, max_length=200)


@router.patch("/ideas/{idea_id}")
def update_idea(idea_id: int, body: IdeaUpdate, session: SessionDep) -> Idea:
    p = require_profile(session)
    idea = session.get(Idea, idea_id)
    if idea is None or idea.profile_id != p.id:
        raise HTTPException(status_code=404)
    idea.status = body.status
    idea.reject_reason = body.reject_reason if body.status == "rejected" else None
    session.add(idea)
    session.commit()
    session.refresh(idea)
    return idea


# ---------------- trends ----------------


class TrendOut(BaseModel):
    trend: Trend
    examples: list[MaterialOut]


class TrendDetail(BaseModel):
    trend: Trend
    materials: list[MaterialOut]
    ideas: list[IdeaOut]


def _trend_materials(session: Session, trend_id: int) -> list[MaterialOut]:
    rows = session.exec(
        select(Item, ItemAnalysis, VideoMeta, Source)
        .join(TrendItem, col(TrendItem.item_id) == col(Item.id))
        .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id), isouter=True)
        .join(VideoMeta, col(VideoMeta.item_id) == col(Item.id), isouter=True)
        .join(Source, col(Source.id) == col(Item.source_id), isouter=True)
        .where(TrendItem.trend_id == trend_id)
    ).all()
    out = [_material(i, a, m, s) for i, a, m, s in rows]
    out.sort(key=lambda x: str(x.published_at or ""), reverse=True)
    return out


@router.get("/trends")
def list_trends(session: SessionDep) -> list[TrendOut]:
    p = require_profile(session)
    rows = session.exec(select(Trend).where(Trend.profile_id == p.id).order_by(col(Trend.score).desc())).all()
    # analysed materials (with Polish titles) make better examples than raw ones
    return [
        TrendOut(
            trend=t,
            examples=sorted(
                _trend_materials(session, t.id),  # type: ignore[arg-type]
                key=lambda m: (m.summary_pl is not None, str(m.published_at or "")),
                reverse=True,
            )[:3],
        )
        for t in rows
    ]


@router.get("/trends/{trend_id}")
def get_trend(trend_id: int, session: SessionDep) -> TrendDetail:
    p = require_profile(session)
    trend = session.get(Trend, trend_id)
    if trend is None or trend.profile_id != p.id:
        raise HTTPException(status_code=404)
    item_ids = list(session.exec(select(TrendItem.item_id).where(TrendItem.trend_id == trend_id)))
    idea_ids = list(
        session.exec(select(IdeaSource.idea_id).where(col(IdeaSource.item_id).in_(item_ids)).distinct())
    )
    ideas = session.exec(
        select(Idea)
        .where(col(Idea.id).in_(idea_ids), Idea.status != "rejected")
        .order_by(col(Idea.created_at).desc())
    ).all()
    return TrendDetail(
        trend=trend,
        materials=_trend_materials(session, trend_id),
        ideas=[_idea_out(session, i) for i in ideas],
    )


@router.post("/trends/refresh")
async def refresh_trends(session: SessionDep) -> Job:
    """Recompute trends from already collected materials (no collecting, no article analysis)."""
    p = require_profile(session)
    _busy("trends", p.id)
    _busy("run", p.id)
    pid = p.id
    assert pid is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        return {"trends": await trends.analyze_trends(ctx, pid, None)}

    return jobs.submit("trends", "Szukanie trendów", fn, profile_id=pid)


# ---------------- scripts ----------------


class ScriptOptions(BaseModel):
    mode: Literal["full", "outline"] = "full"
    minutes: int = Field(default=8, ge=1, le=60)
    tone: Literal["casual", "neutral", "energetic"] = "casual"
    audience: str = ""
    notes: str = Field(default="", max_length=1000)


class ScriptCreate(BaseModel):
    idea_id: int | None = None
    title: str | None = Field(default=None, max_length=200)
    options: ScriptOptions = ScriptOptions()


class ScriptSummary(BaseModel):
    id: int
    title: str
    status: str
    idea_id: int | None
    current_version: int
    options: dict[str, Any]
    created_at: Any
    updated_at: Any


@router.get("/scripts")
def list_scripts(session: SessionDep) -> list[ScriptSummary]:
    p = require_profile(session)
    rows = session.exec(
        select(Script).where(Script.profile_id == p.id).order_by(col(Script.updated_at).desc())
    )
    return [ScriptSummary.model_validate(s, from_attributes=True) for s in rows]


@router.get("/scripts/defaults")
def script_defaults(session: SessionDep) -> dict[str, Any]:
    return scripts.default_options(require_profile(session))


@router.post("/scripts")
async def create_script(body: ScriptCreate, session: SessionDep) -> dict[str, Any]:
    p = require_profile(session)
    title = body.title
    if body.idea_id is not None:
        idea = session.get(Idea, body.idea_id)
        if idea is None or idea.profile_id != p.id:
            raise HTTPException(status_code=404, detail="Nie ma takiego pomysłu.")
        title = idea.title
    if not title:
        raise HTTPException(status_code=400, detail="Podaj temat scenariusza.")
    script = Script(profile_id=p.id, idea_id=body.idea_id, title=title, options=body.options.model_dump())  # type: ignore[arg-type]
    session.add(script)
    session.commit()
    session.refresh(script)
    job = _start_generation(script)
    return {"script": script, "job": job}


def _start_generation(script: Script) -> Job:
    sid = script.id
    assert sid is not None

    async def fn(ctx: Any) -> dict[str, Any]:
        return await scripts.write_script(ctx, sid)

    return jobs.submit(
        "script", f"Scenariusz: {script.title[:60]}", fn, script.profile_id, PRIORITY_INTERACTIVE, ref_id=sid
    )


class ScriptDetail(BaseModel):
    script: Script
    versions: list[dict[str, Any]]
    job: Job | None
    idea: IdeaOut | None


@router.get("/scripts/{script_id}")
def get_script(script_id: int, session: SessionDep) -> ScriptDetail:
    script = _own_script(session, script_id)
    versions = session.exec(
        select(ScriptVersion)
        .where(ScriptVersion.script_id == script_id)
        .order_by(col(ScriptVersion.number).desc())
    ).all()
    job = session.exec(
        select(Job)
        .where(Job.type == "script", Job.ref_id == script_id, col(Job.status).in_(["queued", "running"]))
        .order_by(col(Job.id).desc())
    ).first()
    idea = session.get(Idea, script.idea_id) if script.idea_id else None
    return ScriptDetail(
        script=script,
        versions=[v.model_dump(exclude={"content_md"}) for v in versions],
        job=job,
        idea=_idea_out(session, idea) if idea else None,
    )


def _own_script(session: Session, script_id: int) -> Script:
    p = require_profile(session)
    script = session.get(Script, script_id)
    if script is None or script.profile_id != p.id:
        raise HTTPException(status_code=404, detail="Nie ma takiego scenariusza.")
    return script


class DraftIn(BaseModel):
    draft_md: str | None = Field(default=None, max_length=500_000)  # None: change only title/status
    title: str | None = Field(default=None, max_length=200)
    status: Literal["draft", "ready", "recorded"] | None = None


@router.put("/scripts/{script_id}")
def save_draft(script_id: int, body: DraftIn, session: SessionDep) -> Script:
    script = _own_script(session, script_id)
    if script.status == "generating":
        raise HTTPException(status_code=409, detail="Poczekaj, aż AI skończy pisać.")
    if body.draft_md is not None:
        script.draft_md = body.draft_md
    if body.title:
        script.title = body.title
    if body.status:
        script.status = body.status
    script.updated_at = utcnow()
    session.add(script)
    session.commit()
    session.refresh(script)
    return script


class VersionIn(BaseModel):
    note: str | None = Field(default=None, max_length=200)


@router.post("/scripts/{script_id}/versions")
def save_version(script_id: int, body: VersionIn, session: SessionDep) -> ScriptVersion:
    """Snapshot the current draft as a user version."""
    script = _own_script(session, script_id)
    number = script.current_version + 1
    version = ScriptVersion(
        script_id=script_id,
        number=number,
        content_md=script.draft_md,
        author="user",
        note=body.note or "Zapisano ręcznie",
    )
    script.current_version = number
    session.add(version)
    session.add(script)
    session.commit()
    session.refresh(version)
    return version


@router.get("/scripts/{script_id}/versions/{number}")
def get_version(script_id: int, number: int, session: SessionDep) -> ScriptVersion:
    _own_script(session, script_id)
    v = session.exec(
        select(ScriptVersion).where(ScriptVersion.script_id == script_id, ScriptVersion.number == number)
    ).first()
    if v is None:
        raise HTTPException(status_code=404)
    return v


class AssistIn(BaseModel):
    action: assist.Action
    selection: str = Field(min_length=1, max_length=assist.MAX_SELECTION)
    before: str = Field(default="", max_length=20_000)
    after: str = Field(default="", max_length=20_000)
    instruction: str = Field(default="", max_length=500)


@router.post("/scripts/{script_id}/assist")
async def assist_script(script_id: int, body: AssistIn, session: SessionDep) -> StreamingResponse:
    """Streams NDJSON: {"t": chunk}… then {"done": final text} or {"error": message}. Nothing is saved."""
    p = require_profile(session)
    script = session.get(Script, script_id)
    if script is None or script.profile_id != p.id:
        raise HTTPException(status_code=404)
    if body.action == "custom" and not body.instruction.strip():
        raise HTTPException(status_code=422, detail="Napisz, co zmienić.")

    async def gen() -> AsyncIterator[str]:
        parts: list[str] = []
        try:
            async for chunk in assist.rewrite(
                p, script, body.action, body.selection, body.before, body.after, body.instruction
            ):
                parts.append(chunk)
                yield json.dumps({"t": chunk}, ensure_ascii=False) + "\n"
            yield (
                json.dumps({"done": assist.finish("".join(parts), body.selection)}, ensure_ascii=False) + "\n"
            )
        except Exception as exc:  # noqa: BLE001 — reported to the editor, which keeps the original text
            log.warning("Asystent edytora: %s", exc)
            yield json.dumps({"error": "AI nie odpowiedziało. Sprawdź, czy silnik AI działa."}) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson")


class ExportIn(BaseModel):
    format: Literal["docx", "pdf"]
    markdown: str | None = Field(default=None, max_length=500_000)  # the editor's current text


EXPORT_TYPES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}


@router.post("/scripts/{script_id}/export")
def export_script(script_id: int, body: ExportIn, session: SessionDep) -> Response:
    from app.services import export

    script = _own_script(session, script_id)
    text = body.markdown if body.markdown is not None else script.draft_md
    try:
        data = (
            export.to_docx(text, script.title) if body.format == "docx" else export.to_pdf(text, script.title)
        )
    except export.ExportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content=data, media_type=EXPORT_TYPES[body.format])


@router.post("/scripts/{script_id}/regenerate")
async def regenerate(script_id: int, body: ScriptOptions, session: SessionDep) -> Job:
    """New AI version; the user's draft is first saved as its own version so nothing is lost."""
    script = _own_script(session, script_id)
    if script.status == "generating":
        raise HTTPException(status_code=409, detail="AI już pisze ten scenariusz.")
    last = session.exec(
        select(ScriptVersion)
        .where(ScriptVersion.script_id == script_id)
        .order_by(col(ScriptVersion.number).desc())
    ).first()
    if script.draft_md.strip() and (last is None or last.content_md != script.draft_md):
        script.current_version += 1
        session.add(
            ScriptVersion(
                script_id=script_id,
                number=script.current_version,
                content_md=script.draft_md,
                author="user",
                note="Twoja wersja przed ponownym generowaniem",
            )
        )
    script.options = body.model_dump()
    session.add(script)
    session.commit()
    session.refresh(script)
    return _start_generation(script)


@router.delete("/scripts/{script_id}")
def delete_script(script_id: int, session: SessionDep) -> dict[str, bool]:
    script = _own_script(session, script_id)
    session.exec(delete(ScriptVersion).where(col(ScriptVersion.script_id) == script_id))
    session.delete(script)
    session.commit()
    return {"ok": True}


# ---------------- titles ----------------


@router.get("/titles/patterns")
def get_title_patterns(session: SessionDep) -> titles.TitlePatterns:
    p = require_profile(session)
    assert p.id is not None
    return titles.title_patterns(p.id)


@router.post("/scripts/{script_id}/titles")
async def suggest_titles(script_id: int, session: SessionDep) -> Job:
    script = _own_script(session, script_id)
    if not script.draft_md.strip():
        raise HTTPException(status_code=409, detail="Scenariusz jest jeszcze pusty.")
    running = jobs.active("titles", script.profile_id)
    if running and running.ref_id == script_id:
        raise HTTPException(status_code=409, detail="AI już wymyśla tytuły.")

    async def fn(ctx: Any) -> dict[str, Any]:
        return await titles.suggest_titles(ctx, script_id)

    label = f"Tytuły: {script.title[:50]}"
    return jobs.submit("titles", label, fn, script.profile_id, PRIORITY_INTERACTIVE, ref_id=script_id)
