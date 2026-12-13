"""Source upkeep: switch off sources that stopped publishing or keep delivering off-topic material.

Sources the creator added or switched on by hand (origin "user" or stats["pinned"]) are never touched.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func
from sqlmodel import Session, col, select

from app.db.models import Item, ItemAnalysis, Source, utcnow
from app.db.session import get_engine

STALE_DAYS = 120
WEAK_WINDOW_DAYS = 60
WEAK_MIN_ITEMS = 5
WEAK_MAX_RELEVANCE = 30


def _by_hand(src: Source) -> bool:
    return src.origin == "user" or bool((src.stats or {}).get("pinned"))


def mark_stale(profile_id: int, newest: dict[int, datetime | None], now: datetime | None = None) -> int:
    """`newest`: source id → date of its newest publication seen in this collection."""
    now = now or utcnow()
    changed = 0
    with Session(get_engine()) as s:
        for source_id, last in newest.items():
            src = s.get(Source, source_id)
            if src is None or src.profile_id != profile_id or src.type == "hn":
                continue
            if last is not None:
                src.stats = {**(src.stats or {}), "newest": last.isoformat()}
            if (
                not _by_hand(src)
                and src.status == "active"
                and last is not None
                and now - last > timedelta(days=STALE_DAYS)
            ):
                src.status, src.enabled = "stale", False
                src.score_reason = (
                    f"Brak nowych publikacji od {(now - last).days} dni — wyłączone automatycznie"
                )
                changed += 1
            s.add(src)
        s.commit()
    return changed


def demote_weak(profile_id: int) -> list[dict[str, Any]]:
    """Active sources whose recent analysed material is mostly off-topic go back to proposals."""
    since = utcnow() - timedelta(days=WEAK_WINDOW_DAYS)
    demoted = []
    with Session(get_engine()) as s:
        rows = s.exec(
            select(Item.source_id, func.count(), func.avg(ItemAnalysis.relevance))
            .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id))
            .where(Item.profile_id == profile_id, col(Item.fetched_at) >= since)
            .group_by(col(Item.source_id))
        ).all()
        for source_id, count, avg in rows:
            if source_id is None or count < WEAK_MIN_ITEMS or avg is None or avg >= WEAK_MAX_RELEVANCE:
                continue
            src = s.get(Source, source_id)
            if src is None or _by_hand(src) or src.status != "active":
                continue
            src.status, src.enabled = "proposed", False
            src.score_reason = (
                f"Mało trafne materiały (średnio {round(avg)}% z {count}) — przeniesione do propozycji"
            )
            s.add(src)
            demoted.append({"id": src.id, "name": src.name, "avg": round(avg)})
        s.commit()
    return demoted
