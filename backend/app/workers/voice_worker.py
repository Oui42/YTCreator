"""Voice worker (stage 7) — runs in the AI add-on's own Python (PyTorch + Chatterbox), not in the program.

Standalone on purpose: no imports from the app. Reads a JSON job file and prints one JSON object per line on
stdout: {"progress": 0..1, "message": ...}, then {"done": {...}} or {"error": ...}. Exits when done, which
frees all GPU memory.

Tasks:
- "embed": speaker embeddings of recordings (the creator's voice check: consent vs reference sample);
- "tts": the voice-over — every chunk read in the creator's voice (Chatterbox Multilingual, voice cloned from
  the reference sample), checked for a plausible length (retried with another seed when the model rambles or
  cuts off), joined with the given pauses, loudness-normalised, saved as 48 kHz WAV.
"""

from __future__ import annotations

import json
import sys
import time
import traceback
from pathlib import Path
from typing import Any

OUT_SR = 48_000
TARGET_LUFS = -16.0
CHARS_PER_S = 14.0  # typical Polish reading pace, for the length check
MAX_TRIES = 3


def emit(**data: object) -> None:
    print(json.dumps(data), flush=True)


def _load_audio(path: str, sr: int) -> Any:
    import librosa

    wav, _ = librosa.load(path, sr=sr, mono=True)
    return wav


def embed(job: dict[str, Any]) -> dict[str, Any]:
    import numpy as np
    import torch
    from chatterbox.models.voice_encoder import VoiceEncoder
    from huggingface_hub import hf_hub_download

    device = "cuda" if torch.cuda.is_available() else "cpu"
    ve = VoiceEncoder()
    ve_path = hf_hub_download(job.get("repo", "ResembleAI/chatterbox"), "ve.pt")
    ve.load_state_dict(torch.load(ve_path, map_location=device, weights_only=True))
    ve.to(device).eval()
    out = []
    for i, path in enumerate(job["wavs"]):
        emit(progress=0.1 + 0.8 * i / max(1, len(job["wavs"])), message="embedding")
        wav = _load_audio(path, 16_000)
        emb = ve.embeds_from_wavs([wav], sample_rate=16_000, as_spk=True)
        out.append(
            {
                "path": path,
                "embedding": np.asarray(emb, dtype=float).round(5).tolist(),
                "seconds": len(wav) / 16_000,
            }
        )
    return {"embeddings": out}


def _plausible(seconds: float, text: str) -> bool:
    expected = max(0.8, len(text) / CHARS_PER_S)
    return 0.45 * expected <= seconds <= 2.3 * expected + 1.0


def _trim(wav: Any, sr: int) -> Any:
    import librosa

    trimmed, _ = librosa.effects.trim(wav, top_db=40, frame_length=1024, hop_length=256)
    pad = int(0.04 * sr)
    return trimmed if len(trimmed) else wav[:pad]


def tts(job: dict[str, Any]) -> dict[str, Any]:
    import librosa
    import numpy as np
    import pyloudnorm
    import soundfile as sf
    import torch
    from chatterbox.mtl_tts import ChatterboxMultilingualTTS

    device = "cuda" if torch.cuda.is_available() else "cpu"
    emit(progress=0.01, message="Wczytuję model głosu…")
    model = ChatterboxMultilingualTTS.from_pretrained(device=device, t3_model=job.get("t3_model", "v3"))
    model.prepare_conditionals(job["reference"], exaggeration=float(job.get("exaggeration", 0.5)))
    out_dir = Path(job["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks = job["chunks"]
    pieces: list[Any] = []
    timings: list[dict[str, Any]] = []
    t = 0.0
    started = time.time()
    for i, ch in enumerate(chunks):
        done = i / max(1, len(chunks))
        left = (time.time() - started) / done * (1 - done) if done > 0.05 else None
        msg = f"Czytam fragment {i + 1} z {len(chunks)}…" + (
            f" (zostało ok. {int(left // 60) + 1} min)" if left else ""
        )
        emit(progress=0.03 + 0.92 * done, message=msg)
        best = None
        for attempt in range(MAX_TRIES):
            torch.manual_seed(int(job.get("seed", 7)) + 1000 * attempt + i)
            wav = model.generate(
                ch["spoken"],
                language_id=job.get("language", "pl"),
                exaggeration=float(job.get("exaggeration", 0.5)),
                cfg_weight=float(job.get("cfg_weight", 0.5)),
                temperature=float(job.get("temperature", 0.8)),
            )
            audio = _trim(wav.squeeze(0).numpy().astype(np.float32), model.sr)
            seconds = len(audio) / model.sr
            best = audio if best is None else best
            if _plausible(seconds, ch["spoken"]):
                best = audio
                break
        assert best is not None
        audio = librosa.resample(best, orig_sr=model.sr, target_sr=OUT_SR)
        seconds = len(audio) / OUT_SR
        timings.append({"n": ch["n"], "start": round(t, 3), "end": round(t + seconds, 3)})
        pieces.append(audio)
        pause = float(ch.get("pause_after", 0.4))
        pieces.append(np.zeros(int(pause * OUT_SR), dtype=np.float32))
        t += seconds + pause
    full = np.concatenate(pieces) if pieces else np.zeros(OUT_SR, dtype=np.float32)
    meter = pyloudnorm.Meter(OUT_SR)
    try:
        loud = meter.integrated_loudness(full)
        if np.isfinite(loud):
            full = pyloudnorm.normalize.loudness(full, loud, TARGET_LUFS)
    except ValueError:
        pass
    full = np.clip(full, -0.99, 0.99)
    target = out_dir / job.get("name", "lektor.wav")
    sf.write(str(target), full, OUT_SR, subtype="PCM_16")
    emit(progress=1.0, message="Gotowe")
    return {"path": str(target), "duration": round(len(full) / OUT_SR, 3), "timings": timings, "sr": OUT_SR}


TASKS = {"embed": embed, "tts": tts}


if __name__ == "__main__":
    try:
        job = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
        emit(done=TASKS[job["task"]](job))
    except Exception as exc:  # report to the program instead of a bare traceback
        emit(error=f"{type(exc).__name__}: {exc}", trace=traceback.format_exc()[-3000:])
        sys.exit(1)
