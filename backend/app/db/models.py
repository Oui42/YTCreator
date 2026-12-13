"""Database tables (see docs/02-architektura.md). Everything creator-specific belongs to a channel_profile."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, Column, LargeBinary, Text, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


def JsonCol(default: Any = None) -> Any:  # noqa: N802 — reads like a type in table definitions
    return Field(default_factory=lambda: default() if callable(default) else default, sa_column=Column(JSON))


def TextCol(nullable: bool = True) -> Any:  # noqa: N802
    return Field(default=None if nullable else "", sa_column=Column(Text, nullable=nullable))


class Setting(SQLModel, table=True):
    """Key/value store for application settings; value is JSON text."""

    key: str = Field(primary_key=True, max_length=200)
    value: str
    updated_at: datetime = Field(default_factory=utcnow)


class ChannelProfile(SQLModel, table=True):
    __tablename__ = "channel_profile"

    id: int | None = Field(default=None, primary_key=True)
    name: str = ""
    youtube_channel_id: str | None = Field(default=None, index=True)
    channel_url: str | None = None
    thumbnail_url: str | None = None
    subscribers: int | None = None
    language: str = "pl"
    niche: str = ""
    subtopics: list[str] = JsonCol(list)
    keywords: list[str] = JsonCol(list)
    keywords_en: list[str] = JsonCol(list)
    search_languages: list[str] = JsonCol(lambda: ["en"])
    formats: list[dict[str, Any]] = JsonCol(list)  # [{name, weight}]
    typical_length_min: int = 10
    audience: str = ""
    style_notes: str = TextCol()
    style_guide: dict[str, Any] = JsonCol(dict)  # ChannelAnalyst result, editable by the creator
    style_analyzed_at: datetime | None = None
    editing_style: dict[str, Any] = JsonCol(dict)  # EditingStyle: pace of the creator's own videos
    voice: dict[str, Any] = JsonCol(dict)  # stage 7: consent, reference sample, pronunciation, voice settings
    status: str = "draft"  # draft | active
    profile_origin: str = "manual"  # auto | manual
    last_discovery_at: datetime | None = None
    last_run_at: datetime | None = None
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class OwnVideo(SQLModel, table=True):
    __tablename__ = "own_video"
    __table_args__ = (UniqueConstraint("profile_id", "youtube_id"),)

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    youtube_id: str
    title: str
    description: str = TextCol()
    published_at: datetime | None = None
    views: int | None = None
    duration_s: int | None = None
    format: str | None = None
    transcript: str = TextCol()
    summary: str = TextCol()  # ChannelAnalyst: what the video covers
    topics: list[str] = JsonCol(list)


class Source(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("profile_id", "type", "external_id"),)

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    type: str  # yt_channel | rss
    name: str
    url: str
    external_id: str  # channel id or feed url
    language: str | None = None
    enabled: bool = True
    origin: str = "discovered"  # discovered | catalog | user
    status: str = "active"  # active | proposed | blocked | stale
    score: float = 0.0
    score_reason: str = ""
    stats: dict[str, Any] = JsonCol(dict)
    last_fetched_at: datetime | None = None
    last_error: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Item(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("profile_id", "content_hash"),)

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    source_id: int | None = Field(default=None, foreign_key="source.id", index=True)
    kind: str  # article | video
    external_id: str
    url: str
    title: str
    author: str | None = None
    published_at: datetime | None = Field(default=None, index=True)
    fetched_at: datetime = Field(default_factory=utcnow)
    raw_text: str = TextCol()
    lang: str | None = None
    content_hash: str
    prefilter_score: float | None = None
    status: str = "new"  # new | filtered | analyzed | error


class VideoMeta(SQLModel, table=True):
    __tablename__ = "video_meta"

    item_id: int = Field(foreign_key="item.id", primary_key=True)
    channel_id: str | None = None
    channel_title: str | None = None
    duration_s: int | None = None
    views: int | None = None
    likes: int | None = None
    comments: int | None = None
    thumbnail_url: str | None = None
    channel_median_views: float | None = None
    outlier_score: float | None = None
    transcript_status: str = "none"  # none | ok | missing | error
    transcript: str = TextCol()


class ItemAnalysis(SQLModel, table=True):
    __tablename__ = "item_analysis"

    item_id: int = Field(foreign_key="item.id", primary_key=True)
    title_pl: str = ""
    summary_pl: str = TextCol(nullable=False)
    tags: list[str] = JsonCol(list)
    relevance: int = 0
    key_points: list[str] = JsonCol(list)
    extra: dict[str, Any] = JsonCol(dict)
    model: str = ""
    prompt_version: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Embedding(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("kind", "ref_id", "model"),)

    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)  # item | own_video | idea | profile
    ref_id: int = Field(index=True)
    model: str
    dim: int
    vector: bytes = Field(sa_column=Column(LargeBinary, nullable=False))


class Run(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    status: str = "running"  # running | done | failed | cancelled
    started_at: datetime = Field(default_factory=utcnow)
    finished_at: datetime | None = None
    stats: dict[str, Any] = JsonCol(dict)
    hardware_profile: str | None = None


class Idea(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    run_id: int | None = Field(default=None, foreign_key="run.id")
    title: str
    angle: str = TextCol(nullable=False)
    audience: str = ""
    format: str = ""
    effort: str = "M"  # S | M | L
    rationale: str = TextCol(nullable=False)
    scores: dict[str, float] = JsonCol(dict)
    novelty: bool = False  # "try something new" format
    similar_own: list[dict[str, Any]] = JsonCol(list)  # [{youtube_id, title, similarity}]
    status: str = "new"  # new | saved | rejected | scripted
    reject_reason: str | None = None
    origin: str = "ai"  # ai | user
    created_at: datetime = Field(default_factory=utcnow, index=True)


class IdeaSource(SQLModel, table=True):
    __tablename__ = "idea_source"

    idea_id: int = Field(foreign_key="idea.id", primary_key=True)
    item_id: int = Field(foreign_key="item.id", primary_key=True)


class Script(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    idea_id: int | None = Field(default=None, foreign_key="idea.id")
    title: str
    options: dict[str, Any] = JsonCol(dict)
    draft_md: str = TextCol(nullable=False)
    current_version: int = 0
    status: str = "draft"  # generating | draft | ready | recorded
    extras: dict[str, Any] = JsonCol(
        dict
    )  # {"titles": [...], "titles_at": iso} — suggestions, not the script
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Thumbnail(SQLModel, table=True):
    """One rendered thumbnail proposal (1920x1080) for a script; a batch has up to 3."""

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    script_id: int = Field(foreign_key="script.id", index=True)
    batch: int = 1
    n: int = 1
    concept: dict[str, Any] = JsonCol(dict)  # headline, subline, layout, palette, image_prompt, …
    background: dict[str, Any] = JsonCol(dict)  # {kind: gradient|photo|frame|generated, path?, time_s?}
    image_path: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class RoughCut(SQLModel, table=True):
    """Automatic first edit of a raw recording, exported as a Premiere-compatible XML timeline."""

    __tablename__ = "rough_cut"

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    script_id: int | None = Field(default=None, foreign_key="script.id", index=True)
    source_path: str
    status: str = "processing"  # processing | done | failed
    settings: dict[str, Any] = JsonCol(dict)  # max_pause, padding, remove_retakes
    media: dict[str, Any] = JsonCol(dict)  # fps, width, height, duration, sample_rate
    result: dict[str, Any] = JsonCol(dict)  # keep segments, removed, markers, shots, words, stats
    broll: dict[str, Any] = JsonCol(dict)  # b-roll plan (stage 6): status, items, recordings folder
    xml_path: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class Voiceover(SQLModel, table=True):
    """Stage 7: a script read in the creator's (cloned) voice; optionally an avatar video; then a timeline."""

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    script_id: int = Field(foreign_key="script.id", index=True)
    status: str = "processing"  # processing | done | failed
    settings: dict[str, Any] = JsonCol(dict)  # exaggeration, cfg_weight, pause_s, script version
    chunks: list[dict[str, Any]] = JsonCol(list)  # [{n, text, spoken, section, pause_after}]
    result: dict[str, Any] = JsonCol(dict)  # duration, timings [{n, start, end}], words, srt path
    audio_path: str = ""
    avatar: dict[str, Any] = JsonCol(dict)  # stage 7c: status, source footage, preview, video path
    rough_cut_id: int | None = Field(default=None, foreign_key="rough_cut.id")
    error: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class ScriptVersion(SQLModel, table=True):
    __tablename__ = "script_version"
    __table_args__ = (UniqueConstraint("script_id", "number"),)

    id: int | None = Field(default=None, primary_key=True)
    script_id: int = Field(foreign_key="script.id", index=True)
    number: int
    content_md: str = TextCol(nullable=False)
    author: str = "ai"  # ai | user
    model: str | None = None
    note: str | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    profile_id: int | None = Field(default=None, index=True)
    type: str
    ref_id: int | None = None  # e.g. script id for script generation
    title: str
    status: str = "queued"  # queued | running | done | failed | cancelled
    progress: float = 0.0
    message: str = ""
    error: str | None = None
    result: dict[str, Any] = JsonCol(dict)
    created_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None


class Trend(SQLModel, table=True):
    """A cluster of materials about one topic with its recent dynamics (TrendAnalyst)."""

    id: int | None = Field(default=None, primary_key=True)
    profile_id: int = Field(foreign_key="channel_profile.id", index=True)
    run_id: int | None = Field(default=None, foreign_key="run.id")
    label: str
    description: str = TextCol(nullable=False)
    why_now: str = TextCol(nullable=False)
    direction: str = "flat"  # new | up | flat | down
    score: float = 0.0
    item_count: int = 0
    recent_count: int = 0  # materials in the last 7 days
    previous_avg: float = 0.0  # weekly average in the 3 weeks before
    sources_count: int = 0
    series: list[int] = JsonCol(list)  # materials per day, oldest first (TREND_DAYS long)
    first_seen: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class TrendItem(SQLModel, table=True):
    __tablename__ = "trend_item"

    trend_id: int = Field(foreign_key="trend.id", primary_key=True)
    item_id: int = Field(foreign_key="item.id", primary_key=True)
