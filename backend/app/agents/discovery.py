"""SourceScout: finds YouTube channels and websites matching a creator profile — no user input needed."""

from __future__ import annotations

import asyncio
import logging
import math
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any
from urllib.parse import urlparse

import numpy as np
from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from app.collectors import catalog, web, youtube, youtube_api
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, Item, ItemAnalysis, Source, VideoMeta, utcnow
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt
from app.services.embeddings import embed_one
from app.services.profiles import profile_text

log = logging.getLogger("ytcreator.discovery")

LANGUAGE_NAMES = {
    "pl": "polski",
    "en": "angielski",
    "de": "niemiecki",
    "es": "hiszpański",
    "ja": "japoński",
    "fr": "francuski",
    "it": "włoski",
    "pt": "portugalski",
    "ru": "rosyjski",
    "ko": "koreański",
    "zh": "chiński",
    "uk": "ukraiński",
    "cs": "czeski",
    "nl": "niderlandzki",
    "tr": "turecki",
}

QUERIES_PER_LANGUAGE = 5
RESULTS_PER_QUERY = 20
CANDIDATES_PER_LANGUAGE = 15
ACTIVE_PER_LANGUAGE = 8
PROPOSED_PER_LANGUAGE = 6
SITES_ACTIVE = 5
ACTIVE_MIN_SIMILARITY = 0.50  # weaker matches are only proposed — the creator decides
SITES_PROPOSED = 5
LINKED_CANDIDATES = 6
LINKED_MIN_COUNT = 2
LINKED_MIN_RELEVANCE = 60
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_SKIP_HOSTS = (
    "youtube.com",
    "youtu.be",
    "google.",
    "facebook.com",
    "instagram.com",
    "twitter.com",
    "x.com",
    "tiktok.com",
    "patreon.com",
    "discord.gg",
    "discord.com",
    "linktr.ee",
    "amazon.",
    "amzn.",
    "bit.ly",
    "t.co",
    "reddit.com",
    "twitch.tv",
    "linkedin.com",
    "pinterest.",
    "threads.net",
    "ko-fi.com",
    "buymeacoffee.com",
    "paypal.",
    "gumroad.com",
    "spotify.com",
    "apple.com",
    "goo.gl",
    "github.com",
    "gofund.me",
    "skillshare.",
    "udemy.com",
    "artstation.com",
    "behance.net",
    "tinyurl.com",
)


class Queries(BaseModel):
    queries: list[str] = Field(max_length=10)


@dataclass
class Candidate:
    channel_id: str
    name: str
    hits: int = 0
    lang_hits: dict[str, int] = field(default_factory=lambda: defaultdict(int))
    score: float = 0.0
    reason: str = ""
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def language(self) -> str:
        return max(self.lang_hits.items(), key=lambda kv: kv[1])[0] if self.lang_hits else "en"


def fmt_views(n: float) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} mln".replace(".", ",")
    if n >= 1000:
        return f"{round(n / 1000)} tys."
    return str(int(n))


def score_channel(similarity: float, recent_90d: int, median_views: float, hits: int) -> float:
    """0..1. Topic match matters most; activity and reach (log-scaled, so small channels can win) next."""
    match = min(max((similarity - 0.30) / 0.35, 0.0), 1.0)
    activity = min(recent_90d / 6, 1.0)
    reach = min(max(math.log10(median_views + 10) / 5, 0.2), 1.0)
    return float(match**1.5 * (0.35 + 0.65 * activity) * reach * (1 + 0.08 * min(hits, 5)))


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def linked_domains(profile_id: int, known: set[str]) -> list[tuple[str, int]]:
    """Domains most often linked in descriptions of well-matching analysed videos (one count per channel)."""
    with Session(get_engine()) as s:
        rows = s.exec(
            select(Item.raw_text, VideoMeta.channel_id)
            .join(ItemAnalysis, col(ItemAnalysis.item_id) == col(Item.id))
            .join(VideoMeta, col(VideoMeta.item_id) == col(Item.id))
            .where(Item.profile_id == profile_id, ItemAnalysis.relevance >= LINKED_MIN_RELEVANCE)
        ).all()
    seen: dict[str, set[str]] = defaultdict(set)
    for text, channel_id in rows:
        for url in _URL.findall(text or ""):
            host = _host(url)
            if not host or "." not in host or host in known or any(skip in host for skip in _SKIP_HOSTS):
                continue
            seen[host].add(channel_id or "")
    ranked = sorted(((h, len(ch)) for h, ch in seen.items()), key=lambda x: -x[1])
    return [(h, n) for h, n in ranked if n >= LINKED_MIN_COUNT]


async def _queries_for(profile: ChannelProfile, lang: str, ctx: JobContext) -> list[str]:
    if lang == profile.language:
        return (profile.keywords or [profile.niche])[:QUERIES_PER_LANGUAGE]
    if lang == "en" and profile.keywords_en:
        base = profile.keywords_en[:QUERIES_PER_LANGUAGE]
        return [f"{k} tutorial" if len(k.split()) < 2 else k for k in base]
    prompt = render_prompt(
        "search_queries",
        niche=profile.niche,
        subtopics=profile.subtopics,
        keywords=profile.keywords_en or profile.keywords,
        language=lang,
        language_name=LANGUAGE_NAMES.get(lang, lang),
        count=QUERIES_PER_LANGUAGE,
    )
    async with ctx.llm():
        result, _ = await chat_json(Role.FAST, prompt, Queries, temperature=0.4)
    return [q.strip() for q in result.queries if q.strip()][:QUERIES_PER_LANGUAGE]


async def discover(ctx: JobContext, profile_id: int, start: float = 0.0, span: float = 1.0) -> dict[str, Any]:
    def step(frac: float, msg: str) -> None:
        ctx.progress(start + span * frac, msg, force=True)

    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        existing = {
            (src.type, src.external_id): src
            for src in s.exec(select(Source).where(Source.profile_id == profile_id))
        }
    own_channel = profile.youtube_channel_id
    profile_vec = await embed_one(profile_text(profile))

    # 1. search queries per language
    languages = list(dict.fromkeys(profile.search_languages or ["en"]))
    queries: list[tuple[str, str]] = []
    for i, lang in enumerate(languages):
        step(
            0.02 + 0.1 * i / len(languages), f"Przygotowuję wyszukiwanie ({LANGUAGE_NAMES.get(lang, lang)})…"
        )
        for q in await _queries_for(profile, lang, ctx):
            queries.append((lang, q))

    # 2. YouTube search → candidate channels
    candidates: dict[str, Candidate] = {}
    sem = asyncio.Semaphore(4)

    # with the creator's YouTube API key the first searches use the API (recent videos only)
    api_left = youtube_api.SEARCHES_PER_DISCOVERY if youtube_api.available() else 0

    async def run_search(lang: str, q: str) -> None:
        nonlocal api_left
        async with sem:
            results: list[youtube.VideoEntry] | None = None
            if api_left > 0:
                api_left -= 1
                try:
                    results = await asyncio.to_thread(
                        youtube_api.search, q, RESULTS_PER_QUERY, lang, utcnow() - timedelta(days=90)
                    )
                except youtube.YouTubeError as exc:
                    log.info("YouTube API: %s", exc)
                    if isinstance(exc, youtube_api.QuotaExceeded):
                        api_left = 0
            if results is None:
                try:
                    results = await asyncio.to_thread(youtube.search, q, RESULTS_PER_QUERY)
                except Exception as exc:  # noqa: BLE001
                    log.warning("Wyszukiwanie '%s' nie powiodło się: %s", q, exc)
                    return
        for v in results:
            if not v.channel_id or v.channel_id == own_channel:
                continue
            c = candidates.setdefault(v.channel_id, Candidate(v.channel_id, v.channel_name or v.channel_id))
            c.hits += 1
            c.lang_hits[lang] += 1

    step(0.15, f"Szukam kanałów na YouTube ({len(queries)} wyszukiwań)…")
    await asyncio.gather(*(run_search(lang, q) for lang, q in queries))
    ctx.check()

    by_lang: dict[str, list[Candidate]] = defaultdict(list)
    for c in candidates.values():
        by_lang[c.language].append(c)
    shortlist = [
        c for lang in by_lang for c in sorted(by_lang[lang], key=lambda c: -c.hits)[:CANDIDATES_PER_LANGUAGE]
    ]

    # 3. recent uploads via RSS → activity, reach, topic match
    step(0.35, f"Sprawdzam {len(shortlist)} kanałów…")
    feeds: dict[str, list[youtube.VideoEntry]] = {}
    rss_sem = asyncio.Semaphore(6)

    async def load_rss(c: Candidate) -> None:
        async with rss_sem:
            try:
                feeds[c.channel_id] = await asyncio.to_thread(youtube.channel_rss, c.channel_id)
            except Exception:  # noqa: BLE001
                feeds[c.channel_id] = []

    await asyncio.gather(*(load_rss(c) for c in shortlist))
    ctx.check()

    texts = []
    usable: list[Candidate] = []
    for c in shortlist:
        entries = feeds.get(c.channel_id) or []
        if not entries:
            continue
        usable.append(c)
        texts.append(c.name + " | " + "; ".join(e.title for e in entries[:15]))
    step(0.55, "Oceniam dopasowanie kanałów do Twojej tematyki…")
    from app.llm.service import embed_texts

    matrix, _ = await embed_texts(texts) if texts else (np.zeros((0, 0)), "")
    now = utcnow()
    for c, vec in zip(usable, matrix, strict=False):
        entries = feeds[c.channel_id]
        sim = float(vec @ profile_vec)
        recent = [e for e in entries if e.published_at and now - e.published_at <= timedelta(days=90)]
        views = [e.views for e in entries if e.views is not None]
        median_views = statistics.median(views) if views else 0
        last = max((e.published_at for e in entries if e.published_at), default=None)
        c.score = score_channel(sim, len(recent), median_views, c.hits)
        if last is None or now - last > timedelta(days=120):
            c.score *= 0.2
        per_week = len(recent) / 13
        freq = (
            f"ok. {per_week:.1f}".replace(".", ",") + " filmu tygodniowo"
            if per_week >= 1
            else f"{len(recent)} filmów w 3 mies."
        )
        c.reason = (
            f"Dopasowanie {round(sim * 100)}% · {freq} · mediana {fmt_views(median_views)} wyświetleń · "
            f"{LANGUAGE_NAMES.get(c.language, c.language)}"
        )
        c.stats = {
            "similarity": round(sim, 3),
            "recent_90d": len(recent),
            "median_views": median_views,
            "hits": c.hits,
            "last_upload": last.isoformat() if last else None,
        }

    # 4. websites from the niche catalogue
    step(0.65, "Sprawdzam strony z nowościami…")
    site_texts = [f"{site.name}. {site.about}" for site in catalog.SITES]
    site_matrix, _ = await embed_texts(site_texts)
    site_sims = site_matrix @ profile_vec
    ranked_sites = sorted(zip(catalog.SITES, site_sims, strict=True), key=lambda x: -x[1])
    chosen_sites = [
        (site, float(sim)) for site, sim in ranked_sites[: SITES_ACTIVE + SITES_PROPOSED + 3] if sim > 0.35
    ]

    verified: list[tuple[catalog.CatalogSite, float, str, str]] = []

    async def verify(site: catalog.CatalogSite, sim: float) -> None:
        feed_url = site.feed
        try:
            if feed_url:
                info = await asyncio.to_thread(web.fetch_feed, feed_url, 5)
            else:
                raise ValueError("no feed")
        except Exception:  # noqa: BLE001
            found = await asyncio.to_thread(web.discover_feed, site.home)
            if not found:
                return
            try:
                info = await asyncio.to_thread(web.fetch_feed, found, 5)
            except Exception:  # noqa: BLE001
                return
            feed_url = found
        if info.entries or (site.may_be_empty and feed_url == site.feed):
            verified.append((site, sim, feed_url or info.feed_url, info.feed_url))

    await asyncio.gather(*(verify(site, sim) for site, sim in chosen_sites))
    verified.sort(key=lambda x: -x[1])
    ctx.check()

    # 5. websites the best-matching foreign videos link to in their descriptions
    step(0.8, "Sprawdzam strony polecane w opisach filmów…")
    known_hosts = {_host(src.url) for src in existing.values()} | {_host(site.home) for site, *_ in verified}
    linked: list[tuple[str, int, str, str]] = []
    for host, count in linked_domains(profile_id, known_hosts)[:LINKED_CANDIDATES]:
        feed_url = await asyncio.to_thread(web.discover_feed, f"https://{host}")
        if not feed_url or ("rss", feed_url) in existing:
            continue
        try:
            info = await asyncio.to_thread(web.fetch_feed, feed_url, 3)
        except Exception:  # noqa: BLE001
            continue
        if info.entries:
            linked.append((host, count, feed_url, info.title or host))
    ctx.check()

    # 6. save
    step(0.9, "Zapisuję znalezione źródła…")
    added_active = added_proposed = 0
    with Session(get_engine()) as s:
        for lang, group in by_lang.items():
            ranked = sorted(
                (c for c in group if c.channel_id in feeds and c.score > 0.12), key=lambda c: -c.score
            )
            for rank, c in enumerate(ranked[: ACTIVE_PER_LANGUAGE + PROPOSED_PER_LANGUAGE]):
                key = ("yt_channel", c.channel_id)
                strong = c.stats.get("similarity", 0) >= ACTIVE_MIN_SIMILARITY
                status = "active" if rank < ACTIVE_PER_LANGUAGE and strong else "proposed"
                src = existing.get(key)
                if src is not None:
                    if src.origin == "discovered" and src.status in ("active", "proposed"):
                        src.score, src.score_reason, src.stats = round(c.score, 3), c.reason, c.stats
                        s.add(src)
                    continue
                s.add(
                    Source(
                        profile_id=profile_id,
                        type="yt_channel",
                        name=c.name,
                        url=f"https://www.youtube.com/channel/{c.channel_id}",
                        external_id=c.channel_id,
                        language=lang,
                        enabled=status == "active",
                        origin="discovered",
                        status=status,
                        score=round(c.score, 3),
                        score_reason=c.reason,
                        stats=c.stats,
                    )
                )
                added_active += status == "active"
                added_proposed += status == "proposed"
        for rank, (site, sim, feed_url, _) in enumerate(verified[: SITES_ACTIVE + SITES_PROPOSED]):
            key = ("rss", feed_url)
            if key in existing:
                continue
            status = "active" if rank < SITES_ACTIVE else "proposed"
            s.add(
                Source(
                    profile_id=profile_id,
                    type="rss",
                    name=site.name,
                    url=site.home,
                    external_id=feed_url,
                    language=site.language,
                    enabled=status == "active",
                    origin="catalog",
                    status=status,
                    score=round(sim, 3),
                    score_reason=f"Dopasowanie {round(sim * 100)}% · strona z nowościami",
                )
            )
            added_active += status == "active"
            added_proposed += status == "proposed"
        for host, count, feed_url, title in linked:
            s.add(
                Source(
                    profile_id=profile_id,
                    type="rss",
                    name=title[:80],
                    url=f"https://{host}",
                    external_id=feed_url,
                    language=None,
                    enabled=False,
                    origin="discovered",
                    status="proposed",
                    score=0.0,
                    score_reason=f"Podlinkowana w {count} opisach dobrze pasujących filmów",
                )
            )
            added_proposed += 1
        if ("hn", "hn") not in existing:
            s.add(
                Source(
                    profile_id=profile_id,
                    type="hn",
                    name="Hacker News",
                    url="https://news.ycombinator.com",
                    external_id="hn",
                    language="en",
                    enabled=False,
                    origin="catalog",
                    status="proposed",
                    score_reason="Popularne wpisy z Hacker News dla Twoich słów kluczowych (po angielsku)",
                )
            )
            added_proposed += 1
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        profile.last_discovery_at = utcnow()
        s.add(profile)
        s.commit()
    step(1.0, f"Znaleziono {added_active} źródeł, {added_proposed} propozycji")
    return {"active": added_active, "proposed": added_proposed, "candidates": len(candidates)}
