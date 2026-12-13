"""TrendAnalyst: clusters recent materials by embeddings, measures their dynamics, LLM only names them."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
from pydantic import BaseModel, Field
from sqlmodel import Session, col, delete, select

from app.agents import analyze
from app.core.jobs import JobCancelled, JobContext
from app.db.models import ChannelProfile, Item, ItemAnalysis, Trend, TrendItem, VideoMeta, utcnow
from app.db.session import get_engine
from app.llm.client import OllamaError
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt, untrusted
from app.services.embeddings import ensure

log = logging.getLogger("ytcreator.trends")

TREND_DAYS = 28  # window of materials considered
RECENT_DAYS = 7  # "this week" vs the weekly average of the weeks before
CLUSTER_SIM = 0.70  # bge-m3 cosine to a cluster centre; 0.66 already mixed unrelated topics
MIN_TREND_ITEMS = 3
MIN_SOURCES = 2  # one site writing a lot about something is not a trend
MIN_RELEVANCE = 40  # analysed materials rated lower are off-topic
TREND_MAX = 8  # named and shown per run
REUSE_OVERLAP = 0.6  # same materials as an earlier trend → keep its name (no LLM call)
KEEP_SEEN_OVERLAP = 0.3  # enough overlap to count as the same trend continuing
TITLES_FOR_NAMING = 10


class TrendName(BaseModel):
    label: str = Field(max_length=80)
    description: str
    why_now: str
    in_niche: bool = True


@dataclass
class Material:
    item_id: int
    title: str
    summary: str
    when: datetime
    source: str
    weight: float  # engagement: popular videos count more
    relevance: int | None


@dataclass
class Cluster:
    members: list[Material]
    direction: str = "flat"
    score: float = 0.0
    recent: int = 0
    previous_avg: float = 0.0
    series: list[int] = field(default_factory=list)

    @property
    def ids(self) -> set[int]:
        return {m.item_id for m in self.members}

    @property
    def sources(self) -> int:
        return len({m.source for m in self.members})


def cluster(vectors: np.ndarray, threshold: float = CLUSTER_SIM) -> list[list[int]]:
    """Greedy centroid clustering (two passes) of unit vectors; returns lists of row indices."""
    n = len(vectors)
    if n == 0:
        return []
    centres: list[np.ndarray] = []
    groups: list[list[int]] = []
    for i in range(n):
        vec = vectors[i]
        if centres:
            sims = np.stack(centres) @ vec
            best = int(np.argmax(sims))
            if sims[best] >= threshold:
                groups[best].append(i)
                c = vectors[groups[best]].mean(axis=0)
                centres[best] = c / (np.linalg.norm(c) or 1.0)
                continue
        centres.append(vec)
        groups.append([i])
    # second pass: every item goes to its closest final centre (fixes early, order-dependent choices)
    matrix = np.stack(centres)
    final: dict[int, list[int]] = {}
    for i in range(n):
        sims = matrix @ vectors[i]
        best = int(np.argmax(sims))
        key = best if sims[best] >= threshold else -1 - i
        final.setdefault(key, []).append(i)
    return sorted(final.values(), key=len, reverse=True)


def dynamics(dates: list[datetime], now: datetime, days: int = TREND_DAYS) -> tuple[int, float, list[int]]:
    """(materials in the last week, weekly average of the weeks before, materials per day oldest first)."""
    series = [0] * days
    recent = 0
    earlier = 0
    for d in dates:
        age = (now - d).total_seconds() / 86400
        if age < 0:
            age = 0
        if age >= days:
            continue
        series[days - 1 - int(age)] += 1
        if age < RECENT_DAYS:
            recent += 1
        else:
            earlier += 1
    weeks_before = (days - RECENT_DAYS) / 7
    return recent, earlier / weeks_before, series


def direction(recent: int, previous_avg: float) -> str:
    if previous_avg == 0:
        return "new" if recent >= MIN_TREND_ITEMS else "flat"
    if recent >= previous_avg * 1.5 and recent >= previous_avg + 2:
        return "up"
    if recent <= previous_avg * 0.5:
        return "down"
    return "flat"


GROWTH = {"new": 1.3, "up": 1.3, "flat": 1.0, "down": 0.7}


def score(members: list[Material], dir_: str, now: datetime) -> float:
    """Fresh, popular, widely covered clusters first."""
    weighted = sum(m.weight * math.exp(-max((now - m.when).days, 0) / 10) for m in members)
    sources = len({m.source for m in members})
    return round(math.log1p(weighted) * min(sources, 4) / 4 * GROWTH[dir_], 3)


def overlap(a: set[int], b: set[int]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))


def _load_materials(profile_id: int, now: datetime) -> list[Material]:
    since = now - timedelta(days=TREND_DAYS)
    with Session(get_engine()) as s:
        rows = s.exec(
            select(Item, ItemAnalysis, VideoMeta)
            .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id), isouter=True)
            .join(VideoMeta, col(VideoMeta.item_id) == col(Item.id), isouter=True)
            .where(
                Item.profile_id == profile_id,
                col(Item.status).in_(["new", "analyzed", "duplicate"]),
                col(Item.prefilter_score) >= analyze.MIN_SIMILARITY,
            )
        ).all()
    out: list[Material] = []
    for item, an, meta in rows:
        assert item.id is not None
        when = item.published_at or item.fetched_at
        if when.tzinfo is None:
            when = when.replace(tzinfo=now.tzinfo)
        if when < since:
            continue
        if an is not None and an.relevance < MIN_RELEVANCE:
            continue
        weight = 1.0
        if meta is not None:
            weight += min(math.log1p(meta.outlier_score or 0.0), 2.0)
        out.append(
            Material(
                item_id=item.id,
                title=(an.title_pl if an and an.title_pl else item.title),
                summary=an.summary_pl if an else "",
                when=when,
                source=(meta.channel_id if meta and meta.channel_id else str(item.source_id or item.url)),
                weight=weight,
                relevance=an.relevance if an else None,
            )
        )
    return out


def find_clusters(materials: list[Material], vecs: dict[int, np.ndarray], now: datetime) -> list[Cluster]:
    usable = [m for m in materials if m.item_id in vecs]
    if not usable:
        return []
    matrix = np.stack([vecs[m.item_id] for m in usable])
    found: list[Cluster] = []
    for group in cluster(matrix):
        members = [usable[i] for i in group]
        c = Cluster(members=members)
        if len(members) < MIN_TREND_ITEMS or c.sources < MIN_SOURCES:
            continue
        c.recent, c.previous_avg, c.series = dynamics([m.when for m in members], now)
        if c.recent == 0 and c.previous_avg < 1:
            continue  # quiet for weeks
        c.direction = direction(c.recent, c.previous_avg)
        c.score = score(members, c.direction, now)
        found.append(c)
    return sorted(found, key=lambda c: c.score, reverse=True)


async def analyze_trends(
    ctx: JobContext, profile_id: int, run_id: int | None, start: float = 0.0, span: float = 1.0
) -> int:
    now = utcnow()
    ctx.progress(start, "Szukam tematów, o których robi się głośno…", force=True)
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        previous = list(s.exec(select(Trend).where(Trend.profile_id == profile_id)))
        prev_items: dict[int, set[int]] = {}
        for link in s.exec(select(TrendItem).where(col(TrendItem.trend_id).in_([t.id for t in previous]))):
            prev_items.setdefault(link.trend_id, set()).add(link.item_id)
    materials = _load_materials(profile_id, now)
    with Session(get_engine()) as s:
        items = s.exec(select(Item).where(col(Item.id).in_([m.item_id for m in materials]))).all()
    vecs = await ensure("item", [(i.id, analyze.item_text(i)) for i in items if i.id is not None])
    clusters = find_clusters(materials, vecs, now)

    named: list[tuple[Cluster, TrendName, datetime]] = []
    for c in clusters:
        if len(named) >= TREND_MAX:
            break
        ctx.check()
        first_seen = now
        reuse: TrendName | None = None
        for old in previous:
            ov = overlap(c.ids, prev_items.get(old.id or -1, set()))
            if ov >= KEEP_SEEN_OVERLAP:
                first_seen = min(first_seen, old.first_seen.replace(tzinfo=now.tzinfo))
            if ov >= REUSE_OVERLAP and reuse is None:
                reuse = TrendName(label=old.label, description=old.description, why_now=old.why_now)
        if reuse is None:
            newest = sorted(c.members, key=lambda m: m.when, reverse=True)[:TITLES_FOR_NAMING]
            listing = "\n".join(
                f"- {m.title}" + (f" — {m.summary[:200]}" if m.summary else "") for m in newest
            )
            prompt = render_prompt(
                "trend_namer",
                niche=profile.niche,
                subtopics=profile.subtopics,
                count=len(c.members),
                sources=c.sources,
                recent=c.recent,
                materials=untrusted(listing, 4000),
            )
            try:
                async with ctx.llm():
                    ctx.check()
                    reuse, _ = await chat_json(Role.MAIN, prompt, TrendName, temperature=0.3)
            except JobCancelled:
                raise
            except OllamaError as exc:
                log.warning("Nazwa trendu: %s", exc)
                continue
        if not reuse.in_niche:
            log.info("Pomijam trend spoza tematyki: %s", reuse.label)
            continue
        named.append((c, reuse, first_seen))
        ctx.progress(start + span * len(named) / TREND_MAX, f"Opisuję trendy ({len(named)})…")

    with Session(get_engine()) as s:
        old_ids = [t.id for t in previous]
        if old_ids:
            s.exec(delete(TrendItem).where(col(TrendItem.trend_id).in_(old_ids)))
            s.exec(delete(Trend).where(col(Trend.id).in_(old_ids)))
        for c, name, first_seen in named:
            trend = Trend(
                profile_id=profile_id,
                run_id=run_id,
                label=name.label.strip().rstrip("."),
                description=name.description.strip(),
                why_now=name.why_now.strip(),
                direction=c.direction,
                score=c.score,
                item_count=len(c.members),
                recent_count=c.recent,
                previous_avg=round(c.previous_avg, 2),
                sources_count=c.sources,
                series=c.series,
                first_seen=first_seen,
                updated_at=now,
            )
            s.add(trend)
            s.flush()
            for item_id in c.ids:
                s.add(TrendItem(trend_id=trend.id, item_id=item_id))  # type: ignore[arg-type]
        s.commit()
    return len(named)


def trend_membership(profile_id: int) -> dict[int, Trend]:
    """item id → the trend it belongs to (for the Ideator)."""
    with Session(get_engine()) as s:
        rows = s.exec(
            select(TrendItem, Trend)
            .join(Trend, col(Trend.id) == col(TrendItem.trend_id))
            .where(Trend.profile_id == profile_id)
        ).all()
    return {link.item_id: trend for link, trend in rows}


def trend_strength(trend: Trend) -> float:
    """0–1 contribution of a trend to an idea's 'trend' score."""
    return {"new": 0.85, "up": 0.9, "flat": 0.6, "down": 0.35}.get(trend.direction, 0.5)


def describe(trend: Trend) -> str:
    arrow = {"new": "nowy", "up": "rośnie", "flat": "stabilny", "down": "słabnie"}.get(trend.direction, "")
    return f"{trend.label} ({arrow})"
