"""RSS/Atom feeds: fetching, feed autodiscovery and article text extraction. Blocking — use to_thread."""

from __future__ import annotations

import calendar
import hashlib
import html
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urljoin, urlparse, urlunparse

import feedparser
import httpx

log = logging.getLogger("ytcreator.web")
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) YTCreator/0.1 (+feed reader)"
_TAG = re.compile(r"<[^>]+>")


@dataclass
class FeedEntry:
    url: str
    title: str
    summary: str
    published_at: datetime | None
    author: str | None


@dataclass
class FeedInfo:
    feed_url: str
    title: str
    entries: list[FeedEntry]


def _get(url: str, timeout: float = 15.0) -> httpx.Response:
    return httpx.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True)


def strip_html(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", text or ""))).strip()


def canonical_url(url: str) -> str:
    p = urlparse(url)
    query = "&".join(
        q for q in p.query.split("&") if q and not q.lower().startswith(("utm_", "fbclid", "ref="))
    )
    return urlunparse((p.scheme, p.netloc.lower(), p.path.rstrip("/") or "/", "", query, ""))


def content_hash(*parts: str) -> str:
    return hashlib.sha1("|".join(p.strip().lower() for p in parts).encode()).hexdigest()


def fetch_feed(feed_url: str, limit: int = 40) -> FeedInfo:
    r = _get(feed_url)
    r.raise_for_status()
    parsed = feedparser.parse(r.content)
    if parsed.bozo and not parsed.entries:
        raise ValueError("To nie jest poprawny kanał RSS/Atom.")
    entries = []
    for e in parsed.entries[:limit]:
        link = e.get("link")
        title = strip_html(e.get("title") or "")
        if not link or not title:
            continue
        date = e.get("published_parsed") or e.get("updated_parsed")
        body = ""
        if e.get("content"):
            body = e["content"][0].get("value") or ""
        body = body or e.get("summary") or ""
        entries.append(
            FeedEntry(
                url=link,
                title=title,
                summary=strip_html(body)[:6000],
                published_at=datetime.fromtimestamp(calendar.timegm(date), UTC) if date else None,
                author=e.get("author"),
            )
        )
    return FeedInfo(feed_url=str(r.url), title=strip_html(parsed.feed.get("title") or ""), entries=entries)


_LINK_TAG = re.compile(r"<link\b[^>]*>", re.IGNORECASE)


def discover_feed(page_url: str) -> str | None:
    """Find an RSS/Atom feed for a website: <link rel=alternate> first, then common paths."""
    try:
        r = _get(page_url)
        if "xml" in r.headers.get("content-type", "") or r.text.lstrip().startswith("<?xml"):
            return str(r.url)
        for tag in _LINK_TAG.findall(r.text[:200_000]):
            low = tag.lower()
            if "alternate" in low and ("rss" in low or "atom" in low):
                m = re.search(r'href=["\']([^"\']+)', tag, re.IGNORECASE)
                if m:
                    return urljoin(str(r.url), html.unescape(m.group(1)))
    except httpx.HTTPError:
        pass
    for path in ("/feed/", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml"):
        candidate = urljoin(page_url, path)
        try:
            r = _get(candidate, timeout=8)
            if r.status_code == 200 and ("<rss" in r.text[:2000] or "<feed" in r.text[:2000]):
                return str(r.url)
        except httpx.HTTPError:
            continue
    return None


def article_text(url: str, max_chars: int = 8000) -> str | None:
    try:
        import trafilatura

        r = _get(url)
        if r.status_code != 200:
            return None
        text = trafilatura.extract(r.text, include_comments=False, include_tables=False)
        return text[:max_chars] if text else None
    except Exception:  # noqa: BLE001
        return None
