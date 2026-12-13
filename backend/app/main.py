"""FastAPI application entry point."""

from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.services import updater

if not os.environ.get("YTC_BUILTIN_YTDLP"):  # tests use the installed yt-dlp
    updater.activate()  # a newer downloaded yt-dlp must be first on sys.path before anything imports it

from app import __version__  # noqa: E402
from app.api import app_settings, content, media, system, voice  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.hardware import detect_hardware  # noqa: E402
from app.core.jobs import jobs  # noqa: E402
from app.core.scheduler import scheduler  # noqa: E402
from app.db.session import run_migrations  # noqa: E402

log = logging.getLogger("ytcreator")

try:  # use the Windows certificate store (TLS-inspecting antivirus, corporate proxies)
    import truststore

    truststore.inject_into_ssl()
except Exception:  # noqa: BLE001
    log.warning("truststore niedostępny — używam certyfikatów certifi")


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    run_migrations()
    jobs.recover()
    # Hardware detection takes a few seconds on Windows — warm the cache in the background.
    threading.Thread(target=detect_hardware, name="detect-hardware", daemon=True).start()
    log.info("YTCreator %s — dane w %s", __version__, get_settings().resolved_data_dir)
    scheduler.start()
    update_task = asyncio.get_running_loop().create_task(_update_ytdlp_later())
    yield
    update_task.cancel()
    await scheduler.stop()


async def _update_ytdlp_later() -> None:
    """Once a day, a minute after start: fetch a newer yt-dlp if automatic updates are on."""
    await asyncio.sleep(60)
    if os.environ.get("YTC_BUILTIN_YTDLP") or not updater.read_state().get("auto", True):
        return
    try:
        await asyncio.to_thread(updater.check_and_update)
    except Exception as exc:  # noqa: BLE001 — no network etc.: try again next start
        log.info("Sprawdzanie aktualizacji yt-dlp: %s", exc)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="YTCreator", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.frontend_origins,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(system.router)
    app.include_router(app_settings.router)
    app.include_router(content.router)
    app.include_router(media.router)
    app.include_router(voice.router)
    _mount_frontend(app, settings.frontend_dist)
    return app


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    """Serve the built frontend (if present) with SPA fallback to index.html."""
    dist = dist.resolve()
    index = dist / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:  # sync: runs in threadpool, file checks are blocking
        if path.startswith("api/"):
            raise HTTPException(status_code=404)
        if not index.exists():
            raise HTTPException(status_code=404, detail="Frontend nie jest zbudowany (npm run build).")
        candidate = (dist / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(dist):
            return FileResponse(candidate)
        return FileResponse(index)


app = create_app()
