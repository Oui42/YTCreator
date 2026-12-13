"""Optional YouTube Data API: key handling, quota counter, response mapping (fake HTTP, no network)."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.collectors import youtube_api
from app.collectors.youtube import YouTubeError

GOOD = "AIza-test-key-0000-good"


class FakeGoogle:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def __call__(
        self, url: str, params: dict[str, Any], headers: dict[str, str], timeout: float
    ) -> httpx.Response:
        self.calls.append((url, params, headers))
        req = httpx.Request("GET", url)
        if headers.get("X-Goog-Api-Key") != GOOD:
            body = {"error": {"message": "API key not valid.", "errors": [{"reason": "badRequest"}]}}
            return httpx.Response(400, json=body, request=req)
        if url.endswith("/search"):
            items = [
                {
                    "id": {"videoId": "abc"},
                    "snippet": {
                        "channelId": "UC" + "x" * 22,
                        "channelTitle": "Foreign",
                        "title": "Blender news",
                        "publishedAt": "2026-12-10T08:00:00Z",
                        "thumbnails": {"high": {"url": "https://i.ytimg.com/abc.jpg"}},
                    },
                }
            ]
            return httpx.Response(200, json={"items": items}, request=req)
        ids = params["id"].split(",")
        items = [
            {
                "id": vid,
                "snippet": {"description": "Opis", "tags": ["a"], "defaultAudioLanguage": "en"},
                "contentDetails": {"duration": "PT1H2M3S"},
                "statistics": {"viewCount": "1200", "likeCount": "30", "commentCount": "4"},
            }
            for vid in ids
        ]
        return httpx.Response(200, json={"items": items}, request=req)


@pytest.fixture
def google(monkeypatch: pytest.MonkeyPatch) -> FakeGoogle:
    fake = FakeGoogle()
    monkeypatch.setattr(youtube_api.httpx, "get", fake)
    return fake


def test_parse_duration() -> None:
    assert youtube_api.parse_duration("PT1H2M3S") == 3723
    assert youtube_api.parse_duration("PT45S") == 45
    assert youtube_api.parse_duration("P1DT1M") == 86460
    assert youtube_api.parse_duration("") is None


def test_key_settings_and_quota(client: TestClient, google: FakeGoogle) -> None:
    out = client.get("/api/youtube-api").json()
    assert out["has_key"] is False and out["used_today"] == 0
    assert youtube_api.available() is False

    r = client.put("/api/youtube-api", json={"key": "wrong-key-123456"})
    assert r.status_code == 422 and "nie działa" in r.json()["detail"]
    assert client.get("/api/youtube-api").json()["has_key"] is False

    out = client.put("/api/youtube-api", json={"key": GOOD, "daily_limit": 250}).json()
    assert out["has_key"] and out["key_hint"] == "…good" and GOOD not in str(out)
    assert out["daily_limit"] == 250 and out["used_today"] == 2  # two checks, 1 unit each
    # the key travels in a header, never in the URL
    assert all("key" not in params for _, params, _ in google.calls)

    details = youtube_api.video_details(["v1", "v2"])
    assert details["v1"]["duration_s"] == 3723 and details["v2"]["views"] == 1200
    found = youtube_api.search("blender", 10, "en")
    assert found[0].published_at is not None and found[0].channel_id
    assert client.get("/api/youtube-api").json()["used_today"] == 2 + 1 + 100

    youtube_api.search("x")  # 203 of 250
    with pytest.raises(youtube_api.QuotaExceeded):  # another 100 would go over the limit
        youtube_api.search("y")
    assert client.get("/api/youtube-api").json()["used_today"] == 203

    # keeping the key while changing the limit; then removing it
    assert client.put("/api/youtube-api", json={"daily_limit": 5000}).json()["has_key"] is True
    assert client.put("/api/youtube-api", json={"key": ""}).json()["has_key"] is False
    with pytest.raises(YouTubeError):
        youtube_api.search("z")
