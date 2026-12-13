"""Local analysis of video files with PyAV (bundled, no ffmpeg needed): media info, cuts, speech pauses."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np

CUT_MIN_DIFF = 0.12  # mean absolute RGB difference of two 64×36 frames (0..1) that may be a cut
CUT_RATIO = 3.0  # …and it must be this many times above the recent typical difference
CUT_MIN_GAP_S = 0.4  # two cuts closer than this are one cut (flashes, fast motion)
HOP_S = 0.02  # audio energy window
MIN_PAUSE_S = 0.15


@dataclass
class MediaInfo:
    duration: float
    width: int
    height: int
    fps: float
    fps_num: int
    fps_den: int
    has_audio: bool
    sample_rate: int
    channels: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def probe(path: Path) -> MediaInfo:
    import av

    c = av.open(str(path))
    try:
        v = c.streams.video[0] if c.streams.video else None
        a = c.streams.audio[0] if c.streams.audio else None
        duration = float(c.duration / 1_000_000) if c.duration else 0.0
        rate = Fraction(v.average_rate) if v is not None and v.average_rate else Fraction(25, 1)
        return MediaInfo(
            duration=duration,
            width=int(v.codec_context.width) if v is not None else 0,
            height=int(v.codec_context.height) if v is not None else 0,
            fps=float(rate),
            fps_num=rate.numerator,
            fps_den=rate.denominator,
            has_audio=a is not None,
            sample_rate=int(a.codec_context.sample_rate or 48000) if a is not None else 0,
            channels=int(a.codec_context.channels or 1) if a is not None else 0,
        )
    finally:
        c.close()


def detect_cuts(
    path: Path, max_seconds: float | None = None, progress: Callable[[float], None] | None = None
) -> tuple[list[float], float]:
    """Times (s) of hard cuts between shots, and the analysed duration."""
    import av

    cuts: list[float] = []
    recent: list[float] = []
    prev: np.ndarray | None = None
    last_t = 0.0
    with av.open(str(path)) as c:
        stream = c.streams.video[0]
        stream.thread_type = "AUTO"
        total = float(c.duration / 1_000_000) if c.duration else 0.0
        limit = min(total, max_seconds) if max_seconds and total else (max_seconds or total)
        for frame in c.decode(stream):
            t = float(frame.time or 0.0)
            if limit and t > limit:
                break
            small = frame.reformat(width=64, height=36, format="rgb24").to_ndarray().astype(np.float32) / 255
            if prev is not None and prev.shape == small.shape:
                diff = float(np.abs(small - prev).mean())
                typical = float(np.median(recent)) if recent else 0.0
                is_cut = diff > CUT_MIN_DIFF and diff > CUT_RATIO * max(typical, 0.01)
                if is_cut and (not cuts or t - cuts[-1] >= CUT_MIN_GAP_S):
                    cuts.append(round(t, 3))
                recent = [*recent[-14:], diff]
            prev = small
            last_t = t
            if progress and limit and int(t * 2) != int((t - 0.04) * 2):
                progress(min(1.0, t / limit))
    return cuts, last_t


def audio_energy(path: Path, max_seconds: float | None = None) -> np.ndarray:
    """RMS energy (dBFS) of mono 16 kHz audio in HOP_S windows."""
    import av

    rate = 16000
    hop = int(rate * HOP_S)
    chunks: list[np.ndarray] = []
    with av.open(str(path)) as c:
        if not c.streams.audio:
            return np.zeros(0, dtype=np.float32)
        stream = c.streams.audio[0]
        resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
        got = 0
        for frame in c.decode(stream):
            for out in resampler.resample(frame):
                arr = out.to_ndarray().reshape(-1).astype(np.float32)
                chunks.append(arr)
                got += arr.size
            if max_seconds and got > max_seconds * rate:
                break
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray().reshape(-1).astype(np.float32))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    samples = np.concatenate(chunks)
    n = samples.size // hop
    frames = samples[: n * hop].reshape(n, hop)
    rms = np.sqrt((frames**2).mean(axis=1) + 1e-12)
    return (20 * np.log10(rms + 1e-9)).astype(np.float32)


def speech_mask(db: np.ndarray) -> np.ndarray:
    """True where someone is speaking: adaptive threshold between the noise floor and the speech level."""
    if db.size == 0:
        return np.zeros(0, dtype=bool)
    floor = float(np.percentile(db, 10))
    loud = float(np.percentile(db, 90))
    threshold = max(floor + 0.35 * (loud - floor), -50.0)
    mask = db > threshold
    # close tiny gaps inside words (< 80 ms) and drop clicks (< 60 ms)
    mask = _fill_runs(mask, False, int(0.08 / HOP_S))
    return _fill_runs(mask, True, int(0.06 / HOP_S))


def _fill_runs(mask: np.ndarray, value: bool, max_len: int) -> np.ndarray:
    out = mask.copy()
    n = len(mask)
    i = 0
    while i < n:
        if mask[i] == value:
            j = i
            while j < n and mask[j] == value:
                j += 1
            if j - i <= max_len and i > 0 and j < n:
                out[i:j] = not value
            i = j
        else:
            i += 1
    return out


def speech_segments(mask: np.ndarray) -> list[tuple[float, float]]:
    """(start, end) seconds of continuous speech."""
    segs: list[tuple[float, float]] = []
    i, n = 0, len(mask)
    while i < n:
        if mask[i]:
            j = i
            while j < n and mask[j]:
                j += 1
            segs.append((round(i * HOP_S, 3), round(j * HOP_S, 3)))
            i = j
        else:
            i += 1
    return segs


def pauses(segments: list[tuple[float, float]]) -> list[float]:
    """Lengths of silences between speech segments (leading/trailing silence excluded)."""
    out = []
    for (_, end), (start, _) in zip(segments, segments[1:], strict=False):
        gap = start - end
        if gap >= MIN_PAUSE_S:
            out.append(round(gap, 3))
    return out
