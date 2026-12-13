"""Application-level settings (desktop behaviour) and desktop shell control."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.collectors import youtube_api
from app.collectors.youtube import YouTubeError
from app.core.config import get_settings
from app.core.jobs import JobContext, jobs
from app.core.scheduler import is_due, mark_today_if_past, parse_time, scheduler
from app.db.models import Job
from app.db.session import get_session
from app.desktop import state
from app.services.schedule import LAST_SCHEDULED_KEY, ScheduleSettings, load_schedule, save_schedule
from app.services.settings_store import get_value, set_value

router = APIRouter(prefix="/api", tags=["app"])
SessionDep = Annotated[Session, Depends(get_session)]

CloseAction = Literal["ask", "tray", "quit"]


class AppSettings(BaseModel):
    close_action: CloseAction = "ask"


@router.get("/app/settings")
def read_settings(session: SessionDep) -> AppSettings:
    value = get_value(session, state.CLOSE_ACTION_KEY, "ask")
    return AppSettings(close_action=value if value in state.CLOSE_ACTIONS else "ask")


@router.put("/app/settings")
def update_settings(body: AppSettings, session: SessionDep) -> AppSettings:
    set_value(session, state.CLOSE_ACTION_KEY, body.close_action)
    return body


class ScheduleOut(ScheduleSettings):
    next_run: str | None = None  # local ISO time of the next automatic analysis
    queued: int = 0  # channels still waiting in today's automatic analysis


def _schedule_out(session: Session) -> ScheduleOut:
    cfg = load_schedule(session)
    out = ScheduleOut(**cfg.model_dump(), queued=len(scheduler.queue))
    if cfg.enabled:
        now = datetime.now()
        at = datetime.combine(now.date(), parse_time(cfg.time))
        if at <= now and not is_due(cfg, now, get_value(session, LAST_SCHEDULED_KEY)):
            at += timedelta(days=1)  # today's analysis already started
        out.next_run = (max(at, now)).isoformat(timespec="minutes")
    return out


@router.get("/schedule")
def read_schedule(session: SessionDep) -> ScheduleOut:
    return _schedule_out(session)


@router.put("/schedule")
def update_schedule(body: ScheduleSettings, session: SessionDep) -> ScheduleOut:
    before = load_schedule(session)
    save_schedule(session, body)
    if body.enabled and (not before.enabled or before.time != body.time):
        mark_today_if_past(session, body, datetime.now())
    return _schedule_out(session)


class YouTubeApiOut(BaseModel):
    has_key: bool
    key_hint: str | None  # last characters only — the key itself never leaves the backend
    from_env: bool
    daily_limit: int
    used_today: int


class YouTubeApiIn(BaseModel):
    key: str | None = Field(default=None, max_length=200)  # None = keep, "" = remove
    daily_limit: int = Field(default=10_000, ge=100, le=1_000_000)


def _youtube_out(session: Session) -> YouTubeApiOut:
    cfg = youtube_api.load_settings(session)
    stored = youtube_api.ApiSettings.model_validate(get_value(session, youtube_api.SETTINGS_KEY, {}) or {})
    return YouTubeApiOut(
        has_key=bool(cfg.key),
        key_hint=youtube_api.mask(cfg.key) if cfg.key else None,
        from_env=bool(cfg.key) and not stored.key and bool(get_settings().youtube_api_key),
        daily_limit=cfg.daily_limit,
        used_today=youtube_api.usage(session)["used"],
    )


@router.get("/youtube-api")
def read_youtube_api(session: SessionDep) -> YouTubeApiOut:
    return _youtube_out(session)


@router.put("/youtube-api")
def update_youtube_api(body: YouTubeApiIn, session: SessionDep) -> YouTubeApiOut:
    cfg = youtube_api.ApiSettings.model_validate(get_value(session, youtube_api.SETTINGS_KEY, {}) or {})
    cfg.daily_limit = body.daily_limit
    if body.key is not None:
        key = body.key.strip()
        if key:
            try:
                youtube_api.check_key(key)
            except YouTubeError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
        cfg.key = key
    youtube_api.save_settings(session, cfg)
    return _youtube_out(session)


class AsrOut(BaseModel):
    enabled: bool
    model: str
    available: bool  # the speech recognition library loads on this computer
    downloaded: list[str]
    sizes_mb: dict[str, int]
    per_run: int


def _asr_out(session: Session) -> AsrOut:
    from app.services import asr
    from app.services.ai_config import load_ai_config

    cfg = asr.load_settings(session)
    return AsrOut(
        enabled=cfg.enabled,
        model=cfg.model,
        available=asr.package_available(),
        downloaded=[m for m in asr.MODEL_SIZES_MB if asr.downloaded(m)],
        sizes_mb=asr.MODEL_SIZES_MB,
        per_run=asr.per_run(load_ai_config(session).profile.id),
    )


class AsrIn(BaseModel):
    enabled: bool
    model: Literal["tiny", "base", "small", "medium"] = "small"


@router.get("/asr")
def read_asr(session: SessionDep) -> AsrOut:
    return _asr_out(session)


@router.put("/asr")
def update_asr(body: AsrIn, session: SessionDep) -> AsrOut:
    from app.services import asr

    asr.save_settings(session, asr.AsrSettings(enabled=body.enabled, model=body.model))
    return _asr_out(session)


@router.post("/asr/download")
async def download_asr_model(body: AsrIn) -> Job:
    import asyncio

    from app.services import asr

    if not asr.package_available():
        raise HTTPException(
            status_code=422, detail="Biblioteka rozpoznawania mowy nie działa na tym komputerze."
        )
    if jobs.active("asr_model"):
        raise HTTPException(status_code=409, detail="Model już się pobiera.")
    name = body.model
    size = asr.MODEL_SIZES_MB[name]

    async def fn(ctx: JobContext) -> dict[str, Any]:
        ctx.progress(0.05, f"Pobieram model rozpoznawania mowy ({size} MB)…", force=True)
        await asyncio.to_thread(asr.download, name)
        return {"model": name}

    return jobs.submit("asr_model", "Pobieranie modelu mowy", fn)


class YtdlpIn(BaseModel):
    auto: bool


@router.get("/ytdlp")
def read_ytdlp() -> dict[str, Any]:
    from app.services import updater

    return updater.status()


@router.put("/ytdlp")
def update_ytdlp_settings(body: YtdlpIn) -> dict[str, Any]:
    from app.services import updater

    updater.write_state(auto=body.auto)
    return updater.status()


@router.post("/ytdlp/update")
async def update_ytdlp() -> Job:
    import asyncio

    from app.services import updater

    if jobs.active("ytdlp"):
        raise HTTPException(status_code=409, detail="Aktualizacja już trwa.")

    async def fn(ctx: JobContext) -> dict[str, Any]:
        ctx.progress(0.1, "Sprawdzam najnowszą wersję narzędzia YouTube…", force=True)
        return await asyncio.to_thread(updater.check_and_update, True)

    return jobs.submit("ytdlp", "Aktualizacja narzędzia YouTube", fn)


@router.get("/app-update")
def app_update_status() -> dict[str, Any]:
    from app.services import app_update

    return app_update.status()


@router.post("/app-update/check")
async def app_update_check() -> dict[str, Any]:
    import asyncio

    from app.services import app_update

    return await asyncio.to_thread(app_update.check)


@router.post("/app-update/download")
async def app_update_download() -> Job:
    import asyncio

    from app.services import app_update

    if jobs.active("appupdate"):
        raise HTTPException(status_code=409, detail="Pobieranie już trwa.")
    if not app_update.status()["newer"]:
        raise HTTPException(status_code=409, detail="Masz najnowszą wersję.")

    async def fn(ctx: JobContext) -> dict[str, Any]:
        done = {"frac": 0.0}
        task = asyncio.ensure_future(asyncio.to_thread(app_update.download, lambda f: done.update(frac=f)))
        while not task.done():
            await asyncio.sleep(0.5)
            ctx.progress(done["frac"], f"Pobieram nową wersję… {round(done['frac'] * 100)}%")
        path = await task
        return {"path": str(path)}

    return jobs.submit("appupdate", "Pobieranie nowej wersji programu", fn)


@router.post("/app-update/install")
async def app_update_install() -> dict[str, bool]:
    import asyncio

    from app.services import app_update

    if not app_update.status()["can_install"]:
        raise HTTPException(
            status_code=409, detail="Aktualizacja instalatorem działa tylko w zainstalowanym programie."
        )
    try:
        await asyncio.to_thread(app_update.start_installer)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    shell = state.shell
    if shell is not None:  # let the response reach the page, then close so the installer can replace files
        asyncio.get_running_loop().call_later(1.5, shell.quit)
    return {"ok": True}


@router.post("/desktop/show")
def show_window() -> dict[str, bool]:
    """Used by a second launch of the app to bring the running window to front."""
    if state.shell is None:
        return {"shown": False}
    state.shell.show_window()
    return {"shown": True}
