"""Creator profiles: the active one, switching, and deleting a profile with all its data."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi import HTTPException
from sqlmodel import Session, col, delete, select

from app.core.config import get_settings
from app.db.models import (
    ChannelProfile,
    Embedding,
    Idea,
    IdeaSource,
    Item,
    ItemAnalysis,
    Job,
    OwnVideo,
    RoughCut,
    Run,
    Script,
    ScriptVersion,
    Source,
    Thumbnail,
    Trend,
    TrendItem,
    VideoMeta,
    Voiceover,
)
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


def delete_profile(session: Session, profile_id: int) -> None:
    """Remove a profile and everything that belongs to it (sources, materials, ideas, scripts, history)."""
    item_ids = list(session.exec(select(Item.id).where(Item.profile_id == profile_id)))
    idea_ids = list(session.exec(select(Idea.id).where(Idea.profile_id == profile_id)))
    own_ids = list(session.exec(select(OwnVideo.id).where(OwnVideo.profile_id == profile_id)))
    script_ids = list(session.exec(select(Script.id).where(Script.profile_id == profile_id)))
    trend_ids = list(session.exec(select(Trend.id).where(Trend.profile_id == profile_id)))
    files = [
        Path(p) for p in session.exec(select(Thumbnail.image_path).where(Thumbnail.profile_id == profile_id))
    ]
    files += [
        Path(p) for p in session.exec(select(RoughCut.xml_path).where(RoughCut.profile_id == profile_id)) if p
    ]
    cut_ids = [c for c in session.exec(select(RoughCut.id).where(RoughCut.profile_id == profile_id)) if c]
    vo_ids = [v for v in session.exec(select(Voiceover.id).where(Voiceover.profile_id == profile_id)) if v]
    stmts = [
        delete(Voiceover).where(col(Voiceover.profile_id) == profile_id),
        delete(Thumbnail).where(col(Thumbnail.profile_id) == profile_id),
        delete(RoughCut).where(col(RoughCut.profile_id) == profile_id),
        delete(TrendItem).where(col(TrendItem.trend_id).in_(trend_ids)),
        delete(Trend).where(col(Trend.profile_id) == profile_id),
        delete(ScriptVersion).where(col(ScriptVersion.script_id).in_(script_ids)),
        delete(Script).where(col(Script.profile_id) == profile_id),
        delete(IdeaSource).where(col(IdeaSource.idea_id).in_(idea_ids)),
        delete(Embedding).where(col(Embedding.kind) == "idea", col(Embedding.ref_id).in_(idea_ids)),
        delete(Embedding).where(col(Embedding.kind) == "item", col(Embedding.ref_id).in_(item_ids)),
        delete(Embedding).where(col(Embedding.kind) == "own_video", col(Embedding.ref_id).in_(own_ids)),
        delete(Idea).where(col(Idea.profile_id) == profile_id),
        delete(ItemAnalysis).where(col(ItemAnalysis.item_id).in_(item_ids)),
        delete(VideoMeta).where(col(VideoMeta.item_id).in_(item_ids)),
        delete(Item).where(col(Item.profile_id) == profile_id),
        delete(Source).where(col(Source.profile_id) == profile_id),
        delete(OwnVideo).where(col(OwnVideo.profile_id) == profile_id),
        delete(Run).where(col(Run.profile_id) == profile_id),
        delete(Job).where(col(Job.profile_id) == profile_id),
        delete(ChannelProfile).where(col(ChannelProfile.id) == profile_id),
    ]
    for stmt in stmts:
        session.exec(stmt)
    session.commit()
    for f in files:
        f.unlink(missing_ok=True)
    for cid in cut_ids:  # b-roll files of the cuts (stage 6)
        shutil.rmtree(get_settings().resolved_data_dir / "broll" / str(cid), ignore_errors=True)
    for vid in vo_ids:  # stage 7: voice-overs and the creator's voice
        shutil.rmtree(get_settings().resolved_data_dir / "voiceovers" / str(vid), ignore_errors=True)
    shutil.rmtree(get_settings().resolved_data_dir / "voice" / str(profile_id), ignore_errors=True)
    if get_value(session, KEY_ACTIVE) == profile_id:
        nxt = session.exec(select(ChannelProfile.id).order_by(col(ChannelProfile.id))).first()
        set_value(session, KEY_ACTIVE, nxt)


def profile_text(p: ChannelProfile) -> str:
    """Text used to embed the profile for relevance matching."""
    parts = [p.niche, ", ".join(p.subtopics), ", ".join(p.keywords)]
    return ". ".join(x for x in parts if x)


def format_weights(p: ChannelProfile) -> dict[str, int]:
    return {f["name"]: int(f.get("weight", 1)) for f in p.formats if f.get("name")}
