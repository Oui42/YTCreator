"""Collect new items from all active sources (YouTube channel RSS, website feeds)."""

from __future__ import annotations

import asyncio
import logging
import math
import statistics
from datetime import datetime, timedelta
from typing import Any

from sqlmodel import Session, col, select

from app.agents import maintenance
from app.collectors import hn, web, youtube
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, Item, Source, VideoMeta, utcnow
from app.db.session import get_engine

log = logging.getLogger("ytcreator.collect")
MAX_AGE_DAYS = 45
HN_QUERIES = 4


def outlier_score(
    views: int | None, median: float | None, published: datetime | None, now: datetime
) -> float | None:
    """How much better than the channel's usual result, corrected for the video's age."""
    if views is None or not median:
        return None
    age_days = max((now - published).total_seconds() / 86400, 1.0) if published else 30.0
    expected = median * min(1.0, math.sqrt(age_days / 14))
    return round(views / max(expected, 1.0), 2)


async def collect(ctx: JobContext, profile_id: int, start: float = 0.0, span: float = 1.0) -> dict[str, Any]:
    with Session(get_engine()) as s:
        sources = list(
            s.exec(
                select(Source).where(
                    Source.profile_id == profile_id, col(Source.enabled).is_(True), Source.status == "active"
                )
            )
        )
        profile = s.get(ChannelProfile, profile_id)
        hn_queries = (profile.keywords_en or profile.keywords)[:HN_QUERIES] if profile else []
    total = len(sources)
    done = 0
    counts = {"new": 0, "updated": 0, "errors": 0}
    newest: dict[int, datetime | None] = {}
    sem = asyncio.Semaphore(6)
    cutoff = utcnow() - timedelta(days=MAX_AGE_DAYS)

    async def one(src: Source) -> None:
        nonlocal done
        async with sem:
            ctx.check()
            try:
                dates: list[datetime] = []
                if src.type == "yt_channel":
                    entries = await asyncio.to_thread(youtube.channel_rss, src.external_id)
                    dates = [e.published_at for e in entries if e.published_at]
                    _store_videos(profile_id, src, entries, cutoff, counts)
                elif src.type == "rss":
                    info = await asyncio.to_thread(web.fetch_feed, src.external_id, 40)
                    dates = [e.published_at for e in info.entries if e.published_at]
                    _store_articles(profile_id, src, info.entries, cutoff, counts)
                elif src.type == "hn":
                    found: dict[str, web.FeedEntry] = {}
                    for q in hn_queries:
                        for e in await asyncio.to_thread(hn.search_stories, q, MAX_AGE_DAYS, 15):
                            found.setdefault(e.url, e)
                    _store_articles(profile_id, src, list(found.values()), cutoff, counts)
                if src.id is not None:
                    newest[src.id] = max(dates) if dates else None
                _mark(src.id, None)
            except Exception as exc:  # noqa: BLE001 — one broken source never stops the run
                counts["errors"] += 1
                log.warning("Źródło %s: %s", src.name, exc)
                _mark(src.id, str(exc)[:300] or exc.__class__.__name__)
            done += 1
            ctx.progress(start + span * done / max(total, 1), f"Pobieram nowości ze źródeł ({done}/{total})…")

    await asyncio.gather(*(one(src) for src in sources))
    counts["stale"] = maintenance.mark_stale(profile_id, newest)
    return counts


def _mark(source_id: int | None, error: str | None) -> None:
    with Session(get_engine()) as s:
        src = s.get(Source, source_id)
        if src:
            src.last_fetched_at = utcnow()
            src.last_error = error
            s.add(src)
            s.commit()


def _store_videos(
    profile_id: int, src: Source, entries: list[youtube.VideoEntry], cutoff: datetime, counts: dict[str, int]
) -> None:
    views = [e.views for e in entries if e.views is not None]
    median = statistics.median(views) if views else None
    now = utcnow()
    with Session(get_engine()) as s:
        for e in entries:
            if e.published_at and e.published_at < cutoff:
                continue
            h = web.content_hash("yt", e.video_id)
            item = s.exec(select(Item).where(Item.profile_id == profile_id, Item.content_hash == h)).first()
            if item is None:
                item = Item(
                    profile_id=profile_id,
                    source_id=src.id,
                    kind="video",
                    external_id=e.video_id,
                    url=e.url,
                    title=e.title,
                    author=e.channel_name or src.name,
                    published_at=e.published_at,
                    raw_text=e.description[:5000],
                    lang=src.language,
                    content_hash=h,
                )
                s.add(item)
                s.flush()
                counts["new"] += 1
            else:
                counts["updated"] += 1
            meta = s.get(VideoMeta, item.id) or VideoMeta(item_id=item.id)  # type: ignore[arg-type]
            meta.channel_id = e.channel_id
            meta.channel_title = e.channel_name or src.name
            meta.views = e.views if e.views is not None else meta.views
            meta.thumbnail_url = e.thumbnail_url or meta.thumbnail_url
            meta.channel_median_views = median
            meta.outlier_score = outlier_score(meta.views, median, e.published_at, now)
            s.add(meta)
        s.commit()


def _store_articles(
    profile_id: int, src: Source, entries: list[web.FeedEntry], cutoff: datetime, counts: dict[str, int]
) -> None:
    with Session(get_engine()) as s:
        for e in entries:
            if e.published_at and e.published_at < cutoff:
                continue
            url = web.canonical_url(e.url)
            h = web.content_hash(url)
            exists = s.exec(
                select(Item.id).where(Item.profile_id == profile_id, Item.content_hash == h)
            ).first()
            if exists:
                counts["updated"] += 1
                continue
            s.add(
                Item(
                    profile_id=profile_id,
                    source_id=src.id,
                    kind="article",
                    external_id=url,
                    url=e.url,
                    title=e.title,
                    author=e.author or src.name,
                    published_at=e.published_at,
                    raw_text=e.summary,
                    lang=src.language,
                    content_hash=h,
                )
            )
            counts["new"] += 1
        s.commit()
