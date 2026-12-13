"""Stage 7: text for the voice-over, consent check, reference sample, voice-over → rough cut, avatar.

The add-on (PyTorch, Chatterbox, MuseTalk) is never run here: its workers are replaced by fakes that write
plain files, the speech recognition by a fake transcript.
"""

from __future__ import annotations

import wave
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.agents import voiceover
from app.db.models import ChannelProfile, RoughCut, Script, Voiceover
from app.db.session import get_engine
from app.services import ai_runtime as rt
from app.services import asr
from app.services import avatar as av
from app.services import speech_text as stx
from app.services import voice as vc
from tests.media_fixtures import make_talk_clip
from tests.test_pipeline import wait_job

SCRIPT = """# Mniej kolorów to więcej

> **Format:** Poradnik · **Długość:** ~5 min · **Forma:** pełny tekst

## Propozycje tytułu
- Tytuł, którego lektor nie czyta

## Haczyk — warianty
1. Czy wiesz, że mniej kolorów działa lepiej?
2. Drugi wariant, też nie czytany.

---

## 1. Wstęp _(~40 s)_

- Hej! Czy wiesz, że mniej kolorów działa lepiej? Dziś pokażę 3 przykłady [1].

> [EKRAN] Logo Nike i Apple.

- **Kluczowy przekaz:** AI w grafice to narzędzie, nie zastępstwo. Zobacz np. GPU za 2024 zł.

[1] "Cytat ze źródła, którego lektor nie czyta."

## 2. Podsumowanie
To wszystko na dziś. Do zobaczenia!

---

## Opis pod filmem

Opis, którego lektor nie czyta.

## Źródła
1. [Źródło](https://example.com)
"""


def write_wav(path: Path, seconds: float, sr: int = 24_000, tone: float = 220.0) -> Path:
    t = np.arange(int(seconds * sr)) / sr
    audio = 0.3 * np.sin(2 * np.pi * tone * t) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((audio * 32767).astype("<i2").tobytes())
    return path


# ---------------- text for the voice-over ----------------


def test_script_text_reads_only_what_is_said() -> None:
    parts = stx.script_text(SCRIPT)
    text = " ".join(p for _, p in parts)
    for skipped in (
        "Tytuł, którego",
        "Drugi wariant",
        "Cytat ze źródła",
        "Opis, którego",
        "Format:",
        "Logo Nike",
    ):
        assert skipped not in text
    assert "Kluczowy przekaz" not in text  # outline label
    assert text.count("Czy wiesz, że mniej kolorów") == 1  # the hook is already the first line of the intro
    assert parts[0][0] == "1. Wstęp"
    assert parts[-1] == ("2. Podsumowanie", "To wszystko na dziś. Do zobaczenia!")


def test_hook_variant_is_read_when_the_intro_does_not_start_with_it() -> None:
    md = "## Haczyk — warianty\n1. Pierwszy haczyk.\n2. Drugi.\n\n## Wstęp\nZupełnie inny początek."
    assert [p for _, p in stx.script_text(md)] == ["Pierwszy haczyk.", "Zupełnie inny początek."]


def test_chunks_spoken_form_and_pauses() -> None:
    items = stx.chunks(SCRIPT, stx.DEFAULT_LEXICON, pause_s=0.4, max_chars=80)
    assert all(len(c.text) <= 80 or "." not in c.text[:-1] for c in items)
    spoken = " ".join(c.spoken for c in items)
    assert "trzy przykłady" in spoken
    assert "dwa tysiące dwadzieścia cztery" in spoken
    assert "na przykład" in spoken
    assert "[1]" not in spoken
    assert "AI" not in spoken.split()  # pronounced per the lexicon
    assert items[-1].pause_after == stx.SECTION_PAUSE_S or items[-1].pause_after > 0
    # a longer pause at the end of a section than between sentences
    last_intro = max(c.n for c in items if c.section == "1. Wstęp")
    assert next(c for c in items if c.n == last_intro).pause_after >= 0.4


def test_srt_and_word_times() -> None:
    srt = stx.srt([(0.0, 2.5, "Krótkie zdanie."), (3.0, 9.0, "Bardzo długie zdanie " * 6)])
    assert srt.startswith("1\n00:00:00,000 --> 00:00:02,500\nKrótkie zdanie.")
    assert "00:00:03,000" in srt
    assert all(len(line) <= 42 for line in srt.splitlines())
    words = stx.word_times("Ala ma kota", 1.0, 2.0)
    assert [w[0] for w in words] == ["Ala", "ma", "kota"]
    assert words[0][1] == 1.0 and abs(words[-1][2] - 2.0) < 0.01


# ---------------- consent ----------------


def test_text_match_needs_the_code_words() -> None:
    phrase = vc.consent_phrase("Grafikomaniak")
    ratio, ok = vc.text_match(phrase["text"], phrase["text"].lower().replace(",", ""), phrase["code"])
    assert ratio > 0.9 and ok
    without_code = phrase["text"].split("Kod potwierdzenia")[0]
    ratio, ok = vc.text_match(phrase["text"], without_code, phrase["code"])
    assert not ok


def test_to_wav_trims_and_normalises(tmp_path: Path) -> None:
    clip = tmp_path / "glos.mkv"
    make_talk_clip(clip, [12.0], [(2.0, 10.0)])
    seconds = vc.to_wav(clip, tmp_path / "out.wav")
    assert 7.5 < seconds < 9.5  # silence around the speech removed
    with wave.open(str(tmp_path / "out.wav")) as w:
        assert w.getframerate() == 24_000 and w.getnchannels() == 1


@pytest.fixture
def addon(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The add-on 'installed', its workers and the speech recognition replaced by fakes."""
    state: dict[str, Any] = {"heard": "", "embeddings": {}, "jobs": []}
    rt.write_state(base=True, cuda=True, components=["voice", "avatar"])
    rt.python_exe().parent.mkdir(parents=True, exist_ok=True)
    rt.python_exe().write_bytes(b"")

    async def fake_worker(ctx: Any, script: Path, job: dict[str, Any], *_: Any, **__: Any) -> dict[str, Any]:
        state["jobs"].append(job)
        if job["task"] == "embed":
            return {
                "embeddings": [
                    {"embedding": state["embeddings"].get(Path(p).name, [1.0, 0.0])} for p in job["wavs"]
                ]
            }
        if job["task"] == "tts":
            out = Path(job["out_dir"]) / job["name"]
            t, timings = 0.0, []
            for ch in job["chunks"]:
                length = max(0.5, len(ch["spoken"]) / 14)
                timings.append({"n": ch["n"], "start": round(t, 3), "end": round(t + length, 3)})
                t += length + ch["pause_after"]
            write_wav(out, t, sr=48_000)
            return {"path": str(out), "duration": round(t, 3), "timings": timings, "sr": 48_000}
        if job["task"] == "avatar":
            make_talk_clip(Path(job["out"]), [4.0], [(0.2, 3.8)], size=(320, 180))
            return {
                "path": job["out"],
                "media": {
                    "duration": 4.0,
                    "width": 320,
                    "height": 180,
                    "fps": 10,
                    "sample_rate": 16000,
                    "channels": 1,
                },
                "seconds_per_frame": 0.05,
            }
        raise AssertionError(job["task"])

    monkeypatch.setattr(rt, "run_worker", fake_worker)
    monkeypatch.setattr(vc, "asr_ready", lambda: "base")
    monkeypatch.setattr(asr, "transcribe_file", lambda *a, **k: state["heard"])
    return state


def _profile_and_script() -> tuple[int, int]:
    with Session(get_engine()) as s:
        p = ChannelProfile(name="Grafikomaniak", status="active", niche="grafika", language="pl")
        s.add(p)
        s.commit()
        assert p.id is not None
        script = Script(profile_id=p.id, title="Mniej kolorów", draft_md=SCRIPT)
        s.add(script)
        s.commit()
        assert script.id is not None
        return p.id, script.id


def test_voice_needs_consent_before_anything(client: TestClient, addon: dict[str, Any]) -> None:
    _, sid = _profile_and_script()
    assert client.post(f"/api/scripts/{sid}/voiceovers").status_code == 409
    assert client.post("/api/voice/consent", json={"path": "x.wav"}).status_code == 409  # no phrase drawn yet


def test_consent_reference_voiceover_avatar(
    client: TestClient, tmp_path: Path, addon: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    pid, sid = _profile_and_script()
    text = client.post("/api/voice/consent/phrase").json()["text"]
    recording = write_wav(tmp_path / "zgoda.wav", 15.0)

    # 1. a recording that does not say the sentence is refused
    addon["heard"] = "zupełnie coś innego"
    r = client.post("/api/voice/consent", json={"path": str(recording)})
    assert r.status_code == 200, r.text
    job = wait_job(client, r.json()["id"])
    assert job["status"] == "failed" and "zdania zgody" in job["error"]
    assert not client.get("/api/voice").json()["voice"]["ready"]

    # 2. the sentence read → consent verified, the recording becomes the sample
    addon["heard"] = text
    addon["embeddings"]["zgoda.wav"] = [1.0, 0.0, 0.0]
    job = wait_job(client, client.post("/api/voice/consent", json={"path": str(recording)}).json()["id"])
    assert job["status"] == "done", job["error"]
    status = client.get("/api/voice").json()
    assert status["voice"]["ready"] and status["voice"]["reference"]["source"] == "consent"
    assert "embedding" not in str(status)  # never sent to the UI
    assert client.get("/api/voice/reference/audio").status_code == 200

    # 3. another person's voice as the sample → refused; the creator's own → accepted
    other = write_wav(tmp_path / "inny.wav", 15.0, tone=180.0)
    addon["embeddings"]["probka_nowa.wav"] = [0.6, 0.8, 0.0]  # similarity 0.6
    job = wait_job(client, client.post("/api/voice/reference", json={"path": str(other)}).json()["id"])
    assert job["status"] == "failed" and "nie pasuje" in job["error"]
    addon["embeddings"]["probka_nowa.wav"] = [0.95, 0.31, 0.0]
    job = wait_job(client, client.post("/api/voice/reference", json={"path": str(other)}).json()["id"])
    assert job["status"] == "done", job["error"]
    assert client.get("/api/voice").json()["voice"]["reference"]["source"] == "file"

    # 4. the voice-over: what is read, then the whole script → WAV, SRT, rough cut with words
    plan = client.get(f"/api/scripts/{sid}/speech").json()
    assert plan["chunks"] and not plan["outline"]
    job = wait_job(client, client.post(f"/api/scripts/{sid}/voiceovers").json()["id"])
    assert job["status"] == "done", job["error"]
    tts = next(j for j in addon["jobs"] if j["task"] == "tts")
    assert tts["reference"].endswith("probka.wav") and tts["language"] == "pl"
    [vo] = client.get(f"/api/scripts/{sid}/voiceovers").json()
    assert vo["status"] == "done" and vo["rough_cut_id"]
    assert client.get(f"/api/voiceovers/{vo['id']}/audio").status_code == 200
    srt = client.get(f"/api/voiceovers/{vo['id']}/srt").text
    assert "Do zobaczenia!" in srt and "-->" in srt
    cut = client.get(f"/api/roughcuts/{vo['rough_cut_id']}").json()
    assert cut["status"] == "done" and cut["media"]["width"] == 0  # sound only: b-roll covers everything
    assert cut["result"]["shots"][0]["kind"] == "section"
    with Session(get_engine()) as s:
        row = s.get(RoughCut, vo["rough_cut_id"])
        assert row is not None and row.result["words"][0][0] == "Hej"  # b-roll timing (stage 6)
    xml = client.get(f"/api/roughcuts/{vo['rough_cut_id']}/xml").text
    assert "lektor.wav" in xml

    # 5. avatar (experiment): preview first, then the whole → the cut plays the avatar video on V1
    face = tmp_path / "twarz.mkv"
    make_talk_clip(face, [6.0], [(0.5, 5.5)], size=(320, 180))
    job = wait_job(
        client,
        client.post(f"/api/voiceovers/{vo['id']}/avatar", json={"source_path": str(face)}).json()["id"],
    )
    assert job["status"] == "done", job["error"]
    assert next(j for j in addon["jobs"] if j["task"] == "avatar")["preview_s"] == av.PREVIEW_S
    assert client.get(f"/api/voiceovers/{vo['id']}").json()["avatar"]["status"] == "preview"
    job = wait_job(
        client,
        client.post(
            f"/api/voiceovers/{vo['id']}/avatar",
            json={"source_path": str(face), "preview": False, "start_s": 0.5},
        ).json()["id"],
    )
    assert job["status"] == "done", job["error"]
    cut = client.get(f"/api/roughcuts/{vo['rough_cut_id']}").json()
    assert cut["media"]["width"] == 320 and cut["source_name"] == "avatar.mp4"
    assert client.get(f"/api/voiceovers/{vo['id']}/avatar/preview").status_code == 200

    # 5b. the face from a channel video: suggested talking-head fragments, only the creator's own videos
    with Session(get_engine()) as s:
        prof = s.get(ChannelProfile, pid)
        assert prof is not None
        prof.editing_style = {
            "videos": [
                {
                    "youtube_id": "AAAAAAAAAAA",
                    "title": "Mój film",
                    "shots": [
                        {"start": 0.0, "end": 9.0, "kind": "talking_head", "pip": False},
                        {"start": 9.0, "end": 30.0, "kind": "screen", "pip": False},
                        {"start": 30.0, "end": 33.0, "kind": "talking_head", "pip": False},
                        {"start": 33.0, "end": 40.0, "kind": "talking_head", "pip": False},
                        {"start": 40.0, "end": 60.0, "kind": "talking_head", "pip": True},
                    ],
                }
            ]
        }
        s.add(prof)
        s.commit()
    items = client.get("/api/voice/avatar/footage").json()["items"]
    # one shot at a time, too short and PiP skipped, the opening (titles over the face) last
    assert [(f["start_s"], f["end_s"]) for f in items] == [(33.4, 39.6), (0.4, 8.6)]
    downloads: list[str] = []

    def fake_download(url: str, video_id: str, folder: Path) -> Path:
        downloads.append(video_id)
        folder.mkdir(parents=True, exist_ok=True)
        make_talk_clip(folder / f"{video_id}.mkv", [9.0], [(0.5, 8.5)], size=(320, 180))
        return folder / f"{video_id}.mkv"

    monkeypatch.setattr("app.services.video_sources.download", fake_download)
    body = {"youtube_id": "AAAAAAAAAAA", "preview": False, "start_s": 0.4, "end_s": 8.6}
    for _ in range(2):  # the second run reuses the downloaded video
        job = wait_job(client, client.post(f"/api/voiceovers/{vo['id']}/avatar", json=body).json()["id"])
        assert job["status"] == "done", job["error"]
    assert downloads == ["AAAAAAAAAAA"]
    assert client.get(f"/api/voiceovers/{vo['id']}").json()["avatar"]["youtube_id"] == "AAAAAAAAAAA"
    stranger = {**body, "youtube_id": "BBBBBBBBBBB"}
    assert client.post(f"/api/voiceovers/{vo['id']}/avatar", json=stranger).status_code == 422

    # 5c. the "Voice and avatar" tab: any typed text, voice only and with the face; nothing goes to the cut
    cuts_before = client.get("/api/roughcuts").json()
    job = wait_job(client, client.post("/api/voice/try", json={"text": "Cześć! Mam 3 pomysły."}).json()["id"])
    assert job["status"] == "done", job["error"]
    tried = client.get("/api/voice").json()["voice"]["try"]
    assert tried["video"] is False and tried["duration"] > 0
    assert client.get("/api/voice/try/audio").status_code == 200
    assert client.get("/api/voice/try/video").status_code == 404
    spoken = next(j for j in reversed(addon["jobs"]) if j["task"] == "tts")["chunks"][0]["spoken"]
    assert "trzy" in spoken  # numbers read as words
    with_face = {
        "text": "Zobacz to.",
        "avatar": True,
        "youtube_id": "AAAAAAAAAAA",
        "start_s": 0.4,
        "end_s": 8.6,
    }
    job = wait_job(client, client.post("/api/voice/try", json=with_face).json()["id"])
    assert job["status"] == "done", job["error"]
    assert client.get("/api/voice").json()["voice"]["try"]["video"] is True
    assert client.get("/api/voice/try/video").status_code == 200
    assert client.get("/api/roughcuts").json() == cuts_before
    assert client.post("/api/voice/try", json={**with_face, "youtube_id": "BBBBBBBBBBB"}).status_code == 422
    assert client.post("/api/voice/try", json={"text": "x" * 1501}).status_code == 422

    # 6. deleting the voice-over removes the cut made from it; withdrawing consent removes the voice
    assert client.delete(f"/api/voiceovers/{vo['id']}").json()["ok"]
    with Session(get_engine()) as s:
        assert s.exec(select(RoughCut)).first() is None
        assert s.exec(select(Voiceover)).first() is None
    assert client.delete("/api/voice").json()["ok"]
    assert not client.get("/api/voice").json()["voice"]["ready"]
    assert not (vc.voice_dir(pid) / "probka.wav").exists()


def test_section_markers_follow_chunks() -> None:
    chunks = [
        {"n": 1, "section": "1. Wstęp"},
        {"n": 2, "section": "1. Wstęp"},
        {"n": 3, "section": "2. Koniec"},
    ]
    timings = [{"n": 1, "start": 0.0}, {"n": 2, "start": 3.0}, {"n": 3, "start": 7.5}]
    marks = voiceover.section_markers(chunks, timings)
    assert [(m["t"], m["text"]) for m in marks] == [(0.0, "1. Wstęp"), (7.5, "2. Koniec")]


def _studio_clip(
    path: Path, seconds: float, caption: tuple[float, float], punch_in: tuple[float, float]
) -> Path:
    """A talking head on a textured set: a caption on the side, then a punch-in (everything scaled)."""
    import av

    rng = np.random.default_rng(7)
    set_ = (rng.random((180, 320)) * 120 + 60).astype(np.uint8)
    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=10)
        stream.width, stream.height, stream.pix_fmt = 320, 180, "yuv420p"
        for i in range(int(seconds * 10)):
            t = i / 10
            img = set_.copy()
            if punch_in[0] <= t < punch_in[1]:
                img = np.kron(img[45:135, 80:240], np.ones((2, 2), dtype=np.uint8))
            img[50:130, 130 + int(4 * np.sin(t * 9)) : 190] = 40  # the creator, moving a little
            if caption[0] <= t < caption[1]:
                img[30:70, 10:85] = 250
            rgb = np.repeat(img[:, :, None], 3, axis=2)
            for packet in stream.encode(av.VideoFrame.from_ndarray(rgb, format="rgb24")):
                out.mux(packet)
        for packet in stream.encode():
            out.mux(packet)
    return path


def test_clean_range_skips_captions_and_punch_ins(tmp_path: Path) -> None:
    clip = _studio_clip(tmp_path / "studio.mp4", 30.0, caption=(2.0, 6.0), punch_in=(14.0, 17.0))
    a, b = av.clean_range(clip, 0.0, 20.0)
    assert 5.5 <= a <= 6.5 and 13.5 <= b <= 14.1  # the longest clean run: after the caption, before the zoom
    # nothing clean in the chosen shot → the cleanest run of the video's other head shots
    a, b = av.clean_range(clip, 2.0, 6.0, [(0.0, 1.9), (2.0, 6.0), (18.0, 30.0)])
    assert 18.0 <= a <= 19.0 and b >= 29.0
