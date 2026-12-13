"""Stage 5: title patterns and suggestions, thumbnails (render, edit, photo, frame), image generator."""

from __future__ import annotations

import base64
import io
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlmodel import Session

from app.agents import thumbnails, titles
from app.db.models import ChannelProfile, Script
from app.db.session import get_engine
from tests.test_pipeline import wait_job

SCRIPT_MD = """# Mniej kolorów, więcej siły

## Propozycje tytułu
- Stary tytuł

## Wstęp
Dziś o tym, dlaczego ograniczona paleta działa lepiej.

> [EKRAN] przykład plakatu

## Część główna
Trzy zasady doboru kolorów.

## Źródła
1. [Artykuł](https://example.com)
"""


@pytest.fixture
def script_id(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> int:
    with Session(get_engine()) as s:
        p = ChannelProfile(name="Kanał", status="active", niche="grafika komputerowa", language="pl")
        s.add(p)
        s.commit()
        script = Script(profile_id=p.id, title="Mniej kolorów", draft_md=SCRIPT_MD)  # type: ignore[arg-type]
        s.add(script)
        s.commit()
        assert script.id is not None
        sid = script.id

    async def fake_chat_json(role: Any, prompt: Any, schema: Any, **_: Any) -> tuple[Any, str]:
        if schema.__name__ == "TitleList":
            assert (
                "Mniej kolorów" in prompt.user and "Stary tytuł" not in prompt.user
            )  # planning sections left out
            data = {
                "titles": [
                    {
                        "title": "3 zasady kolorów, które zmienią Twoje projekty",
                        "pattern": "liczba",
                        "why": "konkret",
                    },
                    {
                        "title": "„Dlaczego mniej kolorów działa lepiej?”",
                        "pattern": "pytanie",
                        "why": "ciekawość",
                    },
                    {"title": "3 zasady kolorów, które zmienią Twoje projekty", "pattern": "dup", "why": ""},
                ]
            }
        elif schema.__name__ == "ConceptList":
            data = {
                "concepts": [
                    {
                        "headline": "Mniej kolorów",
                        "accent_word": "kolorów",
                        "layout": "text_left",
                        "palette": "violet",
                    },
                    {"headline": "3 zasady", "accent_word": "brak", "layout": "nowy", "palette": "zły"},
                    {
                        "headline": "Paleta = siła",
                        "subline": "typografia",
                        "layout": "center",
                        "palette": "fire",
                    },
                    {"headline": "Czwarty", "layout": "center", "palette": "fire"},
                ]
            }
        else:  # pragma: no cover
            raise AssertionError(schema.__name__)
        return schema.model_validate(data), "fake-llm"

    monkeypatch.setattr(titles, "chat_json", fake_chat_json)
    monkeypatch.setattr(thumbnails, "chat_json", fake_chat_json)
    return sid


def test_title_patterns() -> None:
    videos = [
        {
            "title": "5 Blender Tricks You Missed!",
            "url": "u1",
            "views": 900_000,
            "outlier": 12.0,
            "channel": "A",
        },
        {"title": "How to Model a Chair", "url": "u2", "views": 400_000, "outlier": 8.0, "channel": "B"},
        {"title": "【Blender 5.0】新機能！", "url": "u3", "views": 300_000, "outlier": 7.0, "channel": "C"},
    ] + [
        {"title": f"Plain title number {i}", "url": f"x{i}", "views": 1000, "outlier": 0.5, "channel": "D"}
        for i in range(7)
    ]
    pats = titles.compute_patterns(videos)
    assert pats.videos == 10 and pats.top_videos == 3
    keys = {p.key: p for p in pats.patterns}
    assert keys["exclaim"].share_top == pytest.approx(0.67, abs=0.01)  # "!" and the full-width "！"
    assert keys["brackets"].examples == ["【Blender 5.0】新機能！"]
    assert keys["number"].lift < keys["exclaim"].lift  # numbers are common in all titles here
    assert pats.top_titles[0]["title"].startswith("5 Blender")
    assert titles.compute_patterns([]).videos == 0


def test_title_suggestions(client: TestClient, script_id: int) -> None:
    assert client.get("/api/titles/patterns").json()["videos"] == 0
    job = wait_job(client, client.post(f"/api/scripts/{script_id}/titles").json()["id"])
    assert job["status"] == "done", job
    extras = client.get(f"/api/scripts/{script_id}").json()["script"]["extras"]
    got = [t["title"] for t in extras["titles"]]
    assert got == ["3 zasady kolorów, które zmienią Twoje projekty", "Dlaczego mniej kolorów działa lepiej?"]
    assert extras["titles"][0]["length"] == len(got[0])
    assert client.post("/api/scripts/99/titles").status_code == 404


def _image(r: Any) -> Image.Image:
    assert r.status_code == 200, r.text
    return Image.open(io.BytesIO(r.content))


def test_thumbnails_gradient_edit_and_download(client: TestClient, script_id: int) -> None:
    opts = client.get("/api/thumbnails/options").json()
    assert "text_left" in opts["layouts"] and "violet" in opts["palettes"] and opts["generator"] is False

    job = wait_job(client, client.post(f"/api/scripts/{script_id}/thumbnails", json={}).json()["id"])
    assert job["status"] == "done", job
    items = client.get(f"/api/scripts/{script_id}/thumbnails").json()
    assert [t["n"] for t in items] == [1, 2, 3]  # at most 3 concepts
    assert (
        items[1]["concept"]["layout"] == "text_left" and items[1]["concept"]["palette"] == "violet"
    )  # fixed
    assert items[1]["concept"]["accent_word"] == "zasady"  # accent must be a word of the headline

    tid = items[0]["id"]
    assert _image(client.get(f"/api/thumbnails/{tid}/image")).size == (640, 360)
    full = _image(client.get(f"/api/thumbnails/{tid}/image", params={"size": "full", "format": "jpg"}))
    assert full.size == (1920, 1080) and full.format == "JPEG"

    edited = client.put(f"/api/thumbnails/{tid}", json={"headline": "Nowy napis", "palette": "ocean"}).json()
    assert edited["concept"]["headline"] == "Nowy napis" and edited["version"] != items[0]["version"]
    assert client.put(f"/api/thumbnails/{tid}", json={"layout": "nope"}).status_code == 422

    # a second batch comes first in the list
    wait_job(client, client.post(f"/api/scripts/{script_id}/thumbnails", json={}).json()["id"])
    assert client.get(f"/api/scripts/{script_id}/thumbnails").json()[0]["batch"] == 2

    assert client.delete(f"/api/thumbnails/{tid}").json()["ok"] is True
    assert client.get(f"/api/thumbnails/{tid}/image").status_code == 404
    # the image generator is not installed
    r = client.post(f"/api/scripts/{script_id}/thumbnails", json={"background": {"kind": "generated"}})
    assert r.status_code == 409


def test_thumbnail_photo_and_frame(client: TestClient, script_id: int, tmp_path: Path) -> None:
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), "#336699").save(buf, "JPEG")
    up = client.post(
        "/api/thumbnails/upload",
        json={"filename": "a.jpg", "content_b64": base64.b64encode(buf.getvalue()).decode()},
    )
    assert up.status_code == 200
    bad = client.post(
        "/api/thumbnails/upload",
        json={"filename": "a.txt", "content_b64": base64.b64encode(b"hello").decode()},
    )
    assert bad.status_code == 422
    body = {"background": {"kind": "photo", "path": up.json()["path"]}}
    job = wait_job(client, client.post(f"/api/scripts/{script_id}/thumbnails", json=body).json()["id"])
    assert job["status"] == "done", job

    video = tmp_path / "clip.mp4"
    _make_video(video)
    frame = client.post("/api/thumbnails/frame", json={"path": str(video)}).json()
    assert frame["image"].startswith("data:image/jpeg;base64,") and 0 <= frame["time_s"] <= 2
    body = {"background": {"kind": "frame", "path": str(video), "time_s": 1.0}}
    job = wait_job(client, client.post(f"/api/scripts/{script_id}/thumbnails", json=body).json()["id"])
    assert job["status"] == "done", job
    newest = client.get(f"/api/scripts/{script_id}/thumbnails").json()[0]
    assert newest["background"]["kind"] == "frame"
    assert client.post("/api/thumbnails/frame", json={"path": str(tmp_path / "none.mp4")}).status_code == 422
    missing = {"background": {"kind": "photo", "path": str(tmp_path / "none.png")}}
    assert client.post(f"/api/scripts/{script_id}/thumbnails", json=missing).status_code == 422


def _make_video(path: Path, seconds: int = 2, fps: int = 10) -> None:
    import av
    import numpy as np

    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=fps)
        stream.width, stream.height, stream.pix_fmt = 320, 180, "yuv420p"
        for i in range(seconds * fps):
            arr = np.full((180, 320, 3), (i * 10) % 255, dtype=np.uint8)
            arr[40:140, 100:220] = (255, 200, 0)
            for packet in stream.encode(av.VideoFrame.from_ndarray(arr, format="rgb24")):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)


async def test_imagegen_worker_protocol(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The program talks to the add-on's worker through JSON lines; a stand-in worker uses this Python."""
    from app.services import imagegen

    fake = tmp_path / "worker.py"
    fake.write_text(
        textwrap.dedent(
            """
            import json, sys
            from pathlib import Path
            from PIL import Image
            job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
            print(json.dumps({"progress": 0.5}), flush=True)
            paths = []
            for i, _ in enumerate(job["prompts"]):
                p = Path(job["out_dir"]) / f"{job['name']}_{i + 1}.png"
                Image.new("RGB", (job["width"], job["height"]), "red").save(p)
                paths.append(str(p))
            print(json.dumps({"done": paths}), flush=True)
            """
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(imagegen, "python_exe", lambda: Path(sys.executable))
    monkeypatch.setattr(imagegen, "worker_script", lambda: fake)

    class FakeClient:
        async def unload_all(self) -> list[str]:
            return ["qwen3:14b"]

    monkeypatch.setattr("app.llm.service.client", lambda: FakeClient())

    class Ctx:
        cancelled = False
        progress_calls: list[float] = []

        def progress(self, fraction: float, message: str | None = None, force: bool = False) -> None:
            self.progress_calls.append(fraction)

        def check(self) -> None:
            pass

    ctx = Ctx()
    paths = await imagegen.generate(ctx, ["a red cube", "a blue sphere"], tmp_path / "out")  # type: ignore[arg-type]
    assert [p.name.endswith(f"_{i}.png") for i, p in enumerate(paths, 1)] == [True, True]
    assert Image.open(paths[0]).size == (1344, 768) and ctx.progress_calls
    assert not list((tmp_path / "out").glob("*.json"))  # the job file is cleaned up

    fake.write_text('import json; print(json.dumps({"error": "CUDA out of memory"}), flush=True)\n')
    with pytest.raises(RuntimeError, match="CUDA out of memory"):
        await imagegen.generate(ctx, ["x"], tmp_path / "out")  # type: ignore[arg-type]
