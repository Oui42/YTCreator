"""Cached embeddings stored in SQLite (float32 blobs); similarity computed with numpy."""

from __future__ import annotations

import numpy as np
from sqlmodel import Session, col, select

from app.db.models import Embedding, OwnVideo
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import embed_texts, from_blob, role_model, to_blob


async def ensure(kind: str, refs: list[tuple[int, str]], refresh: bool = False) -> dict[int, np.ndarray]:
    """Return {ref_id: unit vector}, computing and storing the missing ones."""
    if not refs:
        return {}
    model = role_model(Role.EMBED).model
    ids = [r for r, _ in refs]
    out: dict[int, np.ndarray] = {}
    with Session(get_engine()) as s:
        if not refresh:
            rows = s.exec(
                select(Embedding).where(
                    Embedding.kind == kind, Embedding.model == model, col(Embedding.ref_id).in_(ids)
                )
            ).all()
            out = {row.ref_id: from_blob(row.vector) for row in rows}
    missing = [(r, t) for r, t in refs if r not in out]
    if missing:
        matrix, model = await embed_texts([t for _, t in missing])
        with Session(get_engine()) as s:
            for (ref_id, _), vec in zip(missing, matrix, strict=True):
                existing = s.exec(
                    select(Embedding).where(
                        Embedding.kind == kind, Embedding.ref_id == ref_id, Embedding.model == model
                    )
                ).first()
                row = existing or Embedding(kind=kind, ref_id=ref_id, model=model, dim=len(vec), vector=b"")
                row.vector = to_blob(vec)
                row.dim = len(vec)
                s.add(row)
                out[ref_id] = vec
            s.commit()
    return out


def own_video_text(v: OwnVideo) -> str:
    """Text embedded for the creator's own video: title plus the ChannelAnalyst summary when known."""
    return f"{v.title}. {v.summary}" if v.summary else v.title


def forget(kind: str, ref_id: int) -> None:
    """Drop cached vectors whose source text changed."""
    with Session(get_engine()) as s:
        for row in s.exec(select(Embedding).where(Embedding.kind == kind, Embedding.ref_id == ref_id)):
            s.delete(row)
        s.commit()


async def embed_one(text: str) -> np.ndarray:
    matrix, _ = await embed_texts([text])
    return np.asarray(matrix[0], dtype=np.float32)


def cosine_many(query: np.ndarray, vectors: list[np.ndarray]) -> np.ndarray:
    if not vectors:
        return np.zeros(0, dtype=np.float32)
    return np.asarray(np.stack(vectors) @ query, dtype=np.float32)
