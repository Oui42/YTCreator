"""'Odśwież analizę' — the whole pipeline as one cancellable job."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from typing import Any

from sqlmodel import Session, select

from app.agents import analyze, collect, discovery, ideas, maintenance, trends
from app.core.jobs import JobContext, jobs
from app.db.models import ChannelProfile, Job, Run, Source, utcnow
from app.db.session import get_engine
from app.services.ai_config import load_ai_config
from app.services.schedule import load_schedule

REDISCOVER_DAYS = 7  # look for new sources about once a week
MINUTE = 60.0  # seconds; patched in tests


async def full_run(ctx: JobContext, profile_id: int) -> dict[str, Any]:
    with Session(get_engine()) as s:
        cfg = load_ai_config(s)
        limit = load_schedule(s).max_minutes
        run = Run(profile_id=profile_id, hardware_profile=cfg.profile.id)
        s.add(run)
        s.commit()
        s.refresh(run)
        run_id = run.id
        has_sources = s.exec(
            select(Source.id).where(Source.profile_id == profile_id, Source.status == "active")
        ).first()
        profile = s.get(ChannelProfile, profile_id)
        last = profile.last_discovery_at if profile else None
        rediscover = not has_sources or last is None or utcnow() - last > timedelta(days=REDISCOVER_DAYS)
    if limit:
        # analysis stops when time is up; trends and ideas still run on what is already analysed
        ctx.deadline = asyncio.get_running_loop().time() + limit * MINUTE
    stats: dict[str, Any] = {}
    try:
        if rediscover:
            stats["discovery"] = await discovery.discover(ctx, profile_id, 0.0, 0.2)
        base = 0.2 if rediscover else 0.0
        stats["collect"] = await collect.collect(ctx, profile_id, base, 0.15)
        ctx.progress(base + 0.16, "Wybieram najciekawsze materiały…", force=True)
        selected = await analyze.prefilter(ctx, profile_id)
        stats["selected"] = {k: len(v) for k, v in selected.items()}
        rest = 1 - (base + 0.2)
        p = base + 0.2
        asr_count = await analyze.enrich_videos(ctx, selected["videos"], p, rest * 0.12)
        if asr_count:
            stats["asr"] = asr_count
        p += rest * 0.12
        stats["articles"] = await analyze.analyze_articles(
            ctx, profile_id, selected["articles"], p, rest * 0.28
        )
        p += rest * 0.28
        stats["videos"] = await analyze.analyze_videos(ctx, profile_id, selected["videos"], p, rest * 0.3)
        p += rest * 0.3
        if ctx.out_of_time():
            stats["time_limited"] = True
        stats["demoted"] = maintenance.demote_weak(profile_id)
        stats["trends"] = await trends.analyze_trends(ctx, profile_id, run_id, p, rest * 0.1)
        p += rest * 0.1
        stats["ideas"] = await ideas.generate_ideas(ctx, profile_id, run_id, p, 1 - p)
        status = "done"
        return stats
    except BaseException as exc:
        status = "cancelled" if exc.__class__.__name__ == "JobCancelled" else "failed"
        raise
    finally:
        with Session(get_engine()) as s:
            finished = s.get(Run, run_id)
            if finished:
                finished.status = status
                finished.finished_at = utcnow()
                finished.stats = stats
                s.add(finished)
            profile = s.get(ChannelProfile, profile_id)
            if profile and status == "done":
                profile.last_run_at = utcnow()
                s.add(profile)
            s.commit()


def submit_run(profile_id: int, scheduled: bool = False) -> Job:
    async def fn(ctx: JobContext) -> dict[str, Any]:
        return await full_run(ctx, profile_id)

    title = "Zaplanowana analiza" if scheduled else "Odświeżanie analizy"
    return jobs.submit("run", title, fn, profile_id=profile_id)
