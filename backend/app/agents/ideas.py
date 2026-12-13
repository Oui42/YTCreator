"""Ideator: topic proposals from analysed materials, linked to sources and checked against own videos."""

from __future__ import annotations

import logging
import re
from datetime import timedelta
from typing import Any

import numpy as np
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.agents import trends
from app.agents.channel import FormatName
from app.agents.discovery import fmt_views
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, Idea, IdeaSource, Item, ItemAnalysis, OwnVideo, VideoMeta, utcnow
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt
from app.services.embeddings import ensure, own_video_text
from app.services.feedback import learn, reason_label
from app.services.profiles import FORMATS, format_weights

log = logging.getLogger("ytcreator.ideas")

MATERIALS_LIMIT = 30
MIN_RELEVANCE = 55
IDEAS_PER_RUN = 10
DUPLICATE_OWN = 0.86  # similarity to an own video above which the idea is "already done"
DUPLICATE_IDEA = 0.90
REJECTED_DROP = 0.85  # this close to an idea the creator rejected for its topic → not proposed again
REJECTED_WARN = 0.75  # closer than this → lower score
REJECTED_IN_PROMPT = 12


_REFS = re.compile(r"\s*\[(?:M)?\d+(?:\s*[,;]\s*(?:M)?\d+)*\]")


def strip_refs(text: str) -> str:
    """Material numbers like [M3] or [3, 7] mean nothing to the user — sources are shown separately."""
    return _REFS.sub("", text).strip()


class IdeaDraft(BaseModel):
    title: str
    angle: str
    format: FormatName
    audience: str
    effort: str = Field(pattern="^[SML]$")
    rationale: str
    source_ids: list[int] = Field(min_length=1, max_length=6)
    novelty: bool = False


class IdeaBatch(BaseModel):
    ideas: list[IdeaDraft] = Field(max_length=15)


def pick_materials(
    profile_id: int, limit: int = MATERIALS_LIMIT
) -> list[tuple[Item, ItemAnalysis, VideoMeta | None]]:
    """Best analysed items from the last weeks: relevance, freshness, video outliers — mixed kinds."""
    since = utcnow() - timedelta(days=30)
    with Session(get_engine()) as s:
        rows = s.exec(
            select(Item, ItemAnalysis, VideoMeta)
            .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id))
            .join(VideoMeta, col(VideoMeta.item_id) == col(Item.id), isouter=True)
            .where(Item.profile_id == profile_id, ItemAnalysis.relevance >= MIN_RELEVANCE)
        ).all()
    now = utcnow()

    def score(row: Any) -> float:
        item, an, meta = row
        age = (now - item.published_at).days if item.published_at else 15
        fresh = max(0.3, 1 - age / 30)
        boost = 1 + min((meta.outlier_score or 1) if meta else 1, 5) / 10
        return float(an.relevance * fresh * boost)

    fresh_rows: list[tuple[Item, ItemAnalysis, VideoMeta | None]] = [
        (i, a, m) for i, a, m in rows if i.published_at is None or i.published_at >= since
    ]
    videos = sorted((r for r in fresh_rows if r[0].kind == "video"), key=score, reverse=True)
    articles = sorted((r for r in fresh_rows if r[0].kind != "video"), key=score, reverse=True)
    half = limit // 2
    picked = videos[:half] + articles[: limit - min(half, len(videos))]
    if len(picked) < limit:
        picked += videos[half : half + limit - len(picked)]
    return picked[:limit]


async def generate_ideas(
    ctx: JobContext, profile_id: int, run_id: int | None, start: float, span: float
) -> int:
    materials = pick_materials(profile_id)
    if not materials:
        return 0
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        own = list(s.exec(select(OwnVideo).where(OwnVideo.profile_id == profile_id)))
        feedback = learn(s, profile_id)
    in_trend = trends.trend_membership(profile_id)
    weights = format_weights(profile)
    used_formats = {v.format for v in own if v.format} | set(weights)
    favorite = [{"name": n, "weight": w} for n, w in sorted(weights.items(), key=lambda kv: -kv[1])] or [
        {"name": "Tutorial", "weight": 2}
    ]
    novelty_count = 2 if any(f not in used_formats for f in FORMATS) else 0

    numbered = []
    for n, (item, an, meta) in enumerate(materials, 1):
        stats = ""
        if meta:
            stats = f"{meta.channel_title or ''}, {fmt_views(meta.views or 0)} wyśw."
            if meta.outlier_score and meta.outlier_score >= 1.5:
                stats += f", {meta.outlier_score:.1f}× ponad normę kanału".replace(".", ",")
        numbered.append(
            {
                "n": n,
                "kind": "FILM" if item.kind == "video" else "NEWS",
                "title": an.title_pl or item.title,
                "stats": stats,
                "summary": an.summary_pl[:400],
                "trend": trends.describe(in_trend[item.id]) if item.id in in_trend else "",
            }
        )
    prompt = render_prompt(
        "ideator",
        niche=profile.niche,
        subtopics=profile.subtopics,
        audience=profile.audience,
        length=profile.typical_length_min,
        formats=favorite,
        own_videos=[
            f"{v.title} — {v.summary}" if v.summary else v.title
            for v in sorted(
                own, key=lambda v: v.published_at.timestamp() if v.published_at else 0, reverse=True
            )[:40]
        ],
        materials=numbered,
        rejected=[
            f"{i.title} ({reason_label(i.reject_reason)})"
            for i in feedback.rejected_topics[:REJECTED_IN_PROMPT]
        ],
        count=IDEAS_PER_RUN,
        favorite_count=IDEAS_PER_RUN - novelty_count,
        novelty_count=novelty_count,
        all_formats=FORMATS,
    )
    ctx.progress(start, "AI wymyśla tematy filmów…", force=True)
    async with ctx.llm():
        ctx.check()
        batch, _model = await chat_json(Role.MAIN, prompt, IdeaBatch, temperature=0.7, max_tokens=4096)
    ctx.progress(start + span * 0.8, "Sprawdzam pomysły z Twoimi filmami…", force=True)

    drafts = [d for d in batch.ideas if any(1 <= i <= len(materials) for i in d.source_ids)]
    if not drafts:
        return 0
    with Session(get_engine()) as s:
        existing_ideas = list(
            s.exec(
                select(Idea).where(
                    Idea.profile_id == profile_id, Idea.created_at >= utcnow() - timedelta(days=60)
                )
            )
        )
    own_vecs = await ensure("own_video", [(v.id, own_video_text(v)) for v in own if v.id is not None])
    rejected = feedback.rejected_topics
    rejected_vecs = await ensure(
        "idea", [(i.id, f"{i.title}. {i.angle}") for i in rejected if i.id is not None]
    )
    rejected_matrix = np.stack(list(rejected_vecs.values())) if rejected_vecs else None
    idea_vecs = await ensure(
        "idea", [(i.id, f"{i.title}. {i.angle}") for i in existing_ideas if i.id is not None]
    )
    from app.llm.service import embed_texts

    draft_matrix, _ = await embed_texts([f"{d.title}. {d.angle}" for d in drafts])
    own_ids = list(own_vecs)
    own_matrix = np.stack([own_vecs[i] for i in own_ids]) if own_ids else None
    idea_matrix = np.stack(list(idea_vecs.values())) if idea_vecs else None
    own_by_id = {v.id: v for v in own}

    saved = 0
    with Session(get_engine()) as s:
        for draft, vec in zip(drafts, draft_matrix, strict=True):
            similar: list[dict[str, Any]] = []
            max_own = 0.0
            if own_matrix is not None:
                sims = own_matrix @ vec
                order = np.argsort(-sims)[:3]
                max_own = float(sims[order[0]])
                for idx in order:
                    if sims[idx] >= 0.6:
                        v = own_by_id[own_ids[idx]]
                        similar.append(
                            {
                                "youtube_id": v.youtube_id,
                                "title": v.title,
                                "similarity": round(float(sims[idx]), 2),
                            }
                        )
            if max_own >= DUPLICATE_OWN:
                log.info("Pomijam pomysł podobny do własnego filmu: %s", draft.title)
                continue
            if idea_matrix is not None and float((idea_matrix @ vec).max()) >= DUPLICATE_IDEA:
                log.info("Pomijam powtórzony pomysł: %s", draft.title)
                continue
            near_rejected = float((rejected_matrix @ vec).max()) if rejected_matrix is not None else 0.0
            if near_rejected >= REJECTED_DROP:
                log.info("Pomijam pomysł podobny do odrzuconego: %s", draft.title)
                continue
            learned = feedback.format_bias.get(draft.format, 1.0) * feedback.effort_bias.get(
                draft.effort, 1.0
            )
            if near_rejected >= REJECTED_WARN:
                learned *= 0.8
            src_items = [
                materials[i - 1] for i in dict.fromkeys(draft.source_ids) if 1 <= i <= len(materials)
            ]
            relevance = sum(an.relevance for _, an, _ in src_items) / len(src_items) / 100
            outliers = [m.outlier_score for _, _, m in src_items if m and m.outlier_score]
            trend = min(max(outliers, default=1.0) / 4, 1.0) if outliers else 0.4 + 0.1 * len(src_items)
            trend = max(
                [trend] + [trends.trend_strength(in_trend[i.id]) for i, _, _ in src_items if i.id in in_trend]
            )
            fmt_fit = weights.get(draft.format, 0) / 3 if not draft.novelty else 0.5
            base_total = 0.4 * relevance + 0.25 * min(trend, 1.0) + 0.2 * (1 - max_own) + 0.15 * fmt_fit
            idea = Idea(
                profile_id=profile_id,
                run_id=run_id,
                title=draft.title.strip(),
                angle=strip_refs(draft.angle),
                audience=draft.audience,
                format=draft.format,
                effort=draft.effort,
                rationale=strip_refs(draft.rationale),
                novelty=draft.novelty,
                similar_own=similar,
                scores={
                    "fit": round(relevance, 2),
                    "trend": round(min(trend, 1.0), 2),
                    "novelty": round(1 - max(max_own, 0.0), 2),
                    "format": round(fmt_fit, 2),
                    "learned": round(learned, 2),
                    "total": round(min(base_total * learned, 1.0), 2),
                },
            )
            s.add(idea)
            s.flush()
            for item, _, _ in src_items:
                s.add(IdeaSource(idea_id=idea.id, item_id=item.id))  # type: ignore[arg-type]
            saved += 1
        s.commit()
    return saved
