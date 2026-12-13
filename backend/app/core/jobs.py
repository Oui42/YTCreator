"""Background jobs with persisted state, progress events, cancellation and an LLM priority gate."""

from __future__ import annotations

import asyncio
import heapq
import itertools
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any

from sqlmodel import Session, col, select

from app.core.events import bus
from app.db.models import Job, utcnow
from app.db.session import get_engine

log = logging.getLogger("ytcreator.jobs")

PRIORITY_INTERACTIVE = 0  # user is waiting (script generation)
PRIORITY_BACKGROUND = 10  # analysis runs


class JobCancelled(Exception):
    pass


class PriorityGate:
    """Limits concurrent LLM calls; waiting interactive work is served before background work."""

    def __init__(self, slots: int = 1) -> None:
        self._slots = slots
        self._busy = 0
        self._waiters: list[tuple[int, int, asyncio.Future[None]]] = []
        self._counter = itertools.count()

    def set_slots(self, slots: int) -> None:
        self._slots = max(1, slots)
        self._wake()

    @asynccontextmanager
    async def slot(self, priority: int) -> AsyncIterator[None]:
        if self._busy < self._slots and not self._waiters:
            self._busy += 1
        else:
            fut: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            heapq.heappush(self._waiters, (priority, next(self._counter), fut))
            try:
                await fut
            except asyncio.CancelledError:
                if fut.done() and not fut.cancelled():
                    self._release()
                raise
        try:
            yield
        finally:
            self._release()

    def _release(self) -> None:
        self._busy -= 1
        self._wake()

    def _wake(self) -> None:
        while self._waiters and self._busy < self._slots:
            _, _, fut = heapq.heappop(self._waiters)
            if not fut.done():
                self._busy += 1
                fut.set_result(None)


llm_gate = PriorityGate(1)


def job_dict(job: Job) -> dict[str, Any]:
    return job.model_dump(mode="json")


class JobContext:
    def __init__(self, manager: JobManager, job_id: int, priority: int) -> None:
        self._manager = manager
        self.job_id = job_id
        self.priority = priority
        self._last_emit = 0.0
        self.deadline: float | None = None  # loop time after which optional work is skipped

    def out_of_time(self) -> bool:
        return self.deadline is not None and asyncio.get_running_loop().time() >= self.deadline

    @property
    def cancelled(self) -> bool:
        return self.job_id in self._manager.cancel_requested

    def check(self) -> None:
        if self.cancelled:
            raise JobCancelled()

    def progress(self, fraction: float, message: str | None = None, force: bool = False) -> None:
        self.check()
        loop = asyncio.get_running_loop()
        now = loop.time()
        if not force and now - self._last_emit < 0.3 and fraction < 1:
            return
        self._last_emit = now
        with Session(get_engine()) as s:
            job = s.get(Job, self.job_id)
            if job is None:
                return
            job.progress = max(0.0, min(1.0, fraction))
            if message is not None:
                job.message = message
            s.add(job)
            s.commit()
            s.refresh(job)
            bus.publish({"type": "job", "job": job_dict(job)})

    def llm(self) -> Any:
        """Context manager: hold an LLM slot at this job's priority."""
        return llm_gate.slot(self.priority)


JobFn = Callable[[JobContext], Awaitable[dict[str, Any] | None]]


class JobManager:
    def __init__(self) -> None:
        self.cancel_requested: set[int] = set()
        self._tasks: dict[int, asyncio.Task[None]] = {}

    def recover(self) -> None:
        """Jobs left running by a previous session are marked as interrupted."""
        with Session(get_engine()) as s:
            for job in s.exec(select(Job).where(col(Job.status).in_(["queued", "running"]))):
                job.status = "failed"
                job.error = "Przerwane — program został zamknięty w trakcie."
                job.finished_at = utcnow()
                s.add(job)
            s.commit()

    def submit(
        self,
        type_: str,
        title: str,
        fn: JobFn,
        profile_id: int | None = None,
        priority: int = PRIORITY_BACKGROUND,
        ref_id: int | None = None,
    ) -> Job:
        with Session(get_engine()) as s:
            job = Job(type=type_, title=title, profile_id=profile_id, ref_id=ref_id)
            s.add(job)
            s.commit()
            s.refresh(job)
        assert job.id is not None
        bus.publish({"type": "job", "job": job_dict(job)})
        task = asyncio.get_running_loop().create_task(self._run(job.id, fn, priority))
        self._tasks[job.id] = task
        return job

    def active(self, type_: str, profile_id: int | None = None) -> Job | None:
        with Session(get_engine()) as s:
            q = select(Job).where(Job.type == type_, col(Job.status).in_(["queued", "running"]))
            if profile_id is not None:
                q = q.where(Job.profile_id == profile_id)
            return s.exec(q).first()

    def cancel(self, job_id: int) -> bool:
        if job_id not in self._tasks:
            return False
        self.cancel_requested.add(job_id)
        return True

    async def _run(self, job_id: int, fn: JobFn, priority: int) -> None:
        ctx = JobContext(self, job_id, priority)
        self._update(job_id, status="running", started_at=utcnow())
        try:
            result = await fn(ctx)
            self._update(job_id, status="done", progress=1.0, result=result or {}, finished_at=utcnow())
        except JobCancelled:
            self._update(job_id, status="cancelled", message="Anulowano", finished_at=utcnow())
        except Exception as exc:
            log.exception("Zadanie %s nie powiodło się", job_id)
            self._update(
                job_id, status="failed", error=str(exc) or exc.__class__.__name__, finished_at=utcnow()
            )
        finally:
            self.cancel_requested.discard(job_id)
            self._tasks.pop(job_id, None)

    def _update(self, job_id: int, **fields: Any) -> None:
        with Session(get_engine()) as s:
            job = s.get(Job, job_id)
            if job is None:
                return
            for k, v in fields.items():
                setattr(job, k, v)
            s.add(job)
            s.commit()
            s.refresh(job)
            bus.publish({"type": "job", "job": job_dict(job)})


jobs = JobManager()
