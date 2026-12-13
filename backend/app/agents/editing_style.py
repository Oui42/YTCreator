"""EditingStyle: the pace of the creator's own published videos (shot length, cuts, pauses) — no LLM.

The creator's latest videos are fetched at low quality (360p), analysed locally and deleted at once.
The result goes into `channel_profile.editing_style` and sets the defaults of the rough cut.
"""

from __future__ import annotations

import asyncio
import logging
import statistics
import tempfile
from pathlib import Path
from typing import Any

import httpx
from sqlmodel import Session, col, select

from app.core.jobs import JobContext
from app.db.models import ChannelProfile, OwnVideo, utcnow
from app.db.session import get_engine
from app.llm.client import OllamaError
from app.llm.profiles import Role
from app.llm.service import chat_json, client, render_prompt, role_model
from app.services import media_analysis as ma
from app.services import shot_types as st

log = logging.getLogger("ytcreator.editing")

VIDEOS = 4  # latest own videos analysed
MIN_DURATION_S = 90  # skip Shorts
MAX_DURATION_S = 25 * 60
ANALYSE_S = 12 * 60  # only the first 12 minutes of each video
HOOK_S = 30


# small picture-only (cuts) and sound-only (pauses) streams; tried in order — YouTube sometimes refuses one
VIDEO_FORMATS = ("229/269", "133/160", "242/278", "worstvideo[height>=144]/worst")
AUDIO_FORMATS = ("249/250", "139/140", "251", "worstaudio/bestaudio")


def _download(video_id: str, folder: Path, formats: tuple[str, ...], name: str) -> Path | None:
    import yt_dlp

    last: Exception | None = None
    for fmt in formats:
        for leftover in folder.glob(f"{name}.*"):
            leftover.unlink(missing_ok=True)
        opts = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "format": fmt,
            "outtmpl": str(folder / f"{name}.%(ext)s"),
            "max_filesize": 400 * 1024 * 1024,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                y.download([f"https://www.youtube.com/watch?v={video_id}"])
        except yt_dlp.utils.DownloadError as exc:
            last = exc
            continue
        files = [p for p in folder.glob(f"{name}.*") if not p.name.endswith((".part", ".ytdl"))]
        if files:
            return files[0]
    if last is not None:
        raise last
    return None


def fetch(video_id: str, folder: Path) -> tuple[Path, Path] | None:
    """YouTube serves picture and sound separately; both are small at this quality and need no merging."""
    video = _download(video_id, folder, VIDEO_FORMATS, "video")
    audio = _download(video_id, folder, AUDIO_FORMATS, "audio")
    return (video, audio) if video and audio else None


def measure(path: Path, audio: Path | None = None, max_seconds: float = ANALYSE_S) -> dict[str, Any]:
    """Pace of one video (sound may come from a separate file)."""
    cuts, analysed = ma.detect_cuts(path, max_seconds)
    segments = ma.speech_segments(ma.speech_mask(ma.audio_energy(audio or path, max_seconds)))
    gaps = ma.pauses(segments)
    speech = sum(e - s for s, e in segments)
    hook = [c for c in cuts if c <= HOOK_S]
    minutes = max(analysed / 60, 1e-6)
    return {
        "_cuts": cuts,  # taken out before saving; used for shot types
        "seconds": round(analysed, 1),
        "cuts": len(cuts),
        "avg_shot_s": round(analysed / (len(cuts) + 1), 2),
        "cuts_per_min": round(len(cuts) / minutes, 1),
        "hook_cuts_per_min": round(len(hook) / (min(HOOK_S, analysed) / 60 or 1), 1),
        "pause_median_s": round(statistics.median(gaps), 2) if gaps else None,
        "pause_p75_s": round(float(sorted(gaps)[int(len(gaps) * 0.75)]), 2) if gaps else None,
        "speech_share": round(speech / analysed, 2) if analysed else 0.0,
    }


def summarize(per_video: list[dict[str, Any]]) -> dict[str, Any]:
    def med(key: str) -> float | None:
        values = [v[key] for v in per_video if v.get(key) is not None]
        return round(float(statistics.median(values)), 2) if values else None

    avg_shot = med("avg_shot_s") or 6.0
    p75 = med("pause_p75_s")
    max_pause = min(0.9, max(0.25, p75 if p75 is not None else 0.5))
    summary: dict[str, Any] = {
        "avg_shot_s": avg_shot,
        "cuts_per_min": med("cuts_per_min"),
        "hook_cuts_per_min": med("hook_cuts_per_min"),
        "pause_median_s": med("pause_median_s"),
        "pause_p75_s": p75,
        "speech_share": med("speech_share"),
        # defaults for the rough cut
        "rough_cut": {
            "max_pause_s": round(max_pause, 2),
            "padding_s": 0.1,
            "broll_every_s": round(min(15.0, max(2.0, avg_shot)), 1),
        },
    }
    summary["description"] = describe(summary)
    return summary


def _num(x: float | None, digits: int = 1) -> str:
    return "—" if x is None else f"{x:.{digits}f}".replace(".", ",")


def describe(s: dict[str, Any]) -> str:
    parts = [f"Cięcie średnio co {_num(s['avg_shot_s'])} s ({_num(s['cuts_per_min'])} na minutę)."]
    hook, avg = s.get("hook_cuts_per_min"), s.get("cuts_per_min")
    if hook and avg and hook > 1.3 * avg:
        parts.append(f"Początek jest szybszy: {_num(hook)} cięć na minutę w pierwszych 30 s.")
    if s.get("pause_median_s") is not None:
        parts.append(f"Pauzy w mowie zwykle ok. {_num(s['pause_median_s'], 2)} s.")
    if s.get("speech_share") is not None:
        parts.append(f"Mowa zajmuje ok. {round(s['speech_share'] * 100)}% czasu filmu.")
    return " ".join(parts)


async def vision_model() -> str | None:
    """The vision model's tag when it is installed in Ollama, else None (shot types then come from rules)."""
    tag = role_model(Role.VISION).model
    try:
        installed = {m["name"] for m in await client().list_models()}
    except Exception:  # noqa: BLE001 — Ollama off: rules
        return None
    base = tag if ":" in tag else f"{tag}:latest"
    return tag if tag in installed or base in installed else None


async def label_shots(
    ctx: JobContext, shots: list[st.Shot], model: str | None, title: str, frac: float = 0.0
) -> None:
    """Vision model labels every key frame; frames it fails on keep the rules' answer."""
    if model is None or not shots:
        return
    prompt = render_prompt("shot_classifier")
    async with ctx.llm():
        for i, shot in enumerate(shots):
            ctx.progress(frac, f"Rozpoznaję ujęcia: {title[:40]}… {i + 1}/{len(shots)}")
            try:
                label, _ = await chat_json(
                    Role.VISION, prompt, st.ShotLabel, temperature=0.0, images=[shot.jpeg_b64]
                )
            except (OllamaError, httpx.HTTPError, ValueError) as exc:  # one bad frame must not stop it
                log.warning("Rozpoznawanie ujęcia: %s", exc)
                continue
            shot.kind, shot.pip, shot.note, shot.method = label.kind, label.pip, label.note, "vision"


async def analyze_editing_style(ctx: JobContext, profile_id: int) -> dict[str, Any]:
    with Session(get_engine()) as s:
        rows = s.exec(
            select(OwnVideo)
            .where(OwnVideo.profile_id == profile_id)
            .where(col(OwnVideo.duration_s) >= MIN_DURATION_S, col(OwnVideo.duration_s) <= MAX_DURATION_S)
            .order_by(col(OwnVideo.published_at).desc())
            .limit(VIDEOS)
        ).all()
        videos = [(v.youtube_id, v.title) for v in rows]
    if not videos:
        raise ValueError("Nie znalazłem Twoich filmów do analizy — najpierw przeanalizuj kanał.")
    model = await vision_model()
    results: list[dict[str, Any]] = []
    labelled: list[list[st.Shot]] = []
    for i, (vid, title) in enumerate(videos):
        frac = 0.05 + 0.9 * i / len(videos)
        ctx.progress(frac, f"Analizuję montaż: {title[:60]}…", force=True)
        with tempfile.TemporaryDirectory(prefix="ytc-edit-") as tmp:
            try:
                files = await asyncio.to_thread(fetch, vid, Path(tmp))
                if files is None:
                    continue
                stats = await asyncio.to_thread(measure, *files)
                bounds = st.sample(st.shot_bounds(stats.pop("_cuts"), stats["seconds"]))
                shots = await asyncio.to_thread(st.keyframes, files[0], bounds)
            except Exception as exc:  # noqa: BLE001 — one failed video must not stop the others
                log.warning("Analiza montażu %s: %s", vid, exc)
                continue
        await label_shots(ctx, shots, model, title, frac)
        labelled.append(shots)
        results.append({"youtube_id": vid, "title": title, **stats, "shots": [s.to_dict() for s in shots]})
    if not results:
        raise ValueError("Nie udało się pobrać żadnego z Twoich filmów — spróbuj później.")
    vision_used = any(s.method == "vision" for v in labelled for s in v)
    visual = st.aggregate(labelled, "vision" if vision_used else "rules", model if vision_used else None)
    summary = summarize(results) | {"videos": results, "visual": visual, "analyzed_at": utcnow().isoformat()}
    with Session(get_engine()) as s:
        profile = s.get(ChannelProfile, profile_id)
        assert profile is not None
        profile.editing_style = summary
        profile.updated_at = utcnow()
        s.add(profile)
        s.commit()
    return {"videos": len(results), "avg_shot_s": summary["avg_shot_s"]}
