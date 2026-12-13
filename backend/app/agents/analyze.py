"""Prefilter (embeddings, no LLM), video enrichment, NewsScout and VideoScout agents."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.agents.channel import FormatName
from app.collectors import web, youtube
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, Item, ItemAnalysis, Source, VideoMeta
from app.db.session import get_engine
from app.llm.client import OllamaError
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt, untrusted
from app.services.ai_config import load_ai_config
from app.services.embeddings import embed_one, ensure
from app.services.profiles import FORMATS, profile_text

log = logging.getLogger("ytcreator.analyze")

PREFILTER_DAYS = 30
MIN_SIMILARITY = 0.38  # bge-m3 cosine; unrelated texts usually score ≤ 0.35
CHUNK_CHARS = 9000


class ArticleAnalysis(BaseModel):
    title_pl: str
    summary_pl: str
    tags: list[str] = Field(max_length=6)
    key_points: list[str] = Field(max_length=5)
    relevance: int = Field(ge=0, le=100)


class ChunkNotes(BaseModel):
    notes: list[str] = Field(max_length=10)


class VideoAnalysis(BaseModel):
    title_pl: str
    summary_pl: str
    format: FormatName
    hook: str
    why_it_works: str
    tags: list[str] = Field(max_length=6)
    relevance: int = Field(ge=0, le=100)


def budgets() -> tuple[int, int]:
    """(articles, videos) analysed per run — depends on the hardware profile."""
    with Session(get_engine()) as s:
        cfg = load_ai_config(s)
    videos = cfg.profile.max_transcripts_per_run
    articles = {"cpu_min": 10, "basic": 25, "mid_gpu": 40, "strong_gpu": 60, "enthusiast": 80}.get(
        cfg.profile.id, 25
    )
    return articles, videos


def _sim_norm(sim: float) -> float:
    return min(max((sim - 0.3) / 0.35, 0.0), 1.0)


async def prefilter(ctx: JobContext, profile_id: int) -> dict[str, list[int]]:
    """Score new items by similarity to the profile; pick the best within the per-run budget."""
    from app.db.models import utcnow

    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        since = utcnow() - timedelta(days=PREFILTER_DAYS)
        rows = s.exec(
            select(Item, VideoMeta)
            .join(VideoMeta, col(VideoMeta.item_id) == col(Item.id), isouter=True)
            .where(Item.profile_id == profile_id, Item.status == "new")
        ).all()
        rows = [(i, m) for i, m in rows if i.published_at is None or i.published_at >= since]
    if not rows:
        return {"articles": [], "videos": []}
    vecs = await ensure("item", [(i.id, f"{i.title}. {(i.raw_text or '')[:400]}") for i, _ in rows])  # type: ignore[misc]
    pvec = await embed_one(profile_text(profile))
    art_budget, vid_budget = budgets()

    scored_articles: list[tuple[float, int]] = []
    scored_videos: list[tuple[float, int]] = []
    with Session(get_engine()) as s:
        for item, meta in rows:
            assert item.id is not None
            sim = float(vecs[item.id] @ pvec)
            row = s.get(Item, item.id)
            if row is None:
                continue
            row.prefilter_score = round(sim, 3)
            if sim < MIN_SIMILARITY:
                row.status = "filtered"
            elif item.kind == "video":
                outlier = (meta.outlier_score if meta else None) or 1.0
                scored_videos.append((_sim_norm(sim) * (0.4 + min(outlier, 6) / 6), item.id))
            else:
                scored_articles.append((sim, item.id))
            s.add(row)
        s.commit()
    articles = [i for _, i in sorted(scored_articles, reverse=True)[:art_budget]]
    videos = [i for _, i in sorted(scored_videos, reverse=True)[:vid_budget]]
    return {"articles": articles, "videos": videos}


async def enrich_videos(ctx: JobContext, item_ids: list[int], start: float, span: float) -> None:
    """Details (duration, likes, description) and transcripts for selected videos."""
    sem = asyncio.Semaphore(3)
    done = 0

    async def one(item_id: int) -> None:
        nonlocal done
        async with sem:
            ctx.check()
            with Session(get_engine()) as s:
                item = s.get(Item, item_id)
                meta = s.get(VideoMeta, item_id)
            if item is None or meta is None:
                return
            try:
                details = await asyncio.to_thread(youtube.video_details, item.external_id)
            except Exception as exc:  # noqa: BLE001
                log.info("Szczegóły %s: %s", item.external_id, exc)
                details = {}
            text = None
            if meta.transcript_status in ("none", "error"):
                text = await asyncio.to_thread(
                    youtube.transcript, item.external_id, [item.lang or "en", "en"]
                )
            with Session(get_engine()) as s:
                item = s.get(Item, item_id)
                meta = s.get(VideoMeta, item_id)
                assert item is not None and meta is not None
                if details:
                    meta.duration_s = details.get("duration_s") or meta.duration_s
                    meta.likes = details.get("likes")
                    meta.comments = details.get("comments")
                    if details.get("views"):
                        meta.views = details["views"]
                    if details.get("description"):
                        item.raw_text = details["description"]
                if meta.transcript_status in ("none", "error"):
                    meta.transcript = text or ""
                    meta.transcript_status = "ok" if text else "missing"
                s.add(item)
                s.add(meta)
                s.commit()
            done += 1
            ctx.progress(
                start + span * done / max(len(item_ids), 1),
                f"Pobieram transkrypcje filmów ({done}/{len(item_ids)})…",
            )

    await asyncio.gather(*(one(i) for i in item_ids))


async def analyze_articles(
    ctx: JobContext, profile_id: int, item_ids: list[int], start: float, span: float
) -> int:
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
    done = ok = 0
    fetched_full = 0
    for item_id in item_ids:
        ctx.check()
        with Session(get_engine()) as s:
            item = s.get(Item, item_id)
            src = s.get(Source, item.source_id) if item and item.source_id else None
        if item is None:
            continue
        body = item.raw_text or ""
        if len(body) < 400 and fetched_full < 20:
            fetched_full += 1
            full = await asyncio.to_thread(web.article_text, item.url)
            if full:
                body = full
                _update_item(item_id, raw_text=full[:8000])
        prompt = render_prompt(
            "news_scout",
            niche=profile.niche,
            subtopics=profile.subtopics,
            source=src.name if src else (item.author or ""),
            title=item.title,
            body=untrusted(body, 3500),
        )
        try:
            async with ctx.llm():
                ctx.check()
                result, model = await chat_json(Role.FAST, prompt, ArticleAnalysis, temperature=0.2)
            _save_analysis(item_id, {}, result, model, prompt.version)
            ok += 1
        except OllamaError as exc:
            log.warning("Analiza artykułu %s: %s", item_id, exc)
            _update_item(item_id, status="error")
        done += 1
        ctx.progress(
            start + span * done / max(len(item_ids), 1), f"Streszczam nowości ({done}/{len(item_ids)})…"
        )
    return ok


async def analyze_videos(
    ctx: JobContext, profile_id: int, item_ids: list[int], start: float, span: float
) -> int:
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
    done = ok = 0
    for item_id in item_ids:
        ctx.check()
        with Session(get_engine()) as s:
            item = s.get(Item, item_id)
            meta = s.get(VideoMeta, item_id)
        if item is None or meta is None:
            continue
        try:
            notes = ""
            if meta.transcript:
                chunks = [
                    meta.transcript[i : i + CHUNK_CHARS] for i in range(0, len(meta.transcript), CHUNK_CHARS)
                ][:6]
                if len(chunks) == 1 and len(chunks[0]) < 5000:
                    notes = untrusted(chunks[0], 5000)
                else:
                    parts: list[str] = []
                    for idx, chunk in enumerate(chunks, 1):
                        prompt = render_prompt(
                            "video_chunk",
                            title=item.title,
                            channel=meta.channel_title or "",
                            index=idx,
                            total=len(chunks),
                            chunk=untrusted(chunk, CHUNK_CHARS),
                        )
                        async with ctx.llm():
                            ctx.check()
                            res, _ = await chat_json(Role.FAST, prompt, ChunkNotes, temperature=0.2)
                        parts.extend(f"- {n}" for n in res.notes)
                    notes = "\n".join(parts)
            prompt = render_prompt(
                "video_scout",
                niche=profile.niche,
                title=item.title,
                channel=meta.channel_title or "",
                views=meta.views if meta.views is not None else "?",
                outlier=meta.outlier_score if meta.outlier_score is not None else "?",
                minutes=round(meta.duration_s / 60) if meta.duration_s else "?",
                description=untrusted(item.raw_text, 1200),
                notes=notes,
                formats=FORMATS,
            )
            async with ctx.llm():
                ctx.check()
                result, model = await chat_json(Role.FAST, prompt, VideoAnalysis, temperature=0.2)
            extra = {"format": result.format, "hook": result.hook, "why_it_works": result.why_it_works}
            _save_analysis(item_id, extra, result, model, prompt.version)
            ok += 1
        except OllamaError as exc:
            log.warning("Analiza filmu %s: %s", item_id, exc)
            _update_item(item_id, status="error")
        done += 1
        ctx.progress(
            start + span * done / max(len(item_ids), 1),
            f"Analizuję zagraniczne filmy ({done}/{len(item_ids)})…",
        )
    return ok


def _update_item(item_id: int, **fields: Any) -> None:
    with Session(get_engine()) as s:
        item = s.get(Item, item_id)
        if item:
            for k, v in fields.items():
                setattr(item, k, v)
            s.add(item)
            s.commit()


def _save_analysis(item_id: int, extra: dict[str, Any], result: Any, model: str, version: str) -> None:
    with Session(get_engine()) as s:
        row = s.get(ItemAnalysis, item_id) or ItemAnalysis(item_id=item_id)
        row.title_pl = result.title_pl
        row.summary_pl = result.summary_pl
        row.tags = list(result.tags)
        row.key_points = list(getattr(result, "key_points", []) or [])
        row.relevance = int(result.relevance)
        row.extra = extra
        row.model = model
        row.prompt_version = version
        s.add(row)
        item = s.get(Item, item_id)
        if item:
            item.status = "analyzed"
            s.add(item)
        s.commit()
