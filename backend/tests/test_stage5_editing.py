"""Stage 5: editing style, rough cut + Premiere XML, Premiere panel package, program updates."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.agents import editing_style
from app.agents import rough_cut as rc
from app.db.models import ChannelProfile, OwnVideo, RoughCut, Script
from app.db.session import get_engine
from app.services import app_update, asr, xmeml
from app.services import media_analysis as ma
from tests.media_fixtures import make_talk_clip
from tests.test_pipeline import wait_job

SHOTS = [2.0, 3.0, 1.5, 3.5]  # cuts at 2.0, 5.0, 6.5
SPEECH = [(0.5, 2.0), (2.4, 4.0), (4.6, 7.0), (7.3, 9.5)]

SCRIPT = """# Kolory

## Wstęp
Dziś pokażę wam kolory w projektach.

> [EKRAN] paleta trzech kolorów

## Część główna
Pierwsza zasada to kontrast.

## Źródła
1. [x](https://example.com)
"""


@pytest.fixture
def talk(tmp_path: Path) -> Path:
    path = tmp_path / "nagranie surowe.mkv"
    make_talk_clip(path, SHOTS, SPEECH)
    return path


@pytest.fixture
def profile_id(client: TestClient) -> int:
    with Session(get_engine()) as s:
        p = ChannelProfile(name="Kanał", status="active", niche="grafika", language="pl")
        s.add(p)
        s.commit()
        assert p.id is not None
        return p.id


def test_media_analysis_finds_cuts_and_pauses(talk: Path) -> None:
    info = ma.probe(talk)
    assert info.has_audio and info.channels == 1 and abs(info.duration - 10) < 0.2
    cuts, _ = ma.detect_cuts(talk)
    assert cuts == pytest.approx([2.0, 5.0, 6.5], abs=0.15)
    segments = ma.speech_segments(ma.speech_mask(ma.audio_energy(talk)))
    assert len(segments) == 4
    assert ma.pauses(segments) == pytest.approx([0.4, 0.6, 0.3], abs=0.06)


async def test_editing_style_job(
    client: TestClient, profile_id: int, talk: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Session(get_engine()) as s:
        s.add(OwnVideo(profile_id=profile_id, youtube_id="abc", title="Film", duration_s=600))
        s.add(OwnVideo(profile_id=profile_id, youtube_id="short", title="Short", duration_s=40))
        s.commit()
    fetched: list[str] = []

    def fake_fetch(video_id: str, folder: Path) -> tuple[Path, Path]:
        fetched.append(video_id)
        return talk, talk

    monkeypatch.setattr(editing_style, "fetch", fake_fetch)
    job = wait_job(client, client.post("/api/profile/editing").json()["id"])
    assert job["status"] == "done", job
    assert fetched == ["abc"]  # Shorts are skipped
    profile = client.get("/api/profile").json()["profile"]
    style = profile["editing_style"]
    assert style["avg_shot_s"] == pytest.approx(10 / 4, abs=0.2)
    assert style["rough_cut"]["max_pause_s"] == pytest.approx(0.6, abs=0.06)  # 75th percentile of pauses
    assert "Cięcie średnio co" in style["description"]


def test_retakes_and_script_markers() -> None:
    words = [
        ("Dziś", 0.5, 0.8),
        ("pokażę", 0.8, 1.2),
        ("wam", 1.2, 1.5),
        ("Dziś", 2.4, 2.7),
        ("pokażę", 2.7, 3.0),
        ("wam", 3.0, 3.3),
        ("kolory", 3.3, 3.6),
        ("w", 3.6, 3.7),
        ("projektach", 3.7, 4.0),
        ("Pierwsza", 4.6, 5.0),
        ("zasada", 5.0, 5.5),
        ("to", 5.5, 5.7),
        ("kontrast", 5.7, 6.5),
    ]
    items = rc.phrases(words)
    assert [p.text for p in items][0] == "Dziś pokażę wam"
    assert rc.find_retakes(items) == [0]
    restart = [
        ("Dziś", 0.5, 0.8),
        ("pokażę", 0.8, 1.2),
        ("wam", 1.2, 1.5),
        ("Dziś", 1.9, 2.2),
        ("pokażę", 2.2, 2.5),
    ]
    assert rc.find_restarts(restart) == [(0, 3)]
    assert rc.find_restarts(restart[:3]) == []
    tokens, events = rc.script_tokens(SCRIPT)
    assert [e.kind for e in events] == ["section", "screen", "section"]  # "Źródła" left out
    clips = [(2.3, 7.0)]
    shots = rc.place_events(events, tokens, words, clips)
    assert not any(s.approx for s in shots)
    assert shots[0].t == pytest.approx(0.1, abs=0.05)  # "Dziś" of the kept take at 2.4 s
    assert shots[2].t == pytest.approx(4.6 - 2.3, abs=0.05)  # "Pierwsza"
    assert rc.keep_segments([(1.0, 2.0), (2.3, 3.0), (5.0, 6.0)], 8.0, 0.5, 0.1) == [(0.9, 3.1), (4.9, 6.1)]
    assert rc.to_timeline([(1.0, 2.0), (4.0, 5.0)], 4.5) == pytest.approx(1.5)


def test_xmeml_structure(tmp_path: Path) -> None:
    src = tmp_path / "zażółć nagranie.mp4"
    xml = xmeml.build(
        name="Test",
        source=src,
        duration_s=10,
        width=1920,
        height=1080,
        fps=29.97,
        sample_rate=48000,
        audio_channels=2,
        has_video=True,
        clips=[xmeml.Clip(1.0, 2.0), xmeml.Clip(3.0, 5.0)],
        markers=[xmeml.Marker(1.5, "Wstęp", "Sekcja")],
    )
    root = ET.fromstring(xml)
    seq = root.find("sequence")
    assert seq is not None and seq.findtext("rate/ntsc") == "TRUE" and seq.findtext("rate/timebase") == "30"
    assert seq.findtext("duration") == str(round(1 * 29.97) + round(5 * 29.97) - round(3 * 29.97))
    video = seq.findall("media/video/track/clipitem")
    audio_tracks = seq.findall("media/audio/track")
    assert len(video) == 2 and len(audio_tracks) == 2
    assert video[1].findtext("start") == video[0].findtext("end")
    url = video[0].findtext("file/pathurl") or ""
    assert url.startswith("file://localhost/") and "%20" in url and "%C5%BC" in url
    assert seq.findtext("marker/name") == "Wstęp"


async def test_rough_cut_api(
    client: TestClient, profile_id: int, talk: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Session(get_engine()) as s:
        script = Script(profile_id=profile_id, title="Kolory", draft_md=SCRIPT)
        s.add(script)
        s.commit()
        sid = script.id

    # without speech recognition: only silence goes, markers are approximate
    monkeypatch.setattr(asr, "ready", lambda: None)
    assert client.get("/api/roughcuts/defaults").json()["asr"] is False
    body = {"source_path": str(talk), "script_id": sid, "max_pause_s": 0.35}
    job = wait_job(client, client.post("/api/roughcuts", json=body).json()["id"])
    assert job["status"] == "done", job
    cut = client.get("/api/roughcuts").json()[0]
    stats = cut["result"]["stats"]
    assert stats["asr"] is False and stats["clips"] == 3  # the 0.4 s and 0.6 s pauses are cut
    assert stats["timeline_s"] < stats["source_s"]
    assert all(s["approx"] for s in cut["result"]["shots"] if s["kind"] != "pace")
    xml = client.get(f"/api/roughcuts/{cut['id']}/xml")
    assert xml.status_code == 200 and b"<xmeml" in xml.content
    assert "kolory-montaz.xml" in xml.headers["content-disposition"]
    shot_list = client.get(f"/api/roughcuts/{cut['id']}/shotlist").text
    assert "| Czas | Rodzaj |" in shot_list and "paleta trzech kolorów" in shot_list

    # with speech recognition (stand-in words): the first take is dropped, markers placed exactly
    words = [
        ("Dziś", 0.5, 0.8),
        ("pokażę", 0.8, 1.2),
        ("wam", 1.2, 1.9),
        ("Dziś", 2.4, 2.8),
        ("pokażę", 2.8, 3.2),
        ("wam", 3.2, 3.5),
        ("kolory", 3.5, 3.9),
        ("Pierwsza", 4.6, 5.2),
        ("zasada", 5.2, 5.9),
        ("to", 5.9, 6.2),
        ("kontrast", 6.2, 6.9),
    ]
    monkeypatch.setattr(asr, "ready", lambda: "small")
    monkeypatch.setattr(asr, "transcribe_words", lambda path, name, lang, keep_going: words)
    job = wait_job(
        client, client.post("/api/roughcuts", json={"source_path": str(talk), "script_id": sid}).json()["id"]
    )
    assert job["status"] == "done", job
    cut2 = client.get("/api/roughcuts").json()[0]
    assert cut2["id"] != cut["id"]
    assert cut2["result"]["stats"]["retakes"] == 1
    assert cut2["result"]["retakes"][0]["text"] == "Dziś pokażę wam"
    first_clip = cut2["result"]["clips"][0]
    assert first_clip[0] > 2.0  # the restarted sentence is the start of the edit
    exact = [s for s in cut2["result"]["shots"] if s["kind"] == "section"]
    assert exact and not exact[0]["approx"]

    # errors and deleting
    bad = client.post("/api/roughcuts", json={"source_path": str(talk.with_name("brak.mp4"))})
    assert bad.status_code == 422
    assert (
        client.post("/api/roughcuts", json={"source_path": str(talk.with_suffix(".txt"))}).status_code == 422
    )
    xml_path = Path(cut["xml_path"])
    assert xml_path.is_file()  # noqa: ASYNC240
    assert client.delete(f"/api/roughcuts/{cut['id']}").json() == {"ok": True}
    assert not xml_path.exists()  # noqa: ASYNC240
    with Session(get_engine()) as s:
        assert s.get(RoughCut, cut["id"]) is None


async def test_rough_cut_without_audio_fails(client: TestClient, profile_id: int, tmp_path: Path) -> None:
    import av
    import numpy as np

    path = tmp_path / "cisza.mp4"
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt = 64, 36, "yuv420p"
        for _ in range(10):
            frame = av.VideoFrame.from_ndarray(np.zeros((36, 64, 3), dtype=np.uint8), format="rgb24")
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    job = wait_job(client, client.post("/api/roughcuts", json={"source_path": str(path)}).json()["id"])
    assert job["status"] == "failed" and "dźwięku" in job["error"]
    assert client.get("/api/roughcuts").json()[0]["status"] == "failed"


def test_premiere_panel_package(client: TestClient) -> None:
    res = client.get("/api/premiere/panel")
    assert res.status_code == 200
    with zipfile.ZipFile(io.BytesIO(res.content)) as z:
        names = z.namelist()
        manifest = json.loads(z.read("manifest.json"))
    assert {"index.html", "index.js", "icons/panel.png"} <= set(names)
    assert manifest["host"]["app"] == "premierepro"
    assert "http://127.0.0.1:8765" in manifest["requiredPermissions"]["network"]["domains"]


RELEASE = {
    "tag_name": "v0.2.0",
    "body": "Nowości",
    "html_url": "https://github.com/Oui42/YTCreator/releases/tag/v0.2.0",
    "published_at": "2026-12-20T10:00:00Z",
    "assets": [
        {"name": "notes.txt", "size": 3, "browser_download_url": "https://github.com/x/notes.txt"},
        {
            "name": "YTCreator-0.2.0-setup.exe",
            "size": 11,
            "browser_download_url": "https://github.com/Oui42/YTCreator/releases/download/v0.2.0/YTCreator-0.2.0-setup.exe",
        },
    ],
}


def test_app_update_check_and_download(client: TestClient) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.github.com":
            return httpx.Response(200, json=RELEASE)
        return httpx.Response(200, content=b"MZinstaller")

    http = httpx.Client(transport=httpx.MockTransport(handler))
    status = app_update.check(http)
    assert (
        status["newer"]
        and status["latest"] == "0.2.0"
        and status["asset_name"] == "YTCreator-0.2.0-setup.exe"
    )
    assert not status["downloaded"]
    seen: list[float] = []
    path = app_update.download(seen.append, http)
    assert path.read_bytes() == b"MZinstaller" and seen[-1] == 1.0
    assert app_update.status()["downloaded"]
    assert client.get("/api/app-update").json()["can_install"] is False  # tests run from source code
    assert client.post("/api/app-update/install").status_code == 409


def test_app_update_rejects_foreign_hosts_and_old_versions() -> None:
    asset = {
        "name": "YTCreator-0.2.0-setup.exe",
        "size": 11,
        "browser_download_url": "https://evil.example/x.exe",
    }
    evil = {**RELEASE, "assets": [asset]}
    assert app_update.parse_release(evil)["asset_url"] is None
    assert not app_update.is_newer("0.1.0", "0.1.0") and app_update.is_newer("0.10.0", "0.9.9")


async def test_profile_delete_removes_stage5_files(
    client: TestClient, profile_id: int, tmp_path: Path
) -> None:
    xml = tmp_path / "x.xml"
    xml.write_text("<xmeml/>", encoding="utf-8")
    with Session(get_engine()) as s:
        s.add(RoughCut(profile_id=profile_id, source_path="a.mp4", xml_path=str(xml), status="done"))
        s.commit()
    from app.services.profiles import delete_profile

    with Session(get_engine()) as s:
        delete_profile(s, profile_id)
    assert not xml.exists()
