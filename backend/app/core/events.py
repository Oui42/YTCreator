"""In-process event bus for Server-Sent Events (job progress, streamed script text)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue[str]] = set()

    def publish(self, event: dict[str, Any]) -> None:
        payload = json.dumps(event, ensure_ascii=False, default=str)
        for q in list(self._subscribers):
            if q.qsize() < 1000:  # drop for very slow consumers instead of growing forever
                q.put_nowait(payload)

    async def subscribe(self) -> AsyncIterator[str]:
        q: asyncio.Queue[str] = asyncio.Queue()
        self._subscribers.add(q)
        try:
            while True:
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {payload}\n\n"
                except TimeoutError:
                    yield ": ping\n\n"  # keep the connection alive
        finally:
            self._subscribers.discard(q)


bus = EventBus()
