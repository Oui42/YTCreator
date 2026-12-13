"""TitleCrafter: title patterns of the best videos in the niche (no LLM) and AI title suggestions."""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.agents.discovery import LANGUAGE_NAMES
from app.agents.style import style_text
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, Item, ItemAnalysis, OwnVideo, Script, VideoMeta, utcnow
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt, untrusted

PATTERN_DAYS = 120  # foreign videos considered for patterns
MIN_RELEVANCE = 55  # same threshold as ideas: only videos from the creator's niche
TOP_SHARE = 0.3  # the best 30% (by outlier score, else views) vs all relevant videos
MIN_VIDEOS = 8  # fewer than this → patterns are not shown (too little data)
TITLE_COUNT = 8

_EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿]")
_NOT_CONTENT = re.compile(r"#+\s*(propozycje tytułu|pomysły na miniaturę|źródła|do weryfikacji)", re.I)
_BRACKETS = re.compile(r"[(\[【「].+?[)\]】」]")
_HOW = re.compile(r"^(how|jak|wie|cómo|como|comment|so)\b", re.I)


@dataclass(frozen=True)
class Feature:
    key: str
    label: str  # shown to the creator (Polish, like other backend texts)
    test: Any


def _has_caps_word(t: str) -> bool:
    return any(len(w) >= 3 and w.isupper() and w.isalpha() for w in re.findall(r"\w+", t))


FEATURES: list[Feature] = [
    Feature("number", "Liczba w tytule (np. „5 sposobów”, „2027”)", lambda t: bool(re.search(r"\d", t))),
    Feature("starts_number", "Zaczyna się od liczby", lambda t: bool(re.match(r"\s*\d", t))),
    Feature("question", "Pytanie", lambda t: "?" in t or "？" in t),
    Feature(
        "brackets",
        "Dopisek w nawiasie, np. (Poradnik)",
        lambda t: bool(re.search(r"[(\[【「].+?[)\]】」]", t)),
    ),
    Feature(
        "separator", "Dwie części: dwukropek, myślnik lub |", lambda t: bool(re.search(r"[:|–—]| - ", t))
    ),
    Feature("caps", "Słowo WIELKIMI LITERAMI", _has_caps_word),
    Feature("exclaim", "Wykrzyknik", lambda t: "!" in t or "！" in t),
    Feature("emoji", "Emoji", lambda t: bool(_EMOJI.search(t))),
    Feature("versus", "Porównanie (vs)", lambda t: bool(re.search(r"\bvs\.?\b|\bversus\b", t, re.I))),
    Feature("how", "Zaczyna się od „Jak…”", lambda t: bool(_HOW.match(t.strip()))),
]


class Pattern(BaseModel):
    key: str
    label: str
    share_top: float  # share of the best videos with this feature
    share_all: float
    lift: float  # share_top / share_all
    examples: list[str]


class TitlePatterns(BaseModel):
    videos: int
    top_videos: int
    median_length: int  # characters, best videos
    median_words: int
    patterns: list[Pattern]  # sorted: most typical for the best videos first
    top_titles: list[dict[str, Any]]  # [{title, url, views, outlier, channel}]
    own_top: list[dict[str, Any]]  # creator's best videos [{title, views}]


def _load_videos(profile_id: int) -> list[dict[str, Any]]:
    since = utcnow() - timedelta(days=PATTERN_DAYS)
    with Session(get_engine()) as s:
        rows = s.exec(
            select(Item, VideoMeta, ItemAnalysis)
            .join(VideoMeta, col(VideoMeta.item_id) == Item.id)
            .join(ItemAnalysis, col(ItemAnalysis.item_id) == Item.id)
            .where(Item.profile_id == profile_id, Item.kind == "video")
            .where(col(Item.published_at) >= since, ItemAnalysis.relevance >= MIN_RELEVANCE)
        ).all()
    return [
        {
            "title": item.title,
            "url": item.url,
            "views": meta.views or 0,
            "outlier": meta.outlier_score,
            "channel": meta.channel_title,
        }
        for item, meta, _a in rows
    ]


def compute_patterns(videos: list[dict[str, Any]], own: list[dict[str, Any]] | None = None) -> TitlePatterns:
    ranked = sorted(videos, key=lambda v: (v["outlier"] or 0.0, v["views"]), reverse=True)
    top = ranked[: max(1, round(len(ranked) * TOP_SHARE))] if ranked else []
    patterns: list[Pattern] = []
    for f in FEATURES:
        in_top = [v["title"] for v in top if f.test(v["title"])]
        in_all = [v["title"] for v in ranked if f.test(v["title"])]
        share_top = len(in_top) / len(top) if top else 0.0
        share_all = len(in_all) / len(ranked) if ranked else 0.0
        if not in_top:
            continue
        lift = share_top / share_all if share_all else 1.0
        patterns.append(
            Pattern(
                key=f.key,
                label=f.label,
                share_top=round(share_top, 2),
                share_all=round(share_all, 2),
                lift=round(lift, 2),
                examples=in_top[:3],
            )
        )
    patterns.sort(key=lambda p: (p.lift * p.share_top, p.share_top), reverse=True)
    lengths = [len(v["title"]) for v in top] or [0]
    words = [len(v["title"].split()) for v in top] or [0]
    return TitlePatterns(
        videos=len(ranked),
        top_videos=len(top),
        median_length=int(statistics.median(lengths)),
        median_words=int(statistics.median(words)),
        patterns=patterns,
        top_titles=[{**v, "outlier": round(v["outlier"], 1) if v["outlier"] else None} for v in top[:12]],
        own_top=own or [],
    )


def title_patterns(profile_id: int) -> TitlePatterns:
    with Session(get_engine()) as s:
        own = s.exec(
            select(OwnVideo)
            .where(OwnVideo.profile_id == profile_id, col(OwnVideo.views).is_not(None))
            .order_by(col(OwnVideo.views).desc())
            .limit(5)
        ).all()
    own_top = [{"title": o.title, "views": o.views} for o in own]
    return compute_patterns(_load_videos(profile_id), own_top)


class TitleIdea(BaseModel):
    title: str = Field(max_length=120)
    pattern: str = Field(default="", max_length=120)  # which pattern it uses
    why: str = Field(default="", max_length=300)


class TitleList(BaseModel):
    titles: list[TitleIdea] = Field(default_factory=list)


def _script_digest(markdown: str, limit: int = 2500) -> str:
    """Headings and first sentences — enough to know what the video is about."""
    lines: list[str] = []
    skip = False
    for raw in markdown.splitlines():
        line = raw.strip()
        if line.startswith("#"):
            skip = bool(
                re.match(r"#+\s*(propozycje tytułu|pomysły na miniaturę|źródła|do weryfikacji)", line, re.I)
            )
            if not skip:
                lines.append(line)
            continue
        if skip or not line or line.startswith(">"):
            continue
        lines.append(line[:240])
    return "\n".join(lines)[:limit]


async def suggest_titles(ctx: JobContext, script_id: int) -> dict[str, Any]:
    with Session(get_engine()) as s:
        script = s.get(Script, script_id)
        if script is None:
            raise ValueError("Nie ma takiego scenariusza.")
        profile = s.get(ChannelProfile, script.profile_id)
        assert profile is not None and profile.id is not None
        title, digest = script.title, _script_digest(script.draft_md)
        profile_id = profile.id
        language = LANGUAGE_NAMES.get(profile.language, profile.language)
        niche, style = profile.niche, style_text(profile)
    ctx.progress(0.1, "Sprawdzam, jakie tytuły mają najlepsze filmy…", force=True)
    pats = title_patterns(profile_id)
    examples = "\n".join(f"- {t['title']}" for t in pats.top_titles[:10])
    prompt = render_prompt(
        "title_crafter",
        niche=niche,
        language=language,
        style=style,
        title=title,
        digest=untrusted(digest, 2600),
        count=TITLE_COUNT,
        median_length=pats.median_length,
        patterns=[p.label for p in pats.patterns[:5]] if pats.videos >= MIN_VIDEOS else [],
        examples=untrusted(examples, 1500) if pats.videos else "",
        own=[o["title"] for o in pats.own_top],
    )
    ctx.progress(0.3, "AI wymyśla tytuły…", force=True)
    async with ctx.llm():
        result, model = await chat_json(Role.WRITER, prompt, TitleList, temperature=0.7)
    seen: set[str] = set()
    titles = []
    for t in result.titles:
        clean = t.title.strip().strip('"„”').strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            titles.append(
                {"title": clean, "pattern": t.pattern.strip(), "why": t.why.strip(), "length": len(clean)}
            )
    with Session(get_engine()) as s:
        script = s.get(Script, script_id)
        assert script is not None
        script.extras = {
            **(script.extras or {}),
            "titles": titles,
            "titles_at": utcnow().isoformat(),
            "titles_model": model,
        }
        s.add(script)
        s.commit()
    return {"titles": len(titles)}
