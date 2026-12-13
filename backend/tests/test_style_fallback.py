"""ChannelAnalyst without YouTube captions: speech recognition steps in; nothing read → a visible error."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.agents import style
from app.collectors import youtube
from app.db.models import ChannelProfile, OwnVideo
from app.db.session import get_engine
from tests.test_pipeline import wait_job


def _profile() -> int:
    with Session(get_engine()) as s:
        p = ChannelProfile(name="Grafikomaniak", status="active", niche="grafika", language="pl")
        s.add(p)
        s.commit()
        assert p.id is not None
        for n in range(2):
            s.add(OwnVideo(profile_id=p.id, youtube_id=f"VIDEO{n:06d}", title=f"Film {n}", views=100 - n))
        s.commit()
        return p.id


async def fake_chat(role: Any, prompt: str, schema: Any, **kw: Any) -> tuple[Any, None]:
    if schema is style.OwnVideoNotes:
        return style.OwnVideoNotes(summary="O kolorach", topics=["kolor"], opening="Pytanie"), None
    return (
        style.StyleGuide(
            tone="rzeczowy",
            address="ty",
            opening="pytanie",
            closing="zaproszenie",
            phrases=["Cześć"],
            pacing="szybkie",
            explaining="na przykładach",
        ),
        None,
    )


@pytest.fixture
def no_captions(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    heard: list[str] = []
    monkeypatch.setattr(youtube, "transcript", lambda *a, **k: None)
    monkeypatch.setattr(style, "chat_json", fake_chat)

    def listen(video_id: str, lang: str) -> str | None:
        heard.append(video_id)
        return "Cześć, dzisiaj o kolorach." if video_id == "VIDEO000000" else None

    monkeypatch.setattr(style, "_listen", listen)
    return heard


def test_style_listens_when_captions_are_missing(client: TestClient, no_captions: list[str]) -> None:
    pid = _profile()
    job = wait_job(client, client.post("/api/profile/style").json()["id"])
    assert job["status"] == "done", job["error"]
    assert sorted(no_captions) == ["VIDEO000000", "VIDEO000001"]
    with Session(get_engine()) as s:
        p = s.get(ChannelProfile, pid)
        assert p is not None and p.style_guide["tone"] == "rzeczowy" and p.style_analyzed_at


def test_style_fails_visibly_when_nothing_was_read(
    client: TestClient, no_captions: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    _profile()
    monkeypatch.setattr(style, "_listen", lambda *a: None)
    monkeypatch.setattr(youtube, "captions_blocked", lambda: True)
    job = wait_job(client, client.post("/api/profile/style").json()["id"])
    assert job["status"] == "failed" and "blokuje" in job["error"]


def test_caption_block_is_remembered(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class Blocked(Exception):
        pass

    Blocked.__name__ = "IpBlocked"

    class FakeApi:
        def list(self, video_id: str) -> Any:
            calls.append(video_id)
            raise Blocked("blocked")

    monkeypatch.setattr(youtube, "YouTubeTranscriptApi", FakeApi)
    monkeypatch.setattr(youtube, "_blocked_until", 0.0)
    assert youtube.transcript("AAAAAAAAAAA") is None and youtube.captions_blocked()
    assert youtube.transcript("BBBBBBBBBBB") is None
    assert calls == ["AAAAAAAAAAA"]  # no more requests while blocked
