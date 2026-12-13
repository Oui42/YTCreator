"""Stage 6: shot types, b-roll plan, graphics, page captures, own files, V2 track for Premiere."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import Session

from app.agents import broll, editing_style
from app.db.models import ChannelProfile, OwnVideo, RoughCut, Script
from app.db.session import get_engine
from app.llm.profiles import OPTIONAL_ROLES, PROFILES, Role
from app.services import graphics, screenshots, shot_types, xmeml
from app.services import video_sources as vs
from tests.media_fixtures import make_talk_clip
from tests.test_pipeline import wait_job

SCRIPT = """# Mniej kolorów

## Haczyk — warianty
1. Wariant pierwszy, którego nikt nie nagrał.
2. Wariant drugi, też nie.

## 1. Wstęp _(~40 s)_
Marki takie jak Nike używają trzech kolorów [1]. To świadoma decyzja.

> [EKRAN] Zdjęcie znaku drogowego z dwoma kolorami.

Znaki drogowe są czytelne z daleka. Dlatego mają mało barw.

## 2. Typografia
Kontrast to podstawa czytelności tekstu [2]. Duży tekst na małym tle przyciąga wzrok.
Projekt z dziesięcioma kolorami traci hierarchię. Wybierz jeden kolor główny i jeden akcent.
Na koniec sprawdź projekt na telefonie i w słońcu. To wszystko na dziś.

## Źródła
1. [Brand colours study](https://example.com/brands)
2. [Contrast — a video](https://www.youtube.com/watch?v=abcdefghijk)
"""

VISUAL = {
    "method": "vision",
    "shares": {"talking_head": 0.3, "screen_program": 0.1, "web_page": 0.2, "graphic": 0.3, "photo": 0.1},
    "head_run_s": 6.0,
    "broll_len_s": 2.5,
    "broll_run_s": 7.5,
    "hook_head_share": 0.3,
}


# ---------------- vision role, shot types ----------------


def test_vision_role_is_optional_and_reuses_gemma() -> None:
    assert Role.VISION in OPTIONAL_ROLES
    for p in PROFILES:
        assert p.models[Role.VISION].startswith("gemma3")
        if p.models[Role.WRITER].startswith("gemma3"):  # nothing extra to download
            assert p.models[Role.VISION] == p.models[Role.WRITER]


def test_shot_rules_and_aggregate() -> None:
    white_page = np.full((90, 160, 3), 250, dtype=np.uint8)
    white_page[10:80:6, 20:140] = 30  # lines of text
    assert shot_types.rules_kind(white_page) == "web_page"
    flat = np.zeros((90, 160, 3), dtype=np.uint8)
    flat[:, :80] = (200, 30, 30)
    flat[:, 80:] = (30, 30, 200)
    assert shot_types.rules_kind(flat) == "graphic"

    def shot(a: float, b: float, kind: str) -> shot_types.Shot:
        s = shot_types.Shot(a, b)
        s.kind = kind
        return s

    video = [
        shot(0, 10, "talking_head"),
        shot(10, 13, "graphic"),
        shot(13, 16, "web_page"),
        shot(16, 26, "talking_head"),
        shot(26, 28, "graphic"),
    ]
    v = shot_types.aggregate([video], "vision", "gemma3:12b")
    assert v["shares"]["talking_head"] == pytest.approx(20 / 28, abs=0.01)
    assert v["head_run_s"] == 10.0
    assert v["broll_run_s"] == pytest.approx(4.0)  # runs of 6 s and 2 s
    assert v["sequences"][0][:3] == ["talking_head", "graphic", "web_page"]
    assert "gadająca głowa" in v["description"]


async def test_editing_style_stores_visual_style(
    client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clip = tmp_path / "film.mkv"
    make_talk_clip(clip, [2.0, 3.0, 2.0, 3.0], [(0.5, 9.5)])
    with Session(get_engine()) as s:
        p = ChannelProfile(name="Kanał", status="active", niche="grafika", language="pl")
        s.add(p)
        s.commit()
        assert p.id is not None
        s.add(OwnVideo(profile_id=p.id, youtube_id="abc", title="Film", duration_s=600))
        s.commit()
    monkeypatch.setattr(editing_style, "fetch", lambda vid, folder: (clip, clip))

    async def no_vision() -> None:
        return None

    monkeypatch.setattr(editing_style, "vision_model", no_vision)
    job = wait_job(client, client.post("/api/profile/editing").json()["id"])
    assert job["status"] == "done", job
    style = client.get("/api/profile").json()["profile"]["editing_style"]
    assert style["visual"]["method"] == "rules"
    assert style["visual"]["shots"] == 4
    assert len(style["videos"][0]["shots"]) == 4
    assert "przybliżony" in style["visual"]["description"]


# ---------------- script, timing, slots ----------------


def test_script_sentences_and_sources() -> None:
    tokens, sents = broll.script_sentences(SCRIPT, skip_variants=True)
    assert not any("Wariant" in s.text for s in sents)
    assert sents[0].section == "1. Wstęp"
    assert sents[0].citations == [1]
    road = next(s for s in sents if s.text.startswith("Znaki"))
    assert road.cue.startswith("EKRAN: Zdjęcie znaku")
    with_variants, _ = broll.script_sentences(SCRIPT)
    assert len(with_variants) > len(tokens)
    sources = broll.parse_sources(SCRIPT)
    assert [m["n"] for m in sources] == [1, 2]
    assert broll.is_video_page(sources[1]["url"]) and not broll.is_video_page(sources[0]["url"])


def test_time_sentences_from_words_and_by_position() -> None:
    tokens, sents = broll.script_sentences(SCRIPT, skip_variants=True)
    words: list[list[Any]] = []
    t = 1.0
    for tok in tokens:
        words.append([tok, t, t + 0.3])
        t += 0.4
    broll.time_sentences(tokens, sents, words, t)
    assert sents[0].t0 == pytest.approx(1.0) and not sents[0].approx
    assert all(a.t1 <= b.t0 + 1e-6 for a, b in zip(sents, sents[1:], strict=False))
    _, approx = broll.script_sentences(SCRIPT, skip_variants=True)
    broll.time_sentences(tokens, approx, [], 60.0)
    assert all(s.approx for s in approx) and approx[-1].t1 == pytest.approx(60.0)


def test_slots_follow_the_channel_rhythm() -> None:
    tokens, sents = broll.script_sentences(SCRIPT, skip_variants=True)
    broll.time_sentences(tokens, sents, [], 90.0)
    r = broll.rhythm(VISUAL, has_sources=True, generator=False)
    assert r.run_s == 7.5 and r.broll_s == 2.5
    assert r.shares["photo"] < 0.1  # no image generator: most photos become graphics or pages
    slots = broll.place_slots(sents, 90.0, r)
    assert slots and slots[0].t0 >= r.hook_head_s - 1.5
    assert all(a.t1 <= b.t0 + 1e-6 for a, b in zip(slots, slots[1:], strict=False))  # no overlaps
    assert all(broll.MIN_BROLL_S <= s.t1 - s.t0 <= broll.MAX_RECORDING_S for s in slots)
    cue = next(s for s in slots if s.cue)
    assert cue.text.startswith("Znaki")
    broll.assign_kinds(slots, r, has_sources=True)
    assert cue.kinds[0] == "photo"  # the cue asks for a photo
    kinds = [s.kinds[0] for s in slots]
    assert not any(a == b == c for a, b, c in zip(kinds, kinds[1:], kinds[2:], strict=False))
    cited = next(s for s in slots if 1 in s.citations and not s.cue)
    assert cited.kinds[0] == "web_page"


def test_rhythm_without_style_or_sources() -> None:
    r = broll.rhythm(None, has_sources=False, generator=True)
    assert r.shares["web_page"] == 0 and not r.from_style
    assert r.run_s == r.broll_s == broll.DEFAULT_BROLL_S


def test_items_never_show_made_up_numbers() -> None:
    sl = broll.Slot(
        1, 10.0, 13.0, "Projekt z dziesięcioma kolorami traci hierarchię.", "Typografia", kinds=["graphic"]
    )
    chart = broll.FillIn(
        slot=1,
        kind="graphic",
        graphic=broll.GraphicIn(kind="bar_chart", title="Kolory", bars=[broll.BarIn(label="A", value="42")]),
    )
    item = broll.finish_item(sl, chart, {}, "violet")
    assert item["graphic"]["kind"] == "quote"  # 42 was never said → no chart
    steps = broll.FillIn(
        slot=1, kind="graphic", graphic=broll.GraphicIn(kind="steps", items=["Wybierz 3 kolory"])
    )
    item = broll.finish_item(sl, steps, {}, "violet")
    assert item["graphic"]["kind"] == "steps" and item["verify"] is True
    said = broll.Slot(2, 0, 3, "Użyj trzech kolorów.", "", kinds=["graphic"])
    item = broll.finish_item(said, steps, {}, "violet")
    assert item["verify"] is False  # "trzech" = 3


def test_web_page_needs_a_capturable_source() -> None:
    sl = broll.Slot(1, 0, 3, "Kontrast to podstawa.", "T", citations=[2], kinds=["web_page", "graphic"])
    fill = broll.FillIn(slot=1, kind="web_page", source=2, highlight="contrast")
    item = broll.finish_item(sl, fill, {1: {"n": 1, "title": "x", "url": "https://example.com"}}, "violet")
    assert item["kind"] == "graphic"  # source 2 is a video → not captured
    sl.citations = [1]
    item = broll.finish_item(sl, fill, {1: {"n": 1, "title": "x", "url": "https://example.com"}}, "violet")
    assert item["kind"] == "web_page" and item["source"]["n"] == 1


def test_video_links_and_moments() -> None:
    assert vs.youtube_id("https://youtu.be/abcdefghijk?t=3") == "abcdefghijk"
    assert vs.youtube_id("https://m.youtube.com/watch?v=abcdefghijk&list=x") == "abcdefghijk"
    assert vs.youtube_id("https://www.youtube.com/shorts/abcdefghijk") == "abcdefghijk"
    assert vs.youtube_id("https://example.com/watch?v=abcdefghijk") is None
    assert vs.short_link("https://www.youtube.com/watch?v=abcdefghijk", 75.4) == "youtu.be/abcdefghijk?t=75"
    v = vs.VideoInfo(
        url="https://www.youtube.com/watch?v=abcdefghijk",
        id="abcdefghijk",
        channel="Kanał",
        duration=300,
        chapters=[
            {"start": 0, "end": 100, "title": "Wstęp"},
            {"start": 100, "end": 300, "title": "Kontrast"},
        ],
        heatmap=[{"start": 5, "end": 8, "value": 1.0}, {"start": 200, "end": 203, "value": 0.9}],
    )
    assert vs.pick_moment(v, 4) == 199.0  # the most replayed part after the intro (5 s is too early)
    assert vs.pick_moment(v, 4, taken=[199.0]) != 199.0  # another clip of this video shows another moment
    assert 15 <= vs.pick_moment(v, 4, chapter=0) <= 96  # inside the chosen chapter
    assert vs.label(v) == "Kanał · youtu.be/abcdefghijk"
    taken: list[float] = []
    for _ in range(vs.max_uses(v)):  # a full chapter sends the next clip elsewhere in the video
        taken.append(vs.pick_moment(v, 4, chapter=0, taken=taken))
    assert len(set(taken)) == len(taken) == 5
    slots = [
        broll.Slot(i, i * 5, i * 5 + 4, "x", "T", citations=[2], kinds=["video", "graphic"]) for i in range(8)
    ]
    items = broll.finish_items(slots, {}, {}, "violet", {2: v})
    assert [it["kind"] for it in items].count("video") == vs.max_uses(v) == 5


VIDEO = vs.VideoInfo(
    url="https://www.youtube.com/watch?v=abcdefghijk", id="abcdefghijk", title="Contrast", channel="Kanał",
    duration=20.0, heatmap=[{"start": 9.0, "end": 10.0, "value": 1.0}],
)  # fmt: skip


def test_source_video_items() -> None:
    sl = broll.Slot(1, 0, 4, "Kontrast to podstawa.", "T", citations=[2], kinds=["video", "graphic"])
    item = broll.finish_item(sl, None, {}, "violet", {2: VIDEO})
    assert item["kind"] == "video" and item["mode"] == "clip" and item["source"]["n"] == 2
    short = broll.Slot(2, 0, 2, "Kontrast.", "T", citations=[2], kinds=["video"])
    assert broll.finish_item(short, None, {}, "violet", {2: VIDEO})["mode"] == "frame"
    as_graphic = broll.finish_item(
        broll.Slot(3, 0, 3, "Kontrast.", "T", citations=[2], kinds=["graphic"]),
        None,
        {},
        "violet",
        {2: VIDEO},
    )
    assert as_graphic["graphic"]["source"] == "Kanał · youtu.be/abcdefghijk"  # a quote still links the video
    no_video = broll.finish_item(sl, None, {}, "violet", {})
    assert no_video["kind"] == "graphic"
    r = broll.rhythm(VISUAL, has_sources=True, generator=True, has_videos=True)
    assert r.shares["video"] > 0 and r.shares["web_page"] > 0
    slots = [broll.Slot(i, i * 5, i * 5 + 3, "x", "T", citations=[2]) for i in range(1, 4)]
    broll.assign_kinds(slots, r, True, frozenset({2}))
    assert slots[0].kinds[0] == "video"


async def test_make_video_clip_and_frame(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "videos" / "abcdefghijk.mkv"
    source.parent.mkdir()
    make_talk_clip(source, [20.0], [(0.5, 19.0)])
    monkeypatch.setattr(vs, "download", lambda url, vid, folder: source)
    sl = broll.Slot(1, 2, 6, "Kontrast to podstawa.", "T", citations=[2], kinds=["video"])
    item = broll.finish_item(sl, None, {}, "violet", {2: VIDEO})
    await broll.make_file(item, tmp_path, videos={2: VIDEO}, videos_dir=source.parent, taken={})
    assert item["status"] == "ready" and item["file"] == str(source) and item["at"] == 8.0
    assert item["link"] == "https://youtu.be/abcdefghijk?t=8"
    preview = Image.open(item["preview"])
    assert preview.size == (1920, 1080)
    overlays = broll.overlays_for([item])
    assert [(o.still, o.layer) for o in overlays] == [(True, 3), (False, 2)]  # link bar above the clip
    assert overlays[1].src_in == 8.0
    frame_item = {**item, "mode": "frame", "at": 3.0}
    await broll.make_file(frame_item, tmp_path, videos={2: VIDEO}, videos_dir=source.parent, taken={})
    assert frame_item["file"].endswith(".png") and "bar" not in frame_item
    assert [o.layer for o in broll.overlays_for([frame_item])] == [2]  # the link is drawn on the frame
    shared: dict[str, list[float]] = {}  # starts empty: every item must see the moments taken before it
    pair = [broll.finish_item(sl, None, {}, "violet", {2: VIDEO}) for _ in range(2)]
    for it in pair:
        await broll.make_file(it, tmp_path, videos={2: VIDEO}, videos_dir=source.parent, taken=shared)
    assert pair[0]["at"] != pair[1]["at"] and len(shared["abcdefghijk"]) == 2
    text = broll.description_sources({"items": [item]})
    assert text == "Kanał — Contrast: https://youtu.be/abcdefghijk"


# ---------------- files ----------------


@pytest.mark.parametrize("kind", sorted(graphics.GRAPHIC_KINDS))
def test_graphics_render(kind: str) -> None:
    spec = {
        "kind": kind,
        "title": "Tytuł",
        "value": "3",
        "label": "kolory",
        "left": "A",
        "right": "B",
        "left_points": ["jeden"],
        "right_points": ["dwa"],
        "items": ["krok"],
        "bars": [{"label": "x", "value": "2,5"}],
        "events": [{"date": "2024", "text": "coś"}],
        "text": "Cytat",
        "source": "example.com",
    }
    img = graphics.render(spec)
    assert img.size == (1920, 1080) and img.mode == "RGBA"
    corner = img.getpixel((5, 5))
    assert isinstance(corner, tuple)
    if kind in graphics.OVERLAY_KINDS:
        assert corner[3] == 0  # transparent over the recording
    else:
        assert corner[3] == 255


def test_page_composition_adds_source_bar() -> None:
    page = Image.new("RGB", (1920, 1080), "white")
    cap = screenshots.Capture(True, page, True, (400.0, 300.0, 900.0, 120.0), title="Artykuł")
    out = screenshots.compose(cap, "https://www.example.com/a")
    assert out.size == (1920, 1080)
    assert out.getpixel((60, 1080 - 60))[:3] != (255, 255, 255)  # the bar in the bottom-left corner
    assert screenshots.site_label("https://www.example.com/a", "Artykuł") == "example.com — Artykuł"


def test_xmeml_overlay_track(tmp_path: Path) -> None:
    png = tmp_path / "01_graphic.png"
    Image.new("RGB", (1920, 1080)).save(png)
    xml = xmeml.build(
        name="t",
        source=tmp_path / "src.mkv",
        duration_s=20,
        width=3840,
        height=2160,
        fps=25,
        sample_rate=48000,
        audio_channels=1,
        has_video=True,
        clips=[xmeml.Clip(0, 10)],
        markers=[],
        overlays=[xmeml.Overlay(png, 2, 4), xmeml.Overlay(png, 3, 6)],  # second one starts after the first
    )
    root = ET.fromstring(xml.split(b"\n", 2)[2])
    tracks = root.findall("./sequence/media/video/track")
    assert len(tracks) == 2
    items = tracks[1].findall("clipitem")
    layered = xmeml.build(
        name="t", source=tmp_path / "src.mkv", duration_s=20, width=1920, height=1080, fps=25,
        sample_rate=48000, audio_channels=1, has_video=True, clips=[xmeml.Clip(0, 10)], markers=[],
        overlays=[xmeml.Overlay(png, 2, 4), xmeml.Overlay(png, 2, 4, zoom=None, layer=3)],
    )  # fmt: skip
    assert len(ET.fromstring(layered.split(b"\n", 2)[2]).findall("./sequence/media/video/track")) == 3
    assert [(i.findtext("start"), i.findtext("end")) for i in items] == [("50", "100"), ("100", "150")]
    assert items[0].findtext("stillframe") == "TRUE"
    values = [kf.findtext("value") for kf in items[0].iter("keyframe")]
    assert values == ["200.0", "212.0"]  # 1080p picture fills a 4K sequence, then zooms in 6%
    assert items[1].find("file/pathurl") is None  # the same file is defined once


def test_match_own_files(tmp_path: Path) -> None:
    rec = tmp_path / "moje nagranie.mkv"
    make_talk_clip(rec, [2.0], [(0.2, 1.8)])
    Image.new("RGB", (100, 100)).save(tmp_path / "przebitka-02 znak.png")
    items = [
        {"n": 1, "kind": "screen_program", "status": "todo", "t0": 5.0, "t1": 10.0},
        {"n": 2, "kind": "photo", "status": "todo", "t0": 12.0, "t1": 14.0},
        {"n": 3, "kind": "graphic", "status": "ready", "t0": 20.0, "t1": 22.0, "file": "x.png"},
    ]
    got = broll.match_files(items, tmp_path)
    assert got == [1, 2]
    assert items[0]["file"].endswith("moje nagranie.mkv") and items[0]["t1"] == pytest.approx(7.0, abs=0.1)
    assert items[1]["file"].endswith("znak.png") and items[1]["status"] == "ready"
    overlays = broll.overlays_for(items)
    assert [o.still for o in overlays] == [False, True]  # x.png does not exist → skipped
    assert "Wszystkie" in broll.todo_markdown({"items": items[:2]}, "Film")


# ---------------- the whole job through the API ----------------


async def test_broll_job(client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    clip = tmp_path / "nagranie.mkv"
    make_talk_clip(clip, [30.0, 30.0], [(t, t + 2.6) for t in np.arange(0.5, 59, 3.0)])
    with Session(get_engine()) as s:
        p = ChannelProfile(
            name="Kanał",
            status="active",
            niche="grafika",
            language="pl",
            editing_style={"visual": VISUAL, "videos": []},
        )
        s.add(p)
        s.commit()
        assert p.id is not None
        script = Script(profile_id=p.id, title="Mniej kolorów", draft_md=SCRIPT)
        s.add(script)
        s.commit()
        assert script.id is not None
        cut = RoughCut(
            profile_id=p.id,
            script_id=script.id,
            source_path=str(clip),
            status="done",
            media={
                "duration": 60.0,
                "width": 160,
                "height": 90,
                "fps": 10,
                "sample_rate": 48000,
                "channels": 1,
            },
            result={"clips": [[0.0, 60.0]], "shots": [], "stats": {"timeline_s": 60.0}},
        )
        s.add(cut)
        s.commit()
        cut_id = cut.id
    assert cut_id is not None
    calls: list[str] = []

    async def fake_chat_json(role: Any, prompt: Any, schema: Any, **_: Any) -> tuple[Any, str]:
        calls.append(prompt.user)
        slots = [int(x) for x in __import__("re").findall(r"### Miejsce (\d+)", prompt.user)]
        items = [
            {
                "slot": n,
                "kind": "video" if n % 2 else "graphic",
                "source": 2,
                "graphic": {"kind": "section_card", "title": f"P{n}"},
            }
            for n in slots
        ]
        return schema.model_validate({"items": items}), "fake"

    async def fake_capture(url: str, highlight: str = "") -> screenshots.Capture:
        return screenshots.Capture(True, Image.new("RGB", (1920, 1080), "white"), False, title="Strona")

    monkeypatch.setattr(broll, "chat_json", fake_chat_json)
    monkeypatch.setattr(screenshots, "capture", fake_capture)
    monkeypatch.setattr(screenshots, "available", lambda: True)
    source = tmp_path / "zrodlo.mkv"
    make_talk_clip(source, [20.0], [(0.5, 19.0)])
    monkeypatch.setattr(vs, "info", lambda url: VIDEO)
    monkeypatch.setattr(vs, "download", lambda url, vid, folder: source)

    job = wait_job(client, client.post(f"/api/roughcuts/{cut_id}/broll").json()["id"])
    assert job["status"] == "done", job
    assert "youtube.com" in calls[0] and "można pokazać jego fragment" in calls[0]
    data = client.get(f"/api/roughcuts/{cut_id}").json()
    plan = data["broll"]
    assert plan["status"] == "done" and plan["stats"]["items"] == len(plan["items"]) >= 4
    kinds = {it["kind"] for it in plan["items"]}
    assert "graphic" in kinds
    ready = next(it for it in plan["items"] if it["status"] == "ready")
    img = client.get(f"/api/roughcuts/{cut_id}/broll/{ready['n']}/image")
    assert img.status_code == 200 and img.headers["content-type"] == "image/jpeg"
    xml = client.get(f"/api/roughcuts/{cut_id}/xml").content
    assert xml.count(b"clipitem-broll-") == plan["stats"]["ready"]
    video = next(it for it in plan["items"] if it["kind"] == "video")
    assert video["status"] == "ready" and "youtu.be/abcdefghijk" in plan["description"]
    if video["mode"] == "clip":
        assert b"clipitem-broll3-" in xml  # the link bar above the clip
    img = client.get(f"/api/roughcuts/{cut_id}/broll/{video['n']}/image")
    assert img.status_code == 200  # a clip shows its frame
    job = wait_job(
        client,
        client.post(
            f"/api/roughcuts/{cut_id}/broll/{video['n']}/redo", json={"at": 5, "mode": "frame"}
        ).json()["id"],
    )
    assert job["status"] == "done", job
    moved = next(
        it for it in client.get(f"/api/roughcuts/{cut_id}").json()["broll"]["items"] if it["n"] == video["n"]
    )
    assert moved["at"] == 5 and moved["mode"] == "frame" and moved["file"].endswith(".png")
    assert b"Przebitka 1" in xml  # source markers

    # one item again, as a chosen kind
    first = plan["items"][0]["n"]
    job = wait_job(
        client,
        client.post(f"/api/roughcuts/{cut_id}/broll/{first}/redo", json={"kind": "web_page"}).json()["id"],
    )
    assert job["status"] == "done", job
    redone = client.get(f"/api/roughcuts/{cut_id}").json()["broll"]["items"][0]
    assert redone["kind"] == "web_page" and redone["source"]["n"] == 1

    # remove one, todo list, own files
    left = client.delete(f"/api/roughcuts/{cut_id}/broll/{first}").json()["broll"]["items"]
    assert first not in [it["n"] for it in left]
    todo = client.get(f"/api/roughcuts/{cut_id}/broll/todo")
    assert todo.status_code == 200 and "Przebitki do zrobienia" in todo.text
    assert (
        client.post(
            f"/api/roughcuts/{cut_id}/broll/files", json={"folder": str(tmp_path / "nie ma")}
        ).status_code
        == 422
    )

    # deleting the cut removes its b-roll files
    folder = broll.broll_dir(cut_id)
    assert any(folder.rglob("*.png"))
    assert client.delete(f"/api/roughcuts/{cut_id}").json() == {"ok": True}
    assert not folder.exists()
