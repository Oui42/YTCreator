"""Hacker News stories via the public Algolia search API (no key). Blocking — use to_thread."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx

from app.collectors.web import USER_AGENT, FeedEntry

API = "https://hn.algolia.com/api/v1/search_by_date"
MIN_POINTS = 20  # skip stories nobody upvoted


def search_stories(query: str, days: int = 30, limit: int = 20) -> list[FeedEntry]:
    since = int((datetime.now(UTC) - timedelta(days=days)).timestamp())
    r = httpx.get(
        API,
        params={
            "query": query,
            "tags": "story",
            "numericFilters": f"created_at_i>{since},points>={MIN_POINTS}",
            "hitsPerPage": limit,
        },
        headers={"User-Agent": USER_AGENT},
        timeout=15,
    )
    r.raise_for_status()
    out = []
    for hit in r.json().get("hits", []):
        title = (hit.get("title") or "").strip()
        if not title:
            continue
        discussion = f"https://news.ycombinator.com/item?id={hit.get('objectID')}"
        points, comments = hit.get("points", 0), hit.get("num_comments", 0)
        out.append(
            FeedEntry(
                url=hit.get("url") or discussion,
                title=title,
                summary=f"{points} punktów, {comments} komentarzy na Hacker News. Dyskusja: {discussion}",
                published_at=datetime.fromtimestamp(int(hit.get("created_at_i") or 0), UTC),
                author=hit.get("author"),
            )
        )
    return out
