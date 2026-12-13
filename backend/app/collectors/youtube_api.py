"""Optional YouTube Data API v3 (the creator's own key) with a daily quota counter.

Without a key everything works through RSS and yt-dlp. With a key: search gives publication dates and
video details come in batches of 50 for 1 unit. The key is sent in a header (never in the URL), so it
does not end up in HTTP logs.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from typing import Any

import httpx
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.collectors.youtube import USER_AGENT, VideoEntry, YouTubeError
from app.core.config import get_settings
from app.db.session import get_engine
from app.services.settings_store import get_value, set_value

log = logging.getLogger("ytcreator.youtube_api")

API = "https://www.googleapis.com/youtube/v3"
SETTINGS_KEY = "youtube_api"
QUOTA_KEY = "youtube_api_quota"
COST_LIST = 1  # videos.list, channels.list …
COST_SEARCH = 100  # search.list
SEARCHES_PER_DISCOVERY = 10  # 1000 units; the rest of the searches go through yt-dlp
TEST_VIDEO = "jNQXAC9IVRw"  # first YouTube video, used to check a key (1 unit)
_DURATION = re.compile(r"^P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


class QuotaExceeded(YouTubeError):
    pass


class ApiSettings(BaseModel):
    key: str = ""
    daily_limit: int = Field(default=10_000, ge=100, le=1_000_000)


def _pacific() -> tzinfo:
    """Google resets the quota at midnight Pacific time."""
    try:
        from zoneinfo import ZoneInfo

        return ZoneInfo("America/Los_Angeles")
    except Exception:  # noqa: BLE001 — no tz database: standard time is close enough
        return timezone(timedelta(hours=-8))


def quota_day(now: datetime | None = None) -> str:
    return (now or datetime.now(UTC)).astimezone(_pacific()).date().isoformat()


def load_settings(session: Session) -> ApiSettings:
    try:
        cfg = ApiSettings.model_validate(get_value(session, SETTINGS_KEY, {}) or {})
    except ValueError:
        cfg = ApiSettings()
    if not cfg.key and get_settings().youtube_api_key:
        cfg.key = get_settings().youtube_api_key or ""
    return cfg


def save_settings(session: Session, cfg: ApiSettings) -> None:
    set_value(session, SETTINGS_KEY, cfg.model_dump())


def usage(session: Session) -> dict[str, Any]:
    raw = get_value(session, QUOTA_KEY, {}) or {}
    today = quota_day()
    used = int(raw.get("used", 0)) if raw.get("day") == today else 0
    return {"day": today, "used": used, "limit": load_settings(session).daily_limit}


def available() -> bool:
    with Session(get_engine()) as s:
        return bool(load_settings(s).key)


def _reserve(cost: int) -> str:
    """Count the units before the call (Google counts failed calls too); returns the key."""
    with Session(get_engine()) as s:
        cfg = load_settings(s)
        if not cfg.key:
            raise YouTubeError("Brak klucza YouTube API.")
        u = usage(s)
        if u["used"] + cost > cfg.daily_limit:
            raise QuotaExceeded("Dzienny limit YouTube API wyczerpany — dalej bez klucza.")
        set_value(s, QUOTA_KEY, {"day": u["day"], "used": u["used"] + cost})
        return cfg.key


def _get(path: str, params: dict[str, Any], key: str) -> dict[str, Any]:
    try:
        r = httpx.get(
            f"{API}/{path}",
            params=params,
            headers={"X-Goog-Api-Key": key, "User-Agent": USER_AGENT},
            timeout=15.0,
        )
    except httpx.HTTPError as exc:
        raise YouTubeError(f"YouTube API: {exc.__class__.__name__}") from exc
    if r.status_code != 200:
        try:
            err = r.json().get("error", {})
            reason = (err.get("errors") or [{}])[0].get("reason") or err.get("status") or ""
            message = err.get("message") or ""
        except ValueError:
            reason, message = "", r.text[:200]
        if reason in ("quotaExceeded", "dailyLimitExceeded"):
            raise QuotaExceeded("Dzienny limit YouTube API wyczerpany — dalej bez klucza.")
        if r.status_code in (400, 403) and reason in ("keyInvalid", "badRequest", "forbidden", ""):
            raise YouTubeError(f"Klucz YouTube API nie działa ({message or r.status_code}).")
        raise YouTubeError(f"YouTube API: {r.status_code} {reason}")
    data: dict[str, Any] = r.json()
    return data


def parse_duration(value: str | None) -> int | None:
    m = _DURATION.match(value or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _thumb(snippet: dict[str, Any]) -> str | None:
    thumbs = snippet.get("thumbnails") or {}
    for size in ("high", "medium", "default"):
        if size in thumbs:
            url: str | None = thumbs[size].get("url")
            return url
    return None


def video_details(ids: list[str]) -> dict[str, dict[str, Any]]:
    """Same fields as youtube.video_details, 50 videos per unit."""
    out: dict[str, dict[str, Any]] = {}
    for i in range(0, len(ids), 50):
        batch = ids[i : i + 50]
        key = _reserve(COST_LIST)
        data = _get(
            "videos",
            {"part": "snippet,contentDetails,statistics", "id": ",".join(batch), "maxResults": 50},
            key,
        )
        for v in data.get("items") or []:
            sn, st, cd = v.get("snippet") or {}, v.get("statistics") or {}, v.get("contentDetails") or {}
            out[v["id"]] = {
                "duration_s": parse_duration(cd.get("duration")),
                "views": _int(st.get("viewCount")),
                "likes": _int(st.get("likeCount")),
                "comments": _int(st.get("commentCount")),
                "description": (sn.get("description") or "")[:5000],
                "tags": (sn.get("tags") or [])[:20],
                "language": sn.get("defaultAudioLanguage") or sn.get("defaultLanguage"),
                "thumbnail_url": _thumb(sn),
            }
    return out


def search(
    query: str, limit: int = 20, language: str | None = None, published_after: datetime | None = None
) -> list[VideoEntry]:
    key = _reserve(COST_SEARCH)
    params: dict[str, Any] = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "order": "relevance",
        "maxResults": min(limit, 50),
    }
    if language:
        params["relevanceLanguage"] = language
    if published_after:
        params["publishedAfter"] = published_after.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = _get("search", params, key)
    out = []
    for e in data.get("items") or []:
        vid = (e.get("id") or {}).get("videoId")
        sn = e.get("snippet") or {}
        if not vid or not sn.get("channelId"):
            continue
        published = None
        if sn.get("publishedAt"):
            try:
                published = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
            except ValueError:
                published = None
        out.append(
            VideoEntry(
                video_id=vid,
                title=sn.get("title") or "",
                channel_id=sn["channelId"],
                channel_name=sn.get("channelTitle"),
                published_at=published,
                description=sn.get("description") or "",
                thumbnail_url=_thumb(sn),
            )
        )
    return out


def check_key(key: str) -> None:
    """Raises YouTubeError when the key does not work (costs 1 unit, counted)."""
    with Session(get_engine()) as s:
        u = usage(s)
        set_value(s, QUOTA_KEY, {"day": u["day"], "used": u["used"] + COST_LIST})
    data = _get("videos", {"part": "id", "id": TEST_VIDEO}, key)
    if not data.get("items"):
        raise YouTubeError("Klucz YouTube API nie zwrócił danych.")


def mask(key: str) -> str:
    return f"…{key[-4:]}" if len(key) > 8 else "…"
