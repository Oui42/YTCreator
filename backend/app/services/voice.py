"""The creator's voice (stage 7a): add-on install, consent recording, reference sample for cloning.

Only the voice of the creator who uses the program may be cloned. The creator reads a randomly generated
consent sentence (with code words) aloud; speech recognition checks that it was read, and the voice encoder
remembers how that voice sounds. A reference sample from somewhere else (a file, one of the channel's own
videos) is accepted only when its voice matches the consent recording. Without a verified consent neither
the voice-over nor the avatar is available.
"""

from __future__ import annotations

import asyncio
import logging
import random
import re
import shutil
import sys
import time
import unicodedata
import wave
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

import numpy as np

from app.core.config import get_settings
from app.core.jobs import JobContext
from app.services import ai_runtime as rt
from app.services import asr

log = logging.getLogger("ytcreator.voice")

COMPONENT = "voice"
CHATTERBOX_COMMIT = "ab55923c27757c90cfcc407baa57dc25a7d25217"  # 2026-11-04, the multilingual v3 model
CHATTERBOX_URL = f"https://github.com/resemble-ai/chatterbox/archive/{CHATTERBOX_COMMIT}.zip"
# chatterbox-tts pins torch 2.6 (no RTX 50xx support): it is installed without its own requirements and these
# are installed instead (the Japanese/Chinese text tools and the demo UI are left out)
PACKAGES = [
    "numpy>=1.26",
    "librosa==0.11.0",
    "s3tokenizer==0.3.0",
    "transformers==5.2.0",
    "diffusers==0.29.0",
    "resemble-perth==1.0.1",
    "conformer==0.3.2",
    "safetensors>=0.5.3",
    "pyloudnorm",
    "omegaconf",
    "soundfile",
    "huggingface_hub",
]
MODEL_REPO = "ResembleAI/chatterbox"
MODEL_FILES = [
    "ve.pt",
    "t3_mtl23ls_v3.safetensors",
    "s3gen.pt",
    "grapheme_mtl_merged_expanded_v1.json",
    "conds.pt",
    "Cangjie5_TC.json",
]
DOWNLOAD_GB = 3.3
CONSENT_ASR_MODEL = "base"
MATCH_THRESHOLD = 0.82  # same person, other microphone/room: ~0.95; other people: 0.6–0.72 (measured)
TEXT_THRESHOLD = 0.6
MIN_SAMPLE_S = 8.0
SAMPLE_S = 20.0  # reference sample length for cloning (the model uses the first ~10 s)

_CODE_WORDS = [
    "jabłko",
    "rower",
    "księżyc",
    "zegar",
    "ogród",
    "latarnia",
    "pociąg",
    "wiatr",
    "chmura",
    "most",
    "kamień",
    "lustro",
    "miód",
    "plaża",
    "skrzynia",
    "kompas",
    "wydma",
    "lawenda",
    "sowa",
    "żagiel",
    "kometa",
    "wiolonczela",
    "bursztyn",
    "kasztan",
    "sanki",
    "tulipan",
    "wodospad",
    "parasol",
    "jeżyna",
    "kalendarz",
    "fontanna",
    "pelikan",
    "cynamon",
    "pustynia",
    "orzech",
    "wiewiórka",
    "ołówek",
]


def voice_dir(profile_id: int) -> Path:
    path = get_settings().resolved_data_dir / "voice" / str(profile_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


def status() -> dict[str, Any]:
    state = rt.read_state()
    return {
        "supported": sys.platform == "win32",
        "base": rt.base_ready(),
        "installed": rt.component_ready(COMPONENT),
        "cuda": state.get("cuda"),
        "download_gb": DOWNLOAD_GB + (0 if rt.base_ready() else 3.0),
        "size_gb": rt.size_gb() if rt.root().exists() else 0.0,
    }


async def install(ctx: JobContext, cuda: bool) -> dict[str, Any]:
    await rt.ensure_base(ctx, cuda, 0.0, 0.45)
    await rt.pip(ctx, PACKAGES, 0.45, 0.15, "Instaluję bibliotekę głosu…", steps=80)
    await rt.pip(
        ctx, ["--no-deps", CHATTERBOX_URL], 0.6, 0.03, "Instaluję model głosu (Chatterbox)…", steps=3
    )
    script = (
        "import sys\nfrom huggingface_hub import snapshot_download\n"
        "snapshot_download(sys.argv[1], allow_patterns=sys.argv[2].split(','))\n"
    )
    await rt.run(
        [str(rt.python_exe()), "-c", script, MODEL_REPO, ",".join(MODEL_FILES)],
        ctx,
        0.63,
        0.35,
        f"Pobieram model głosu (ok. {DOWNLOAD_GB:.1f} GB)…",
        steps=8,
    )
    await asyncio.to_thread(asr_ready)
    rt.mark_component(COMPONENT)
    return status()


def asr_ready() -> str:
    """Speech recognition for the consent check (small model, downloaded once)."""
    if not asr.downloaded(CONSENT_ASR_MODEL):
        asr.download(CONSENT_ASR_MODEL)
    return CONSENT_ASR_MODEL


# ---------------- consent ----------------


def consent_phrase(channel: str) -> dict[str, Any]:
    words = random.sample(_CODE_WORDS, 4)
    text = (
        f"Ja, autor kanału {channel or 'na YouTube'}, zgadzam się, aby program YTCreator tworzył mowę moim "
        f"głosem na moim komputerze. Kod potwierdzenia: {', '.join(words)}. Teraz czytam dalej spokojnie i "
        "naturalnie, tak jak w moich filmach, żeby program dobrze poznał barwę mojego głosu."
    )
    return {"text": text, "code": words, "created_at": time.time()}


def _norm_words(text: str) -> list[str]:
    plain = unicodedata.normalize("NFKD", text.lower())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch)).replace("ł", "l")
    return re.findall(r"[a-z0-9]+", plain)


def text_match(expected: str, heard: str, code: list[str]) -> tuple[float, bool]:
    """How well the recording follows the sentence (0–1) and whether every code word was said."""
    exp, got = _norm_words(expected), _norm_words(heard)
    ratio = SequenceMatcher(None, exp, got, autojunk=False).ratio() if exp and got else 0.0
    codes_ok = all(
        any(SequenceMatcher(None, w, g).ratio() >= 0.75 for g in got) for w in (_norm_words(" ".join(code)))
    )
    return round(ratio, 3), codes_ok


def similarity(a: list[float], b: list[float]) -> float:
    va, vb = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    denom = float(np.linalg.norm(va) * np.linalg.norm(vb)) or 1.0
    return round(float(va @ vb) / denom, 3)


def to_wav(
    src: Path, target: Path, start: float = 0.0, seconds: float | None = None, sr: int = 24_000
) -> float:
    """Any audio/video file (webm from the microphone, mp3, mp4…) → mono 16-bit WAV (blocking); its length."""
    import av

    chunks: list[np.ndarray] = []
    with av.open(str(src)) as container:
        stream = container.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=sr)
        if start > 1:
            container.seek(int(start / float(stream.time_base or 1)), stream=stream, backward=True)
        got = 0
        for frame in container.decode(stream):
            if frame.time is not None and frame.time < start - 0.05:
                continue
            for out in resampler.resample(frame):
                arr = out.to_ndarray().reshape(-1)
                chunks.append(arr)
                got += len(arr)
            if seconds and got >= seconds * sr:
                break
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray().reshape(-1))
    audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
    if seconds:
        audio = audio[: int(seconds * sr)]
    audio = trim_silence(audio, sr)
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
    if peak > 0:
        audio = audio * min(4.0, 0.9 / peak)  # quiet microphones: bring the level up (never clip)
    target.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(target), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return len(audio) / sr


def trim_silence(audio: np.ndarray, sr: int, threshold_db: float = -45.0) -> np.ndarray:
    if not len(audio):
        return audio
    frame = int(0.02 * sr)
    n = len(audio) // frame
    if n == 0:
        return audio
    rms = np.sqrt(np.mean(audio[: n * frame].reshape(n, frame) ** 2, axis=1) + 1e-12)
    loud = np.nonzero(20 * np.log10(rms) > threshold_db)[0]
    if not len(loud):
        return audio
    a = max(0, (loud[0] - 5) * frame)
    b = min(len(audio), (loud[-1] + 6) * frame)
    return audio[a:b]


async def embed(ctx: JobContext, wavs: list[Path], start: float, span: float) -> list[list[float]]:
    if not rt.component_ready(COMPONENT):
        raise RuntimeError("Najpierw zainstaluj dodatek „Głos i avatar”.")
    out_dir = voice_dir(0).parent / "_jobs"
    result = await rt.run_worker(
        ctx,
        worker_script(),
        {"task": "embed", "wavs": [str(p) for p in wavs], "repo": MODEL_REPO},
        out_dir / f"embed_{int(time.time() * 1000)}.json",
        start,
        span,
        "Porównuję barwę głosu…",
    )
    return [e["embedding"] for e in result["embeddings"]]


def worker_script() -> Path:
    return Path(__file__).resolve().parent.parent / "workers" / "voice_worker.py"


async def verify_consent(
    ctx: JobContext, profile_id: int, voice: dict[str, Any], recording: Path
) -> dict[str, Any]:
    """Check the consent recording: the sentence was read (speech recognition) — then remember the voice."""
    pending = voice.get("pending") or {}
    if not pending.get("text"):
        raise ValueError("Najpierw wylosuj zdanie zgody.")
    folder = voice_dir(profile_id)
    wav = folder / "zgoda.wav"
    ctx.progress(0.05, "Przygotowuję nagranie…", force=True)
    seconds = await asyncio.to_thread(to_wav, recording, wav)
    if seconds < MIN_SAMPLE_S:
        raise ValueError(f"Nagranie jest za krótkie ({seconds:.0f} s) — przeczytaj całe zdanie spokojnie.")
    ctx.progress(0.15, "Sprawdzam, czy zdanie zostało przeczytane…", force=True)
    model = await asyncio.to_thread(asr_ready)
    heard = await asyncio.to_thread(asr.transcribe_file, wav, model, "pl", 2)
    ratio, codes_ok = text_match(pending["text"], heard, pending.get("code") or [])
    if ratio < TEXT_THRESHOLD or not codes_ok:
        raise ValueError(
            "Nie rozpoznałem całego zdania zgody (z kodem potwierdzenia). Nagraj je jeszcze raz, wyraźnie, "
            f"w cichym miejscu. Usłyszałem: „{heard[:160]}”"
        )
    async with ctx.llm():
        [emb] = await embed(ctx, [wav], 0.4, 0.5)
    reference = folder / "probka.wav"
    await asyncio.to_thread(shutil.copyfile, wav, reference)
    return {
        **voice,
        "pending": None,
        "consent": {
            "text": pending["text"],
            "heard": heard,
            "text_score": ratio,
            "verified_at": time.time(),
            "seconds": round(seconds, 1),
            "path": str(wav),
            "embedding": emb,
        },
        "reference": {
            "path": str(reference),
            "source": "consent",
            "similarity": 1.0,
            "seconds": round(seconds, 1),
        },
    }


async def set_reference(
    ctx: JobContext, profile_id: int, voice: dict[str, Any], src: Path, source: str, start: float = 0.0
) -> dict[str, Any]:
    """Another recording as the cloning sample — only if its voice matches the consent recording."""
    consent = voice.get("consent") or {}
    if not consent.get("embedding"):
        raise ValueError("Najpierw nagraj zgodę — bez niej nie klonuję głosu.")
    folder = voice_dir(profile_id)
    candidate = folder / "probka_nowa.wav"
    ctx.progress(0.1, "Przygotowuję próbkę…", force=True)
    seconds = await asyncio.to_thread(to_wav, src, candidate, start, SAMPLE_S)
    if seconds < MIN_SAMPLE_S:
        raise ValueError(f"W tym fragmencie jest za mało mowy ({seconds:.0f} s) — wybierz inny.")
    async with ctx.llm():
        [emb] = await embed(ctx, [candidate], 0.3, 0.6)
    score = similarity(emb, consent["embedding"])
    if score < MATCH_THRESHOLD:
        await asyncio.to_thread(candidate.unlink, missing_ok=True)
        raise ValueError(
            f"Głos w tej próbce nie pasuje do nagrania zgody (podobieństwo {score:.2f}, potrzeba "
            f"{MATCH_THRESHOLD:.2f}). Klonuję tylko głos osoby, która nagrała zgodę."
        )
    reference = folder / "probka.wav"
    await asyncio.to_thread(candidate.replace, reference)
    return {
        **voice,
        "reference": {
            "path": str(reference),
            "source": source,
            "similarity": score,
            "seconds": round(seconds, 1),
        },
    }


def ready(voice: dict[str, Any] | None) -> bool:
    v = voice or {}
    ref = Path((v.get("reference") or {}).get("path") or "")
    return bool((v.get("consent") or {}).get("verified_at")) and ref.is_file()


def public(voice: dict[str, Any] | None) -> dict[str, Any]:
    """What the UI may see (no embeddings)."""
    v = voice or {}
    consent = v.get("consent") or {}
    ref = v.get("reference") or {}
    pending = v.get("pending") or {}
    return {
        "pending": {"text": pending.get("text")} if pending.get("text") else None,
        "consent": {
            "verified_at": consent.get("verified_at"),
            "heard": consent.get("heard", ""),
            "text_score": consent.get("text_score"),
        }
        if consent.get("verified_at")
        else None,
        "reference": {
            "source": ref.get("source"),
            "similarity": ref.get("similarity"),
            "seconds": ref.get("seconds"),
        }
        if ref.get("path")
        else None,
        "lexicon": v.get("lexicon"),
        "settings": v.get("settings") or {},
        "ready": ready(v),
        "try": v.get("try"),  # the last typed-text try ("Voice" tab)
    }


def forget(profile_id: int) -> None:
    shutil.rmtree(get_settings().resolved_data_dir / "voice" / str(profile_id), ignore_errors=True)
