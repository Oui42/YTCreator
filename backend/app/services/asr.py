"""Optional speech recognition (faster-whisper on the CPU) for foreign videos without subtitles.

Off by default. The model is downloaded once on request (into the data folder); audio is fetched with
yt-dlp (audio only, no video), transcribed locally and deleted right away. Runs on the CPU (int8) so it
never competes with the LLM for VRAM.
"""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from sqlmodel import Session

from app.core.config import get_settings
from app.db.session import get_engine
from app.services.settings_store import get_value, set_value

log = logging.getLogger("ytcreator.asr")

SETTINGS_KEY = "asr"
MODEL_SIZES_MB = {"tiny": 75, "base": 145, "small": 485, "medium": 1530}
MAX_MINUTES = 20  # only the beginning of long videos — enough for analysis
PER_RUN = {"cpu_min": 1, "basic": 2, "mid_gpu": 4, "strong_gpu": 6, "enthusiast": 8}

_lock = threading.Lock()  # one transcription at a time (it uses all CPU cores)
_model: Any = None
_model_name: str | None = None


class AsrSettings(BaseModel):
    enabled: bool = False
    model: str = "small"


def load_settings(session: Session) -> AsrSettings:
    try:
        cfg = AsrSettings.model_validate(get_value(session, SETTINGS_KEY, {}) or {})
    except ValueError:
        cfg = AsrSettings()
    if cfg.model not in MODEL_SIZES_MB:
        cfg.model = "small"
    return cfg


def save_settings(session: Session, cfg: AsrSettings) -> None:
    set_value(session, SETTINGS_KEY, cfg.model_dump())


def package_available() -> bool:
    try:
        import faster_whisper  # noqa: F401
    except Exception:  # noqa: BLE001 — missing native libraries count as "not available"
        return False
    return True


def model_dir(name: str) -> Path:
    return get_settings().resolved_data_dir / "models" / "whisper" / name


def downloaded(name: str) -> bool:
    return (model_dir(name) / "model.bin").is_file()


def download(name: str) -> None:
    """Blocking; call in a thread. Public model files from Hugging Face."""
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from faster_whisper.utils import download_model

    target = model_dir(name)
    target.mkdir(parents=True, exist_ok=True)
    try:
        download_model(name, output_dir=str(target))
    except Exception:
        shutil.rmtree(target, ignore_errors=True)  # no half-downloaded model
        raise


def ready() -> str | None:
    """Model name when transcription can run now, else None."""
    with Session(get_engine()) as s:
        cfg = load_settings(s)
    if not cfg.enabled or not package_available() or not downloaded(cfg.model):
        return None
    return cfg.model


def per_run(profile_id: str) -> int:
    return PER_RUN.get(profile_id, 2)


def _load(name: str) -> Any:
    global _model, _model_name
    if _model is None or _model_name != name:
        from faster_whisper import WhisperModel

        _model = WhisperModel(str(model_dir(name)), device="cpu", compute_type="int8")
        _model_name = name
    return _model


def fetch_audio(video_id: str, folder: Path) -> Path | None:
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "format": "bestaudio[ext=m4a]/bestaudio[ext=webm]/bestaudio",
        "outtmpl": str(folder / "%(id)s.%(ext)s"),
        "max_filesize": 200 * 1024 * 1024,
    }
    with yt_dlp.YoutubeDL(opts) as y:
        y.download([f"https://www.youtube.com/watch?v={video_id}"])
    files = [p for p in folder.iterdir() if p.is_file() and not p.name.endswith(".part")]
    return files[0] if files else None


def transcribe_file(path: Path, name: str, language: str | None, max_minutes: int = MAX_MINUTES) -> str:
    model = _load(name)
    segments, _info = model.transcribe(str(path), language=language, vad_filter=True, beam_size=1)
    parts: list[str] = []
    for seg in segments:  # lazy: stopping early skips the rest of the audio
        parts.append(seg.text.strip())
        if seg.end > max_minutes * 60:
            break
    return " ".join(p for p in parts if p)


def transcribe_words(
    path: Path, name: str, language: str | None, keep_going: Callable[[float], bool]
) -> list[tuple[str, float, float]]:
    """Every word with its start/end (s). `keep_going(seconds_done)` returns False to stop early."""
    model = _load(name)
    segments, _info = model.transcribe(
        str(path), language=language, vad_filter=True, beam_size=1, word_timestamps=True
    )
    words: list[tuple[str, float, float]] = []
    for seg in segments:
        for w in seg.words or []:
            text = w.word.strip()
            if text:
                words.append((text, float(w.start), float(w.end)))
        if not keep_going(float(seg.end)):
            break
    return words


def transcribe_video(
    video_id: str, language: str | None, name: str | None = None, max_minutes: int = MAX_MINUTES
) -> str | None:
    """Blocking; call in a thread. Returns None when ASR is off or failed. `name` overrides the settings."""
    name = name or ready()
    if name is None:
        return None
    with _lock, tempfile.TemporaryDirectory(prefix="ytc-asr-") as tmp:
        try:
            audio = fetch_audio(video_id, Path(tmp))
            if audio is None:
                return None
            text = transcribe_file(audio, name, language, max_minutes)
        except Exception as exc:  # noqa: BLE001 — a failed transcription must not stop the run
            log.warning("Rozpoznawanie mowy %s: %s", video_id, exc)
            return None
    return text or None
