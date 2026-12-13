"""Synthetic recordings for media tests: coloured shots (known cuts) and tone bursts (known speech/pauses)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

RATE = 16000


def make_talk_clip(
    path: Path,
    shots: list[float],
    speech: list[tuple[float, float]],
    fps: int = 10,
    size: tuple[int, int] = (160, 90),
) -> float:
    """Writes a video: `shots` are shot lengths (s); `speech` lists (start, end) of tone bursts."""
    import av

    duration = sum(shots)
    colours = [(220, 40, 40), (40, 200, 60), (40, 60, 220), (230, 220, 40), (200, 40, 200), (30, 200, 200)]
    w, h = size
    with av.open(str(path), "w") as out:
        v = out.add_stream("mpeg4", rate=fps)
        v.width, v.height, v.pix_fmt = w, h, "yuv420p"
        a = out.add_stream("pcm_s16le", rate=RATE)
        a.layout = "mono"
        bounds = np.cumsum(shots)
        for i in range(int(round(duration * fps))):
            t = i / fps
            shot = int(np.searchsorted(bounds, t, side="right"))
            arr = np.zeros((h, w, 3), dtype=np.uint8)
            arr[:] = colours[shot % len(colours)]
            arr[h // 3 : h // 2, (i % w) : (i % w) + 10] = 255  # a little motion inside the shot
            for packet in v.encode(av.VideoFrame.from_ndarray(arr, format="rgb24")):
                out.mux(packet)
        for packet in v.encode():
            out.mux(packet)
        t = np.arange(int(duration * RATE)) / RATE
        rng = np.random.default_rng(1)
        signal = rng.normal(0, 0.002, t.size)  # room noise
        for start, end in speech:
            m = (t >= start) & (t < end)
            signal[m] += 0.3 * np.sin(2 * np.pi * 220 * t[m]) * (0.6 + 0.4 * np.sin(2 * np.pi * 3 * t[m]))
        pcm = (np.clip(signal, -1, 1) * 32767).astype(np.int16)
        for k in range(0, pcm.size, 1024):
            frame = av.AudioFrame.from_ndarray(pcm[k : k + 1024].reshape(1, -1), format="s16", layout="mono")
            frame.sample_rate = RATE
            frame.pts = k
            for packet in a.encode(frame):
                out.mux(packet)
        for packet in a.encode():
            out.mux(packet)
    return duration
