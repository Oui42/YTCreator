"""Active creator profile (multi-profile UI comes in stage 2; data is per profile already)."""

from __future__ import annotations

from fastapi import HTTPException
from sqlmodel import Session, select

from app.db.models import ChannelProfile
from app.services.settings_store import get_value, set_value

KEY_ACTIVE = "app.active_profile_id"

FORMATS = [
    "Tutorial",
    "News",
    "Porównanie",
    "Poradnik / teoria",
    "Lista / ranking",
    "Recenzja",
    "Proces / speed art",
    "Ciekawostki",
]


def active_profile(session: Session) -> ChannelProfile | None:
    pid = get_value(session, KEY_ACTIVE)
    if pid is not None:
        p = session.get(ChannelProfile, pid)
        if p is not None:
            return p
    return session.exec(select(ChannelProfile).order_by(ChannelProfile.id)).first()  # type: ignore[arg-type]


def require_profile(session: Session) -> ChannelProfile:
    p = active_profile(session)
    if p is None:
        raise HTTPException(status_code=409, detail="Najpierw dodaj swój kanał (zakładka Mój kanał).")
    return p


def set_active(session: Session, profile_id: int) -> None:
    set_value(session, KEY_ACTIVE, profile_id)


def profile_text(p: ChannelProfile) -> str:
    """Text used to embed the profile for relevance matching."""
    parts = [p.niche, ", ".join(p.subtopics), ", ".join(p.keywords)]
    return ". ".join(x for x in parts if x)


def format_weights(p: ChannelProfile) -> dict[str, int]:
    return {f["name"]: int(f.get("weight", 1)) for f in p.formats if f.get("name")}
