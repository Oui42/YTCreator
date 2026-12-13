"""System endpoints: health, hardware, AI configuration, Ollama models."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session

from app import __version__
from app.core.config import get_settings
from app.core.hardware import detect_hardware
from app.db.session import get_session
from app.llm.client import OllamaClient, OllamaError, start_ollama_server
from app.llm.profiles import MODEL_CATALOG, OPTIONAL_ROLES, PROFILES, ROLE_LABELS_PL, Role, normalize_tag
from app.services.ai_config import KEY_BENCHMARKS, load_ai_config, save_ai_config
from app.services.settings_store import get_value, set_value

router = APIRouter(prefix="/api/system", tags=["system"])
SessionDep = Annotated[Session, Depends(get_session)]


def get_ollama() -> OllamaClient:
    return OllamaClient(get_settings().ollama_url)


OllamaDep = Annotated[OllamaClient, Depends(get_ollama)]


@router.get("/health")
async def health() -> dict[str, Any]:
    return {"status": "ok", "version": __version__, "desktop": get_settings().desktop_mode}


@router.get("/hardware")
async def hardware() -> dict[str, Any]:
    hw = await asyncio.to_thread(detect_hardware)
    return hw.to_dict()


@router.get("/ai")
async def ai_status(session: SessionDep, ollama: OllamaDep) -> dict[str, Any]:
    await asyncio.to_thread(detect_hardware)  # warm cache off the event loop
    cfg = load_ai_config(session)
    version = await ollama.version()
    installed: dict[str, dict[str, Any]] = {}
    if version:
        try:
            installed = {m["name"]: m for m in await ollama.list_models()}
        except httpx.HTTPError:
            installed = {}
    benchmarks: dict[str, Any] = get_value(session, KEY_BENCHMARKS, {}) or {}

    roles = []
    for role in Role:
        tag = cfg.role_models[role]
        info = MODEL_CATALOG.get(tag)
        local = installed.get(normalize_tag(tag)) or installed.get(tag)
        roles.append(
            {
                "role": role.value,
                "label": ROLE_LABELS_PL[role],
                "model": tag,
                "custom": role in cfg.overridden,
                "optional": role in OPTIONAL_ROLES,
                "installed": local is not None,
                "size_gb": round(local["size"] / 1024**3, 1) if local else (info.size_gb if info else None),
                "note": info.note_pl if info else None,
                "benchmark": benchmarks.get(tag),
            }
        )
    return {
        "ollama": {"running": version is not None, "version": version},
        "profile_id": cfg.profile.id,
        "profile_is_auto": cfg.profile_is_auto,
        "recommended_id": cfg.recommended_id,
        "recommended_reason": cfg.recommended_reason,
        "profiles": [p.to_dict() for p in PROFILES],
        "roles": roles,
        "installed_models": sorted(installed),
    }


class AiConfigIn(BaseModel):
    profile_id: str | None = None  # None = automatic
    role_models: dict[str, str | None] = {}


@router.put("/ai")
async def update_ai(body: AiConfigIn, session: SessionDep) -> dict[str, str]:
    try:
        save_ai_config(session, body.profile_id, body.role_models)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"status": "ok"}


@router.post("/ollama/start")
async def ollama_start(ollama: OllamaDep) -> dict[str, Any]:
    if await ollama.version():
        return {"running": True}
    if not start_ollama_server():
        raise HTTPException(
            status_code=404, detail="Nie znaleziono Ollamy. Zainstaluj ją ze strony ollama.com."
        )
    for _ in range(20):
        await asyncio.sleep(0.5)
        if await ollama.version():
            return {"running": True}
    return {"running": False}


class PullIn(BaseModel):
    model: str


@router.post("/models/pull")
async def pull_model(body: PullIn, ollama: OllamaDep) -> StreamingResponse:
    """Server-Sent Events with pull progress. Last event: {"done": true} or {"error": "..."}."""

    async def events() -> AsyncIterator[str]:
        try:
            async for ev in ollama.pull(body.model):
                if "error" in ev:
                    yield _sse({"error": ev["error"]})
                    return
                yield _sse(
                    {"status": ev.get("status"), "completed": ev.get("completed"), "total": ev.get("total")}
                )
            yield _sse({"done": True})
        except (OllamaError, httpx.HTTPError) as exc:
            yield _sse({"error": str(exc) or "Błąd połączenia z Ollamą"})

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


class BenchmarkIn(BaseModel):
    role: Role


@router.post("/benchmark")
async def benchmark(body: BenchmarkIn, session: SessionDep, ollama: OllamaDep) -> dict[str, Any]:
    cfg = load_ai_config(session)
    tag = cfg.role_models[body.role]
    try:
        result = await ollama.benchmark(
            tag, num_ctx=min(cfg.profile.num_ctx, 4096), embedding=body.role == Role.EMBED
        )
    except (OllamaError, httpx.HTTPError) as exc:
        raise HTTPException(status_code=502, detail=f"Test nieudany: {exc}") from exc
    stored: dict[str, Any] = get_value(session, KEY_BENCHMARKS, {}) or {}
    stored[tag] = result.to_dict()
    set_value(session, KEY_BENCHMARKS, stored)
    return result.to_dict()


def _sse(data: dict[str, Any]) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
