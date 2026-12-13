"""YouTube access without an API key: yt-dlp (metadata, search), public RSS feeds, transcripts.

All functions are blocking — call them through asyncio.to_thread.
"""

from __future__ import annotations

import calendar
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import feedparser
import httpx
import yt_dlp
from youtube_transcript_api import YouTubeTranscriptApi

log = logging.getLogger("ytcreator.youtube")

BLOCK_PAUSE_S = 30 * 60  # YouTube refused captions (too many requests): do not ask again for a while
_blocked_until = 0.0


def captions_blocked() -> bool:
    """True while YouTube refuses captions to this computer (more requests would lengthen the block)."""
    return time.monotonic() < _blocked_until


USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) YTCreator/0.1"
_CHANNEL_ID = re.compile(r"^UC[\w-]{22}$")


class YouTubeError(RuntimeError):
    pass


@dataclass
class ChannelInfo:
    channel_id: str
    name: str
    url: str
    thumbnail_url: str | None = None
    subscribers: int | None = None


@dataclass
class VideoEntry:
    video_id: str
    title: str
    channel_id: str | None = None
    channel_name: str | None = None
    views: int | None = None
    duration_s: int | None = None
    published_at: datetime | None = None
    description: str = ""
    thumbnail_url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"


def _ydl(**opts: Any) -> yt_dlp.YoutubeDL:
    base = {"quiet": True, "no_warnings": True, "skip_download": True, "noprogress": True}
    base.update(opts)
    return yt_dlp.YoutubeDL(base)


def normalize_channel_url(text: str) -> str:
    t = text.strip()
    if _CHANNEL_ID.match(t):
        return f"https://www.youtube.com/channel/{t}"
    if t.startswith("@"):
        return f"https://www.youtube.com/{t}"
    if not t.startswith("http"):
        t = "https://" + t
    return t


def _best_thumb(thumbs: list[dict[str, Any]] | None) -> str | None:
    if not thumbs:
        return None
    square = [t for t in thumbs if t.get("width") and t.get("width") == t.get("height")]
    pool = square or thumbs
    return str(max(pool, key=lambda t: t.get("width") or 0).get("url") or "") or None


def resolve_channel(text: str) -> ChannelInfo:
    """Accept a channel link (/channel/UC…, /@handle, /c/…), a video link or a bare channel id."""
    url = normalize_channel_url(text)
    try:
        with _ydl(extract_flat=True, playlistend=1) as y:
            info = y.extract_info(url, download=False)
    except yt_dlp.utils.DownloadError as exc:
        raise YouTubeError("Nie udało się odczytać kanału z tego linku.") from exc
    if not info:
        raise YouTubeError("Nie udało się odczytać kanału z tego linku.")
    channel_id = info.get("channel_id") or (
        info.get("id") if _CHANNEL_ID.match(str(info.get("id"))) else None
    )
    if not channel_id:
        raise YouTubeError("To nie wygląda na link do kanału ani filmu YouTube.")
    if info.get("_type") != "playlist":  # a video link — load the channel itself
        return resolve_channel(channel_id)
    return ChannelInfo(
        channel_id=channel_id,
        name=info.get("channel") or info.get("uploader") or info.get("title") or channel_id,
        url=f"https://www.youtube.com/channel/{channel_id}",
        thumbnail_url=_best_thumb(info.get("thumbnails")),
        subscribers=info.get("channel_follower_count"),
    )


def list_channel_videos(channel_id: str, limit: int = 50) -> list[VideoEntry]:
    with _ydl(extract_flat="in_playlist", playlistend=limit) as y:
        info = y.extract_info(f"https://www.youtube.com/channel/{channel_id}/videos", download=False)
    out = []
    for e in (info or {}).get("entries") or []:
        if not e or not e.get("id"):
            continue
        ts = e.get("timestamp")
        out.append(
            VideoEntry(
                video_id=e["id"],
                title=e.get("title") or "",
                channel_id=channel_id,
                channel_name=(info or {}).get("channel"),
                views=e.get("view_count"),
                duration_s=int(e["duration"]) if e.get("duration") else None,
                published_at=datetime.fromtimestamp(ts, UTC) if ts else None,
            )
        )
    return out


def channel_rss(channel_id: str, timeout: float = 15.0) -> list[VideoEntry]:
    """Last ~15 uploads with publish date, views and description (free, no quota)."""
    r = httpx.get(
        "https://www.youtube.com/feeds/videos.xml",
        params={"channel_id": channel_id},
        headers={"User-Agent": USER_AGENT},
        timeout=timeout,
    )
    if r.status_code == 404:
        raise YouTubeError("Kanał nie istnieje albo nie ma publicznych filmów.")
    r.raise_for_status()
    feed = feedparser.parse(r.text)
    out = []
    for e in feed.entries:
        vid = e.get("yt_videoid")
        if not vid:
            continue
        stats = e.get("media_statistics") or {}
        thumbs = e.get("media_thumbnail") or []
        published = e.get("published_parsed")
        out.append(
            VideoEntry(
                video_id=vid,
                title=e.get("title") or "",
                channel_id=e.get("yt_channelid") or channel_id,
                channel_name=e.get("author"),
                views=int(stats["views"]) if str(stats.get("views", "")).isdigit() else None,
                published_at=datetime.fromtimestamp(calendar.timegm(published), UTC) if published else None,
                description=e.get("summary") or "",
                thumbnail_url=thumbs[0].get("url") if thumbs else None,
            )
        )
    return out


def search(query: str, limit: int = 20) -> list[VideoEntry]:
    with _ydl(extract_flat=True) as y:
        info = y.extract_info(f"ytsearch{limit}:{query}", download=False)
    out = []
    for e in (info or {}).get("entries") or []:
        if not e or not e.get("id") or not e.get("channel_id"):
            continue
        out.append(
            VideoEntry(
                video_id=e["id"],
                title=e.get("title") or "",
                channel_id=e.get("channel_id"),
                channel_name=e.get("channel"),
                views=e.get("view_count"),
                duration_s=int(e["duration"]) if e.get("duration") else None,
            )
        )
    return out


def video_details(video_id: str) -> dict[str, Any]:
    with _ydl() as y:
        info = y.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
    info = info or {}
    return {
        "duration_s": info.get("duration"),
        "views": info.get("view_count"),
        "likes": info.get("like_count"),
        "comments": info.get("comment_count"),
        "description": (info.get("description") or "")[:5000],
        "tags": (info.get("tags") or [])[:20],
        "language": info.get("language"),
        "thumbnail_url": info.get("thumbnail"),
    }


def transcript(video_id: str, preferred: list[str] | None = None, max_chars: int = 60_000) -> str | None:
    """Plain transcript text in the original or a preferred language; None when unavailable."""
    global _blocked_until
    if captions_blocked():
        return None
    api = YouTubeTranscriptApi()
    try:
        listing = api.list(video_id)
        available = list(listing)
        if not available:
            return None
        codes = [t.language_code for t in available]
        wanted = [c for c in (preferred or []) if c in codes]
        manual = [t.language_code for t in available if not t.is_generated]
        order = wanted + manual + codes
        fetched = api.fetch(video_id, languages=list(dict.fromkeys(order)))
        text = " ".join(s.text.replace("\n", " ") for s in fetched)
        return re.sub(r"\s+", " ", text).strip()[:max_chars] or None
    except Exception as exc:  # noqa: BLE001 — library raises many types (disabled, blocked, not found…)
        name = exc.__class__.__name__
        if name in ("IpBlocked", "RequestBlocked", "TooManyRequests") or "429" in str(exc)[:2000]:
            _blocked_until = time.monotonic() + BLOCK_PAUSE_S
            log.warning("YouTube chwilowo blokuje napisy (%s) — przerwa %d min", name, BLOCK_PAUSE_S // 60)
        else:
            log.info("Brak transkrypcji %s: %s", video_id, name)
        return None
