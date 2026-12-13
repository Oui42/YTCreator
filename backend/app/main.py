"""FastAPI application entry point."""

from __future__ import annotations

import logging
import threading
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app import __version__
from app.api import app_settings, content, system
from app.core.config import get_settings
from app.core.hardware import detect_hardware
from app.core.jobs import jobs
from app.core.scheduler import scheduler
from app.db.session import run_migrations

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
    yield
    await scheduler.stop()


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
