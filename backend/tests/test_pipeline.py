"""End-to-end stage 1 flow with fake YouTube, fake feeds and a fake LLM (no network, no Ollama)."""

from __future__ import annotations

import hashlib
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.collectors import web, youtube

CHANNEL = "UC" + "a" * 22
NOW = datetime.now(UTC)


def fake_vectors(texts: list[str]) -> np.ndarray:
    out = np.zeros((len(texts), 128), dtype=np.float32)
    for row, text in enumerate(texts):
        for word in re.findall(r"\w+", text.lower()):
            out[row, int(hashlib.md5(word.encode()).hexdigest(), 16) % 128] += 1
        out[row, 0] += 0.5
    out /= np.linalg.norm(out, axis=1, keepdims=True)
    return out


async def fake_embed_texts(texts: list[str], batch: int = 16) -> tuple[np.ndarray, str]:
    return fake_vectors(texts), "fake-embed"


def entry(i: int, channel: str, title: str, views: int, days: int) -> youtube.VideoEntry:
    return youtube.VideoEntry(
        video_id=f"{channel[-4:]}vid{i:04d}",
        title=title,
        channel_id=channel,
        channel_name=f"Kanał {channel[-4:]}",
        views=views,
        duration_s=600,
        published_at=NOW - timedelta(days=days),
        description=f"Opis filmu {title}",
    )


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    calls: dict[str, Any] = {"prompts": []}

    monkeypatch.setattr(
        youtube,
        "resolve_channel",
        lambda url: youtube.ChannelInfo(
            CHANNEL, "Grafikomaniak", f"https://www.youtube.com/channel/{CHANNEL}"
        ),
    )
    own = [
        entry(i, CHANNEL, t, 1000 * (i + 1), 30 * i)
        for i, t in enumerate(["Typografia od podstaw", "Raster czy wektor"])
    ]
    monkeypatch.setattr(youtube, "list_channel_videos", lambda cid, limit=50: own)

    def rss(cid: str) -> list[youtube.VideoEntry]:
        if cid == CHANNEL:
            return own
        return [
            entry(i, cid, f"Blender geometry nodes tutorial part {i}", 5000 if i else 60000, i * 7 + 1)
            for i in range(8)
        ]

    monkeypatch.setattr(youtube, "channel_rss", rss)
    monkeypatch.setattr(
        youtube,
        "search",
        lambda q, limit=20: [
            youtube.VideoEntry(
                video_id=f"s{i}", title=q, channel_id="UC" + str(i) * 22, channel_name=f"Foreign {i}"
            )
            for i in range(3)
        ],
    )
    monkeypatch.setattr(
        youtube, "video_details", lambda vid: {"duration_s": 700, "likes": 10, "description": "desc"}
    )
    monkeypatch.setattr(
        youtube, "transcript", lambda vid, preferred=None, max_chars=60000: "Cześć, dziś pokażę " * 50
    )
    monkeypatch.setattr(
        web,
        "fetch_feed",
        lambda url, limit=40: web.FeedInfo(
            url,
            "Feed",
            [
                web.FeedEntry(f"{url}/post{i}", f"Nowa wersja programu {i}", "Treść " * 100, NOW, None)
                for i in range(3)
            ],
        ),
    )
    monkeypatch.setattr(web, "discover_feed", lambda url: None)
    monkeypatch.setattr(web, "article_text", lambda url, max_chars=8000: None)

    import app.llm.service as service
    import app.services.embeddings as embeddings

    monkeypatch.setattr(service, "embed_texts", fake_embed_texts)
    monkeypatch.setattr(embeddings, "embed_texts", fake_embed_texts)

    from app.agents import analyze, channel, discovery, ideas, scripts

    async def fake_chat_json(role: Any, prompt: Any, schema: Any, **_: Any) -> tuple[Any, str]:
        calls["prompts"].append(prompt.user)
        name = schema.__name__
        data: dict[str, Any]
        if name == "ProfileProposal":
            data = {
                "niche": "Grafika komputerowa i projektowanie graficzne",
                "subtopics": ["typografia", "Blender"],
                "keywords": ["typografia", "grafika wektorowa"],
                "keywords_en": ["typography", "vector graphics"],
                "channel_language": "pl",
                "audience": "Początkujący graficy",
                "style_notes": "Mówi na Ty, spokojnie.",
                "video_formats": [{"id": v.video_id, "format": "Poradnik / teoria"} for v in own],
                "suggested_search_languages": ["en", "de"],
            }
        elif name == "Queries":
            data = {"queries": ["Blender Tutorial deutsch", "Grafikdesign lernen"]}
        elif name == "ArticleAnalysis":
            data = {
                "title_pl": "Nowa wersja",
                "summary_pl": "Streszczenie.",
                "tags": ["news"],
                "key_points": [],
                "relevance": 70,
            }
        elif name == "ChunkNotes":
            data = {"notes": ["punkt"]}
        elif name == "VideoAnalysis":
            data = {
                "title_pl": "Węzły geometrii",
                "summary_pl": "Film o węzłach.",
                "format": "Tutorial",
                "hook": "Pokazuje efekt na start",
                "why_it_works": "Konkret",
                "tags": ["blender"],
                "relevance": 80,
            }
        elif name == "IdeaBatch":
            data = {
                "ideas": [
                    {
                        "title": f"Pomysł {i}: geometry nodes dla grafików {i}",
                        "angle": f"Kąt numer {i} unikalny{i}",
                        "format": "Tutorial" if i else "Recenzja",
                        "audience": "początkujący",
                        "effort": "M",
                        "rationale": "Bo działa za granicą [M1].",
                        "source_ids": [1, 99] if i == 0 else [i + 1],
                        "novelty": i == 0,
                    }
                    for i in range(3)
                ]
                + [
                    {
                        "title": "Bez źródeł",
                        "angle": "x",
                        "format": "News",
                        "audience": "x",
                        "effort": "S",
                        "rationale": "x",
                        "source_ids": [999],
                    }
                ]
            }
        elif name == "Outline":
            data = {
                "hook_options": ["Haczyk A", "Haczyk B"],
                "sections": [
                    {
                        "title": t,
                        "goal": "cel",
                        "points": ["p"],
                        "visuals": "ekran",
                        "seconds": 60,
                        "source_refs": [1],
                    }
                    for t in ["Wstęp", "Część główna", "Zakończenie"]
                ],
                "thumbnail_ideas": ["Miniatura"],
                "title_options": ["Tytuł 1"],
                "description": "Opis",
                "tags": ["tag"],
            }
        else:  # pragma: no cover
            raise AssertionError(name)
        return schema.model_validate(data), "fake-llm"

    async def fake_stream(role: Any, prompt: Any, temperature: float = 0.7) -> Any:
        for chunk in ["Tekst ", "sekcji."]:
            yield chunk

    for module in (analyze, channel, discovery, ideas, scripts):
        monkeypatch.setattr(module, "chat_json", fake_chat_json)
    monkeypatch.setattr(scripts, "stream_text", fake_stream)
    monkeypatch.setattr(analyze, "MIN_SIMILARITY", -1.0)
    monkeypatch.setattr(discovery, "ACTIVE_MIN_SIMILARITY", -1.0)
    monkeypatch.setattr(discovery, "score_channel", lambda sim, recent, views, hits: 0.5 + hits / 100)
    return calls


def wait_job(client: TestClient, job_id: int, timeout: float = 30) -> dict[str, Any]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = next(j for j in client.get("/api/jobs").json() if j["id"] == job_id)
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.05)
    raise AssertionError("job timeout")


def test_full_flow(client: TestClient, fakes: dict[str, Any]) -> None:
    assert client.get("/api/profile").json()["profile"] is None
    assert client.post("/api/runs").status_code == 409  # no channel yet

    # 1. channel → profile proposal
    job = client.post("/api/profile/analyze", json={"url": "https://www.youtube.com/@grafikomaniak"}).json()
    done = wait_job(client, job["id"])
    assert done["status"] == "done", done
    data = client.get("/api/profile").json()
    profile = data["profile"]
    assert profile["name"] == "Grafikomaniak"
    assert profile["search_languages"] == ["en", "de"]
    assert profile["formats"] == [{"name": "Poradnik / teoria", "weight": 3}]
    assert len(data["videos"]) == 2 and data["videos"][0]["transcript"]

    # 2. creator edits the profile
    r = client.put("/api/profile", json={"keywords": ["typografia", " ", "Blender"], "status": "active"})
    assert r.json()["keywords"] == ["typografia", "Blender"]

    # 3. full analysis run — no sources yet, so discovery runs first
    job = client.post("/api/runs").json()
    done = wait_job(client, job["id"])
    assert done["status"] == "done", done
    stats = done["result"]
    assert stats["discovery"]["active"] > 0
    assert stats["videos"] > 0 and stats["articles"] > 0, stats

    sources = client.get("/api/sources").json()
    assert {s["type"] for s in sources} == {"yt_channel", "rss"}
    assert all(s["score_reason"] for s in sources)
    assert CHANNEL not in {s["external_id"] for s in sources}  # own channel is never a source

    videos = client.get("/api/materials", params={"kind": "video", "sort": "outlier"}).json()
    assert videos and videos[0]["video"]["outlier_score"] >= videos[-1]["video"]["outlier_score"]
    assert videos[0]["extra"]["format"] == "Tutorial"
    assert client.get("/api/materials", params={"kind": "article"}).json()

    # 4. ideas: each has sources; the idea without a valid source is dropped
    ideas = client.get("/api/ideas").json()
    assert len(ideas) == 3
    assert all(i["sources"] for i in ideas)
    assert "Bez źródeł" not in {i["idea"]["title"] for i in ideas}
    novelty = [i for i in ideas if i["idea"]["novelty"]]
    assert "Recenzja" in {i["idea"]["format"] for i in novelty}  # creator never made a review

    idea_id = ideas[0]["idea"]["id"]
    assert client.patch(f"/api/ideas/{idea_id}", json={"status": "saved"}).json()["status"] == "saved"

    # 5. script from an idea
    res = client.post(
        "/api/scripts", json={"idea_id": idea_id, "options": {"mode": "outline", "minutes": 3}}
    ).json()
    script_id = res["script"]["id"]
    done = wait_job(client, res["job"]["id"])
    assert done["status"] == "done", done
    detail = client.get(f"/api/scripts/{script_id}").json()
    md = detail["script"]["draft_md"]
    assert md.startswith("# ") and "## 1. Wstęp" in md and "Tekst sekcji." in md and "## Źródła" in md
    assert [v["number"] for v in detail["versions"]] == [1]
    assert client.get("/api/ideas", params={"status": "scripted"}).json()

    # 6. user edits, then regenerates: the edit is kept as its own version
    client.put(f"/api/scripts/{script_id}", json={"draft_md": md + "\nMoja poprawka"})
    job = client.post(f"/api/scripts/{script_id}/regenerate", json={"mode": "full", "minutes": 3}).json()
    assert wait_job(client, job["id"])["status"] == "done"
    versions = client.get(f"/api/scripts/{script_id}").json()["versions"]
    assert [(v["number"], v["author"]) for v in versions] == [(3, "ai"), (2, "user"), (1, "ai")]
    v2 = client.get(f"/api/scripts/{script_id}/versions/2").json()
    assert v2["content_md"].endswith("Moja poprawka")

    # 7. block a source; second run reuses sources and adds nothing duplicate
    src_id = sources[0]["id"]
    assert client.patch(f"/api/sources/{src_id}", json={"status": "blocked"}).json()["enabled"] is False
    job = client.post("/api/runs").json()
    done = wait_job(client, job["id"])
    assert done["status"] == "done" and "discovery" not in done["result"]


def test_prompts_wrap_web_content(client: TestClient, fakes: dict[str, Any]) -> None:
    job = client.post("/api/profile/analyze", json={"url": CHANNEL}).json()
    wait_job(client, job["id"])
    job = client.post("/api/runs").json()
    wait_job(client, job["id"])
    news_prompts = [p for p in fakes["prompts"] if "Analizowany film" in p or "Artykuł ze strony" in p]
    assert news_prompts and all("<<<" in p and ">>>" in p for p in news_prompts)


def test_outlier_score_age_adjusted() -> None:
    from app.agents.collect import outlier_score

    now = datetime.now(UTC)
    fresh = outlier_score(5000, 10000, now - timedelta(days=1), now)
    old = outlier_score(5000, 10000, now - timedelta(days=30), now)
    assert fresh is not None and old is not None and fresh > old
    assert outlier_score(None, 100, None, now) is None


def test_format_weights() -> None:
    from app.agents.channel import compute_format_weights
    from app.db.models import OwnVideo

    vids = [
        OwnVideo(profile_id=1, youtube_id=str(i), title="t", views=v, format=f)
        for i, (v, f) in enumerate([(100, "Tutorial"), (100, "Tutorial"), (100, "Tutorial"), (50, "News")])
    ]
    weights = {w["name"]: w["weight"] for w in compute_format_weights(vids)}
    assert weights["Tutorial"] == 3 and weights["News"] == 1


def test_clean_section_and_refs() -> None:
    from app.agents.ideas import strip_refs
    from app.agents.scripts import clean_section

    raw = (
        'OK, oto tekst do sekcji "X", napisany zgodnie z wytycznymi:\n\n'
        '"Dobra [{1}].\n`> [EKRAN] Logo.`\nDalej.'
    )
    out = clean_section(raw)
    assert out.startswith("Dobra [1].")
    assert "\n\n> [EKRAN] Logo.\n\nDalej." in out
    assert strip_refs("Bo działa [M1], a tu [3, 7].") == "Bo działa, a tu."
