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

    from app.agents import analyze, assist, channel, discovery, ideas, scripts, style, trends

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
        elif name == "OwnVideoNotes":
            data = {
                "summary": "Film o typografii.",
                "topics": ["typografia", "kerning"],
                "opening": "Wita się i zapowiada temat.",
                "closing": "Prosi o subskrypcję.",
                "phrases": ["Siema, tu Grafikomaniak"],
                "address": "ty",
            }
        elif name == "StyleGuide":
            data = {
                "tone": "Luźny i konkretny.",
                "address": "ty",
                "opening": "Siema i od razu temat.",
                "closing": "Prośba o subskrypcję.",
                "phrases": ["Siema, tu Grafikomaniak"],
                "pacing": "Szybko do konkretów.",
                "explaining": "Krok po kroku na ekranie.",
                "avoid": ["formalny język"],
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
        elif name == "TrendName":
            data = {
                "label": "Węzły geometrii w Blenderze",
                "description": "Dużo poradników o węzłach geometrii.",
                "why_now": "Kilka kanałów publikuje o tym naraz.",
                "in_niche": True,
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

    for module in (analyze, channel, discovery, ideas, scripts, style, trends):
        monkeypatch.setattr(module, "chat_json", fake_chat_json)
    monkeypatch.setattr(scripts, "stream_text", fake_stream)
    monkeypatch.setattr(assist, "stream_text", fake_stream)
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
    # ChannelAnalyst ran as part of the channel job
    assert profile["style_guide"]["address"] == "ty" and profile["style_analyzed_at"]
    assert data["videos"][0]["summary"] == "Film o typografii."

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
    assert {s["type"] for s in sources} == {"yt_channel", "rss", "hn"}
    assert next(s for s in sources if s["type"] == "hn")["status"] == "proposed"  # opt-in
    assert all(s["score_reason"] for s in sources)
    assert CHANNEL not in {s["external_id"] for s in sources}  # own channel is never a source

    videos = client.get("/api/materials", params={"kind": "video", "sort": "outlier"}).json()
    assert videos and videos[0]["video"]["outlier_score"] >= videos[-1]["video"]["outlier_score"]
    assert videos[0]["extra"]["format"] == "Tutorial"
    assert client.get("/api/materials", params={"kind": "article"}).json()

    # trends: the many "geometry nodes" videos from several channels form one named trend
    assert stats["trends"] >= 1
    trend_list = client.get("/api/trends").json()
    assert trend_list[0]["trend"]["label"] == "Węzły geometrii w Blenderze"
    assert trend_list[0]["trend"]["sources_count"] >= 2 and len(trend_list[0]["trend"]["series"]) == 28
    assert trend_list[0]["examples"]
    detail = client.get(f"/api/trends/{trend_list[0]['trend']['id']}").json()
    assert len(detail["materials"]) == trend_list[0]["trend"]["item_count"]
    assert any("TREND: Węzły geometrii" in p for p in fakes["prompts"])  # the Ideator knows about it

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
    # the style guide and own video summaries reach the prompts
    assert any("Siema, tu Grafikomaniak" in p and "Styl twórcy" in p for p in fakes["prompts"])
    assert any("Typografia od podstaw — Film o typografii." in p for p in fakes["prompts"])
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


def test_multiple_profiles(
    client: TestClient, fakes: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    second = "UC" + "b" * 22

    def resolve(url: str) -> youtube.ChannelInfo:
        cid = second if "drugi" in url else CHANNEL
        name = "Drugi kanał" if cid == second else "Grafikomaniak"
        return youtube.ChannelInfo(cid, name, f"https://www.youtube.com/channel/{cid}")

    monkeypatch.setattr(youtube, "resolve_channel", resolve)

    wait_job(client, client.post("/api/profile/analyze", json={"url": "@pierwszy"}).json()["id"])
    first_id = client.get("/api/profile").json()["profile"]["id"]
    wait_job(client, client.post("/api/runs").json()["id"])
    assert client.get("/api/ideas").json()

    # adding another channel makes it active, with its own empty data
    wait_job(client, client.post("/api/profile/analyze", json={"url": "@drugi"}).json()["id"])
    profiles = client.get("/api/profiles").json()
    assert [p["name"] for p in profiles] == ["Grafikomaniak", "Drugi kanał"]
    assert [p["active"] for p in profiles] == [False, True]
    assert client.get("/api/ideas").json() == []
    assert client.get("/api/sources").json() == []

    # switching back shows the first channel's data again
    assert client.post(f"/api/profiles/{first_id}/activate").status_code == 200
    assert client.get("/api/profile").json()["profile"]["name"] == "Grafikomaniak"
    assert client.get("/api/ideas").json()

    # deleting the active profile removes its data and activates the remaining one
    assert client.delete(f"/api/profiles/{first_id}").status_code == 200
    assert [p["name"] for p in client.get("/api/profiles").json()] == ["Drugi kanał"]
    assert client.get("/api/profile").json()["profile"]["name"] == "Drugi kanał"
    assert client.get("/api/ideas", params={"status": "all"}).json() == []
    assert client.delete("/api/profiles/9999").status_code == 404


def test_source_maintenance(client: TestClient) -> None:
    from sqlmodel import Session, select

    from app.agents import maintenance
    from app.db.models import ChannelProfile, Item, ItemAnalysis, Source, utcnow
    from app.db.session import get_engine

    now = utcnow()
    with Session(get_engine()) as s:
        p = ChannelProfile(name="Test")
        s.add(p)
        s.commit()
        pid = p.id
        assert pid is not None

        def source(name: str, origin: str = "discovered") -> Source:
            src = Source(
                profile_id=pid,
                type="rss",
                name=name,
                url=name,
                external_id=name,
                origin=origin,
                status="active",
            )
            s.add(src)
            return src

        old, fresh, mine, weak, good = (
            source("old"),
            source("fresh"),
            source("mine", "user"),
            source("weak"),
            source("good"),
        )
        s.commit()
        for src, rel in ((weak, 10), (good, 80)):
            for i in range(6):
                item = Item(
                    profile_id=pid,
                    source_id=src.id,
                    kind="article",
                    external_id=f"{src.name}{i}",
                    url=f"{src.name}{i}",
                    title="t",
                    content_hash=f"{src.name}{i}",
                )
                s.add(item)
                s.commit()
                s.add(ItemAnalysis(item_id=item.id, relevance=rel, summary_pl="s"))
        s.commit()
        ids = {x.name: x.id for x in (old, fresh, mine, weak, good)}

    stale = maintenance.mark_stale(
        pid,
        {ids["old"]: now - timedelta(days=200), ids["fresh"]: now, ids["mine"]: now - timedelta(days=300)},
    )
    assert stale == 1
    demoted = maintenance.demote_weak(pid)
    assert [d["name"] for d in demoted] == ["weak"]
    with Session(get_engine()) as s:
        status = {
            x.name: (x.status, x.enabled) for x in s.exec(select(Source).where(Source.profile_id == pid))
        }
    assert status["old"] == ("stale", False)
    assert status["fresh"][0] == "active"
    assert status["mine"][0] == "active"  # sources added by the creator are never touched
    assert status["weak"] == ("proposed", False)
    assert status["good"][0] == "active"


def test_linked_domains(client: TestClient) -> None:
    from sqlmodel import Session

    from app.agents.discovery import linked_domains
    from app.db.models import ChannelProfile, Item, ItemAnalysis, VideoMeta
    from app.db.session import get_engine

    with Session(get_engine()) as s:
        p = ChannelProfile(name="Test")
        s.add(p)
        s.commit()
        texts = [
            (
                "A",
                "Assets: https://www.polyhaven.com/hdris and https://patreon.com/me https://known.org/x",
                80,
            ),
            ("B", "HDRI from https://polyhaven.com/a, tutorial https://youtube.com/watch?v=1", 75),
            ("B", "again https://polyhaven.com/b and https://single.net/x", 90),
            ("C", "off-topic https://spam.io/x https://spam.io/y", 20),
            ("D", "https://spam.io/z", 20),
        ]
        for i, (channel, text, rel) in enumerate(texts):
            item = Item(
                profile_id=p.id,
                kind="video",
                external_id=f"v{i}",
                url=f"v{i}",
                title="t",
                content_hash=f"v{i}",
                raw_text=text,
            )
            s.add(item)
            s.commit()
            s.add(VideoMeta(item_id=item.id, channel_id=channel))
            s.add(ItemAnalysis(item_id=item.id, relevance=rel, summary_pl="s"))
        s.commit()
        pid = p.id
    assert pid is not None
    # counted once per channel; social sites, known hosts and off-topic videos are ignored
    assert linked_domains(pid, {"known.org"}) == [("polyhaven.com", 2)]


def test_dedupe_keeps_best_of_same_news() -> None:
    from app.agents.analyze import dedupe

    a = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    a2 = np.array([0.99, 0.141, 0.0], dtype=np.float32)  # same news, another site
    b = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    old = np.array([0.0, 0.0, 1.0], dtype=np.float32)  # analysed in an earlier run
    c = np.array([0.0, 0.1, 0.995], dtype=np.float32)
    vecs = {1: a, 2: a2, 3: b, 4: c}
    kept, dropped = dedupe([(0.5, 1), (0.7, 2), (0.6, 3), (0.9, 4)], vecs, [old])
    assert [i for _, i in kept] == [2, 3]  # the better-scored copy wins
    assert sorted(dropped) == [1, 4]


def test_format_multiplier() -> None:
    from app.services.feedback import format_multiplier

    assert format_multiplier(1, 1) == 1.0  # too few decisions
    assert format_multiplier(0, 10) < 0.7
    assert format_multiplier(10, 0) > 1.3
    assert format_multiplier(0, 100) >= 0.5 and format_multiplier(100, 0) <= 1.5


def test_learning_from_rejections(client: TestClient, fakes: dict[str, Any]) -> None:
    wait_job(client, client.post("/api/profile/analyze", json={"url": CHANNEL}).json()["id"])
    wait_job(client, client.post("/api/runs").json()["id"])
    ideas = client.get("/api/ideas").json()
    assert ideas
    for item in ideas:
        idea = item.get("idea", item)
        r = client.patch(f"/api/ideas/{idea['id']}", json={"status": "rejected", "reject_reason": "off"})
        assert r.json()["reject_reason"] == "off"
    fakes["prompts"].clear()
    wait_job(client, client.post("/api/runs").json()["id"])
    ideator = [p for p in fakes["prompts"] if "MATERIAŁY" in p]
    assert ideator and "nie pasuje do kanału" in ideator[-1]  # the ideator is told what was rejected
    # the fake LLM proposes the same topics again — they are not shown a second time
    assert client.get("/api/ideas").json() == []


def test_editor_assist(client: TestClient, fakes: dict[str, Any]) -> None:
    import json

    wait_job(client, client.post("/api/profile/analyze", json={"url": CHANNEL}).json()["id"])
    res = client.post("/api/scripts", json={"title": "Własny temat", "options": {"minutes": 2}}).json()
    script_id = res["script"]["id"]
    wait_job(client, res["job"]["id"])
    r = client.post(
        f"/api/scripts/{script_id}/assist",
        json={"action": "shorten", "selection": "## 2. Część\nDługi tekst.", "before": "Wstęp."},
    )
    lines = [json.loads(x) for x in r.text.splitlines() if x]
    assert [x["t"] for x in lines[:-1]] == ["Tekst ", "sekcji."]
    assert lines[-1] == {"done": "## 2. Część\n\nTekst sekcji."}  # heading kept
    draft = client.get(f"/api/scripts/{script_id}").json()["script"]["draft_md"]
    assert "Długi tekst" not in draft and "## 2. Część\n\nTekst sekcji." not in draft  # nothing saved

    assert (
        client.post(
            f"/api/scripts/{script_id}/assist", json={"action": "custom", "selection": "x"}
        ).status_code
        == 422
    )
    assert (
        client.post("/api/scripts/9999/assist", json={"action": "improve", "selection": "x"}).status_code
        == 404
    )


def test_assist_task() -> None:
    from app.agents.assist import task_for

    assert task_for("custom", "  Dodaj żart ") == "Dodaj żart"
    assert task_for("shorten", "").startswith("Skróć")
    assert task_for("shorten", "mniej technicznie").endswith("Dodatkowo: mniej technicznie")


def test_style_text() -> None:
    from app.agents.style import style_text
    from app.db.models import ChannelProfile

    p = ChannelProfile(
        name="x",
        style_notes="Bez anglicyzmów.",
        style_guide={"tone": "Luźny", "address": "ty", "phrases": ["No dobra"]},
    )
    text = style_text(p)
    assert "- Ton: Luźny" in text and "bez „Wy”" in text and "najwyżej 1–2" in text
    assert text.endswith("- Uwagi: Bez anglicyzmów.")
    assert style_text(ChannelProfile(name="x")) == ""


def test_run_time_limit(client: TestClient, fakes: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agents import run

    wait_job(client, client.post("/api/profile/analyze", json={"url": CHANNEL}).json()["id"])
    r = client.put("/api/schedule", json={"enabled": False, "time": "07:00", "max_minutes": 5})
    assert r.status_code == 200
    monkeypatch.setattr(run, "MINUTE", -1.0)  # the limit is already used up when analysis starts
    done = wait_job(client, client.post("/api/runs").json()["id"])
    assert done["status"] == "done", done
    assert done["result"]["time_limited"] is True
    assert done["result"]["articles"] == 0 and done["result"]["videos"] == 0


def test_schedule(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core import scheduler as sched
    from app.services.schedule import ScheduleSettings

    assert client.get("/api/schedule").json()["enabled"] is False  # off by default
    assert client.put("/api/schedule", json={"enabled": True, "time": "25:00"}).status_code == 422

    cfg = ScheduleSettings(enabled=True, time="07:00")
    morning = datetime(2026, 12, 13, 6, 59)
    assert not sched.is_due(cfg, morning, None)
    assert sched.is_due(cfg, morning.replace(hour=7, minute=0), None)
    assert sched.is_due(cfg, morning.replace(hour=13), "2026-12-12")  # program was off at 7:00
    assert not sched.is_due(cfg, morning.replace(hour=13), "2026-12-13")  # already ran today
    assert not sched.is_due(ScheduleSettings(enabled=False), morning.replace(hour=9), None)

    # enabling after today's time must not start an analysis right away
    out = client.put("/api/schedule", json={"enabled": True, "time": "00:00", "max_minutes": 30}).json()
    assert out["enabled"] and out["max_minutes"] == 30 and out["next_run"].endswith("T00:00")
    started: list[int] = []
    monkeypatch.setattr("app.agents.run.submit_run", lambda pid, scheduled=False: started.append(pid))
    import asyncio

    asyncio.run(sched.Scheduler().tick(datetime.now()))
    assert started == []


def test_scheduler_runs_confirmed_profiles(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    from sqlmodel import Session

    from app.core import scheduler as sched
    from app.db.models import ChannelProfile
    from app.db.session import get_engine

    with Session(get_engine()) as s:
        s.add(ChannelProfile(name="A", status="active"))
        s.add(ChannelProfile(name="Szkic", status="draft"))
        s.add(ChannelProfile(name="B", status="active"))
        s.commit()
    client.put("/api/schedule", json={"enabled": True, "time": "23:59"})
    started: list[int] = []
    monkeypatch.setattr("app.agents.run.submit_run", lambda pid, scheduled=False: started.append(pid))

    async def ollama_ok() -> bool:
        return True

    monkeypatch.setattr(sched, "ensure_ollama", ollama_ok)
    s_ = sched.Scheduler()
    late = datetime.now().replace(hour=23, minute=59, second=30)
    asyncio.run(s_.tick(late))
    assert started == [1] and s_.queue == [3]  # draft profiles are skipped, one channel at a time
    asyncio.run(s_.tick(late))
    assert started == [1, 3] and s_.queue == []
    asyncio.run(s_.tick(late))
    assert started == [1, 3]  # once a day


def test_export_parser_and_files() -> None:
    from app.services import export

    md = (
        "# Tytuł filmu\n\n## 1. Wstęp _(~1:10)_\n\n"
        "Cześć! To **ważne** i *pochylone* — zobacz [Blender](https://blender.org).\n"
        "Druga linia akapitu.\n\n> [EKRAN] Logo programu.\n\n"
        "- punkt pierwszy\n- punkt drugi\n\n1. krok\n\n---\n\n"
        "## Źródła\n"
    )
    blocks = export.parse(md)
    kinds = [b.kind for b in blocks]
    assert kinds == [
        "heading",
        "heading",
        "paragraph",
        "quote",
        "bullet",
        "bullet",
        "number",
        "rule",
        "heading",
    ]
    para = blocks[2]
    assert export.plain(para.runs).endswith("Druga linia akapitu.")
    assert any(r.bold and r.text == "ważne" for r in para.runs)
    assert any(r.href == "https://blender.org" for r in para.runs)

    docx = export.to_docx(md, "Tytuł")
    assert docx[:2] == b"PK"  # a zip container
    if export.find_fonts() is not None:
        pdf = export.to_pdf(md, "Tytuł")
        assert pdf.startswith(b"%PDF")


def test_export_endpoint(client: TestClient) -> None:
    from sqlmodel import Session

    from app.db.models import ChannelProfile, Script
    from app.db.session import get_engine

    with Session(get_engine()) as s:
        p = ChannelProfile(name="K", status="active")
        s.add(p)
        s.commit()
        s.add(Script(profile_id=p.id, title="Test", draft_md="# Test\n\nTreść."))  # type: ignore[arg-type]
        s.commit()
    r = client.post("/api/scripts/1/export", json={"format": "docx", "markdown": "# Inny\n\nŻółw."})
    assert r.status_code == 200 and r.content[:2] == b"PK"
    assert client.post("/api/scripts/99/export", json={"format": "docx"}).status_code == 404


def test_asr_settings_and_fallback(
    client: TestClient, fakes: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.services import asr

    out = client.get("/api/asr").json()
    assert out["enabled"] is False and out["downloaded"] == []  # off by default, nothing downloaded
    assert client.put("/api/asr", json={"enabled": True, "model": "huge"}).status_code == 422
    assert client.put("/api/asr", json={"enabled": True, "model": "base"}).json()["model"] == "base"
    assert asr.ready() is None  # model not downloaded yet

    # with a "downloaded" model, videos without subtitles get a recognised transcript
    monkeypatch.setattr(asr, "downloaded", lambda name: True)
    monkeypatch.setattr(asr, "package_available", lambda: True)
    heard: list[str] = []

    def fake_transcribe(video_id: str, language: str | None) -> str:
        heard.append(video_id)
        return "Rozpoznany tekst filmu."

    monkeypatch.setattr(asr, "transcribe_video", fake_transcribe)
    monkeypatch.setattr(youtube, "transcript", lambda vid, preferred=None, max_chars=60000: None)
    wait_job(client, client.post("/api/profile/analyze", json={"url": CHANNEL}).json()["id"])
    done = wait_job(client, client.post("/api/runs").json()["id"])
    assert done["status"] == "done", done
    assert done["result"]["asr"] == len(heard) == asr.per_run("mid_gpu")
    videos = client.get("/api/materials", params={"kind": "video", "days": 90}).json()
    assert sum(1 for v in videos if v["video"]["transcript_asr"]) == len(heard)
