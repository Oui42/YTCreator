"""Voice-over (stage 7b) and timeline (7d): a script read in the creator's cloned voice, then a rough cut.

Deterministic steps around one model: the script becomes text to read (`speech_text`), the add-on's worker
reads it chunk by chunk in the creator's voice (Chatterbox, reference sample from the consent step), and the
result — WAV, SRT subtitles, chunk timings — becomes a rough cut whose "recording" is the voice-over (or,
after stage 7c, the avatar video). So the b-roll planner of stage 6 works on it unchanged, and the Premiere
XML has the voice on A1, b-roll on V2 (and the avatar on V1).
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import time
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.agents import rough_cut as rc
from app.core.config import get_settings
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, RoughCut, Script, Voiceover, utcnow
from app.db.session import get_engine
from app.services import ai_runtime as rt
from app.services import speech_text as stx
from app.services import voice as vc

log = logging.getLogger("ytcreator.voiceover")

DEFAULT_SETTINGS = {"exaggeration": 0.5, "cfg_weight": 0.5, "temperature": 0.8}
PREVIEW_CHUNKS = 3


def voiceover_dir(vo_id: int) -> Path:
    path = get_settings().resolved_data_dir / "voiceovers" / str(vo_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def lexicon(profile: ChannelProfile) -> dict[str, str]:
    lex = (profile.voice or {}).get("lexicon")
    return dict(lex) if isinstance(lex, dict) else dict(stx.DEFAULT_LEXICON)


def pause_s(profile: ChannelProfile) -> float:
    pace = profile.editing_style or {}
    value = pace.get("pause_median_s") or (pace.get("summary") or {}).get("pause_median_s")
    return float(value) if value else stx.DEFAULT_PAUSE_S


def settings_of(profile: ChannelProfile) -> dict[str, float]:
    saved = (profile.voice or {}).get("settings") or {}
    return {k: float(saved.get(k, v)) for k, v in DEFAULT_SETTINGS.items()}


def plan(profile: ChannelProfile, script: Script) -> list[stx.Chunk]:
    return stx.chunks(script.draft_md, lexicon(profile), pause_s(profile))


def voice_job(profile: ChannelProfile) -> dict[str, Any]:
    """What the worker needs from the profile, read while the profile is still attached to a session."""
    if not rt.component_ready(vc.COMPONENT):
        raise RuntimeError("Najpierw zainstaluj dodatek „Głos i avatar” (Ustawienia → AI i sprzęt).")
    if not vc.ready(profile.voice):
        raise RuntimeError("Najpierw nagraj zgodę i próbkę głosu.")
    return {
        "reference": (profile.voice or {})["reference"]["path"],
        "language": profile.language if profile.language in ("pl", "en", "de", "es") else "pl",
        **settings_of(profile),
    }


async def read_aloud(
    ctx: JobContext,
    voice: dict[str, Any],
    chunks: list[stx.Chunk],
    out_dir: Path,
    name: str,
    start: float,
    span: float,
) -> dict[str, Any]:
    job = {
        "task": "tts",
        "chunks": [c.to_dict() for c in chunks],
        "out_dir": str(out_dir),
        "name": name,
        **voice,
    }
    async with ctx.llm():
        return await rt.run_worker(
            ctx,
            vc.worker_script(),
            job,
            out_dir / f"{name}.job.json",
            start,
            span,
            "Czytam scenariusz Twoim głosem…",
        )


async def preview(ctx: JobContext, profile_id: int, script_id: int) -> dict[str, Any]:
    """The first few chunks only — to hear whether it sounds like the creator before reading everything."""
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        script = s.get(Script, script_id)
        assert profile is not None and script is not None
        chunks = plan(profile, script)[:PREVIEW_CHUNKS]
        voice = voice_job(profile)
    if not chunks:
        raise ValueError("Scenariusz nie ma tekstu do przeczytania.")
    folder = vc.voice_dir(profile_id)
    result = await read_aloud(ctx, voice, chunks, folder, "odsluch.wav", 0.05, 0.9)
    return {"path": result["path"], "duration": result["duration"], "text": " ".join(c.text for c in chunks)}


TRY_MAX_CHARS = 1500  # about a minute and a half of speech
TRY_DIR = "proba"


def try_dir(profile_id: int) -> Path:
    return vc.voice_dir(profile_id) / TRY_DIR


async def try_text(
    ctx: JobContext, profile_id: int, text: str, face: dict[str, Any] | None
) -> dict[str, Any]:
    """Any typed text read in the creator's voice and, optionally, said by their avatar (the "Voice" tab).

    Nothing goes to scripts or the rough cut: `<voice>/proba/` holds only the last try.
    """
    from app.services import avatar as av

    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        chunks = stx.chunks(f"## Próba\n\n{text.strip()}", lexicon(profile), pause_s(profile))
        voice = voice_job(profile)
    if not chunks:
        raise ValueError("Wpisz tekst do przeczytania.")
    folder = try_dir(profile_id)
    await asyncio.to_thread(shutil.rmtree, folder, True)
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    span = 0.35 if face else 0.95
    result = await read_aloud(ctx, voice, chunks, folder, "proba.wav", 0.02, span)
    info: dict[str, Any] = {"text": text.strip(), "duration": result["duration"], "video": False}
    if face:
        _, used, start_s, end_s = await av.render(
            ctx,
            profile_id,
            result["path"],
            folder / "proba.mp4",
            Path(face["source_path"]) if face.get("source_path") else None,
            face.get("youtube_id"),
            float(face.get("start_s") or 0),
            float(face.get("end_s") or 0),
            0,
            0.4,
            0.58,
        )
        info |= {"video": True, "youtube_id": face.get("youtube_id"), "start_s": start_s, "end_s": end_s}
        info["source_name"] = f"youtu.be/{face['youtube_id']}" if face.get("youtube_id") else used.name
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        if profile is not None:
            profile.voice = {**(profile.voice or {}), "try": info}
            s.add(profile)
            s.commit()
    return info


async def generate(ctx: JobContext, vo_id: int) -> dict[str, Any]:
    with Session(get_engine()) as s:
        vo = s.get(Voiceover, vo_id)
        assert vo is not None
        profile = s.get(ChannelProfile, vo.profile_id)
        script = s.get(Script, vo.script_id)
        assert profile is not None and script is not None
        chunks = plan(profile, script)
        if not chunks:
            raise ValueError("Scenariusz nie ma tekstu do przeczytania.")
        voice = voice_job(profile)
        vo.chunks = [c.to_dict() for c in chunks]
        vo.settings = {
            **settings_of(profile),
            "pause_s": pause_s(profile),
            "script_version": script.current_version,
        }
        s.add(vo)
        s.commit()
        title = script.title
    try:
        folder = voiceover_dir(vo_id)
        result = await read_aloud(ctx, voice, chunks, folder, "lektor.wav", 0.02, 0.9)
        ctx.progress(0.93, "Tworzę napisy i oś czasu…", force=True)
        by_n = {c.n: c for c in chunks}
        timings = result["timings"]
        subtitles = stx.srt([(t["start"], t["end"], by_n[t["n"]].text) for t in timings])
        srt_path = folder / "lektor.srt"
        await asyncio.to_thread(srt_path.write_text, subtitles, "utf-8")
        words: list[list[Any]] = []
        for t in timings:
            words += stx.word_times(by_n[t["n"]].text, t["start"], t["end"])
        out = {
            "duration": result["duration"],
            "timings": timings,
            "words": words,
            "srt_path": str(srt_path),
            "chars": sum(len(c.text) for c in chunks),
        }
        with Session(get_engine()) as s:
            vo = s.get(Voiceover, vo_id)
            assert vo is not None
            vo.status = "done"
            vo.audio_path = result["path"]
            vo.result = out
            vo.error = ""
            s.add(vo)
            s.commit()
        cut_id = await assemble(vo_id, title)
        return {"duration": result["duration"], "rough_cut_id": cut_id}
    except BaseException as exc:
        with Session(get_engine()) as s:
            vo = s.get(Voiceover, vo_id)
            if vo is not None:
                vo.status = "failed"
                vo.error = str(exc)[:300] or type(exc).__name__
                s.add(vo)
                s.commit()
        raise


def section_markers(chunks: list[dict[str, Any]], timings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    start = {t["n"]: t["start"] for t in timings}
    out: list[dict[str, Any]] = []
    last = None
    for c in chunks:
        if c["section"] != last and c["n"] in start:
            out.append(
                {"t": start[c["n"]], "kind": "section", "text": c["section"] or "Wstęp", "approx": False}
            )
            last = c["section"]
    return out


def _is_file(path: Path) -> bool:
    return path.is_file()


async def assemble(vo_id: int, title: str) -> int:
    """7d: the voice-over (or the avatar video) as the recording of a rough cut — b-roll and XML follow."""
    with Session(get_engine()) as s:
        vo = s.get(Voiceover, vo_id)
        assert vo is not None
        avatar = vo.avatar or {}
        video = Path(avatar.get("path") or "")
        use_avatar = avatar.get("status") == "done" and _is_file(video)
        res = vo.result or {}
        duration = float(res.get("duration") or 0)
        if use_avatar:
            media = dict(avatar.get("media") or {})
            source = video
        else:
            media = {
                "duration": duration,
                "width": 0,
                "height": 0,
                "fps": 25.0,
                "sample_rate": 48000,
                "channels": 1,
            }
            source = Path(vo.audio_path)
        shots = section_markers(vo.chunks, res.get("timings") or [])
        result = {
            "clips": [[0.0, round(float(media.get("duration") or duration), 3)]],
            "retakes": [],
            "shots": shots,
            "words": res.get("words") or [],
            "stats": {
                "source_s": round(duration, 1),
                "timeline_s": round(duration, 1),
                "removed_s": 0.0,
                "clips": 1,
                "retakes": 0,
                "words": len(res.get("words") or []),
                "asr": True,
            },
        }
        cut = s.get(RoughCut, vo.rough_cut_id) if vo.rough_cut_id else None
        if cut is None:
            cut = RoughCut(profile_id=vo.profile_id, script_id=vo.script_id, source_path=str(source))
        cut.source_path = str(source)
        cut.status = "done"
        cut.media = media
        cut.result = result
        cut.settings = {
            **(cut.settings or {}),
            "origin": "voiceover",
            "voiceover_id": vo_id,
            "avatar": use_avatar,
        }
        s.add(cut)
        s.commit()
        s.refresh(cut)
        assert cut.id is not None
        vo.rough_cut_id = cut.id
        s.add(vo)
        s.commit()
        cut_id = cut.id
        broll_plan = dict(cut.broll or {})
    clips: list[list[float]] = [[0.0, float(media.get("duration") or duration)]]
    xml = rc.build_xml(title[:80], source, media, clips, shots)
    out = rc.roughcuts_dir() / f"{cut_id}_{rc._slug(title)}.xml"
    await asyncio.to_thread(out.write_bytes, xml)
    with Session(get_engine()) as s:
        cut = s.get(RoughCut, cut_id)
        assert cut is not None
        cut.xml_path = str(out)
        s.add(cut)
        s.commit()
    if broll_plan.get("items"):  # an earlier b-roll plan stays on V2
        from app.agents import broll

        await broll.save_and_export(cut_id, broll_plan)
    return cut_id


def remove(vo_id: int) -> None:
    shutil.rmtree(get_settings().resolved_data_dir / "voiceovers" / str(vo_id), ignore_errors=True)


def new_record(profile_id: int, script_id: int) -> Voiceover:
    return Voiceover(profile_id=profile_id, script_id=script_id, status="processing", created_at=utcnow())


def stamp() -> int:
    return int(time.time())
