"""Optional daily analysis (off by default): every channel with a confirmed profile, one after another."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime, time

from sqlmodel import Session, col, select

from app.core.config import get_settings
from app.core.jobs import jobs
from app.db.models import ChannelProfile
from app.db.session import get_engine
from app.llm.client import OllamaClient, start_ollama_server
from app.services.schedule import LAST_SCHEDULED_KEY, ScheduleSettings, load_schedule
from app.services.settings_store import get_value, set_value

log = logging.getLogger("ytcreator.scheduler")

CHECK_SECONDS = 30.0


def parse_time(value: str) -> time:
    hours, minutes = value.split(":")
    return time(int(hours), int(minutes))


def is_due(cfg: ScheduleSettings, now: datetime, last_date: str | None) -> bool:
    """Due once a day at the set local time — or later the same day if the program was off at that time."""
    if not cfg.enabled:
        return False
    return now.time() >= parse_time(cfg.time) and last_date != now.date().isoformat()


def mark_today_if_past(session: Session, cfg: ScheduleSettings, now: datetime) -> None:
    """Turning the schedule on at 15:00 for 7:00 should not start an analysis right away."""
    if cfg.enabled and now.time() >= parse_time(cfg.time):
        set_value(session, LAST_SCHEDULED_KEY, now.date().isoformat())


class Scheduler:
    def __init__(self) -> None:
        self._task: asyncio.Task[None] | None = None
        self.queue: list[int] = []

    def start(self) -> None:
        self._task = asyncio.get_running_loop().create_task(self._loop())

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def _loop(self) -> None:
        while True:
            try:
                await self.tick(datetime.now())
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001 — the loop must survive anything
                log.exception("Harmonogram: błąd")
            await asyncio.sleep(CHECK_SECONDS)

    async def tick(self, now: datetime) -> None:
        from app.agents.run import submit_run  # late import: agents import core

        if self.queue:
            if jobs.active("run") is None:  # one channel at a time
                pid = self.queue.pop(0)
                if jobs.active("run", pid) is None:
                    log.info("Harmonogram: analiza kanału %s", pid)
                    submit_run(pid, scheduled=True)
            return
        with Session(get_engine()) as s:
            cfg = load_schedule(s)
            if not is_due(cfg, now, get_value(s, LAST_SCHEDULED_KEY)):
                return
            set_value(s, LAST_SCHEDULED_KEY, now.date().isoformat())
            self.queue = [
                p.id
                for p in s.exec(
                    select(ChannelProfile)
                    .where(ChannelProfile.status == "active")
                    .order_by(col(ChannelProfile.id))
                )
                if p.id is not None
            ]
        if self.queue:
            await ensure_ollama()
            await self.tick(now)


async def ensure_ollama() -> bool:
    client = OllamaClient(get_settings().ollama_url)
    if await client.version():
        return True
    if not start_ollama_server():
        log.warning("Harmonogram: Ollama nie jest zainstalowana")
        return False
    for _ in range(30):
        await asyncio.sleep(0.5)
        if await client.version():
            return True
    return False


scheduler = Scheduler()
