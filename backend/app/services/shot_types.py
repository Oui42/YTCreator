"""Shot types of the creator's videos: one key frame per shot → talking head, program, web page, graphic…

A vision model (Role.VISION, optional) labels the frames; without it simple picture rules give an approximate
answer (marked as such). Aggregation turns labelled shots into the visual style of the channel.
"""

from __future__ import annotations

import base64
import io
import statistics
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field

ShotKind = Literal["talking_head", "screen_program", "web_page", "graphic", "photo", "other"]
KINDS: tuple[ShotKind, ...] = ("talking_head", "screen_program", "web_page", "graphic", "photo", "other")
KIND_LABELS = {
    "talking_head": "gadająca głowa",
    "screen_program": "nagranie programu",
    "web_page": "strona / artykuł",
    "graphic": "grafika / plansza",
    "photo": "zdjęcie / ilustracja",
    "other": "inne",
}
MAX_SHOTS_PER_VIDEO = 40  # evenly sampled when a video has more shots
FRAME_WIDTH = 512  # sent to the vision model
MIN_SHOT_S = 0.6  # flashes are not shots worth labelling


class ShotLabel(BaseModel):
    kind: ShotKind
    pip: bool = False
    note: str = Field(default="", max_length=120)


@dataclass
class Shot:
    start: float
    end: float
    jpeg_b64: str = ""
    kind: str = "other"
    pip: bool = False
    note: str = ""
    method: str = "rules"  # rules | vision

    @property
    def length(self) -> float:
        return self.end - self.start

    def to_dict(self) -> dict[str, Any]:
        return {
            "start": round(self.start, 2),
            "end": round(self.end, 2),
            "kind": self.kind,
            "pip": self.pip,
            "note": self.note,
        }


def shot_bounds(cuts: list[float], duration: float) -> list[tuple[float, float]]:
    edges = [0.0, *[c for c in cuts if 0 < c < duration], duration]
    return [(a, b) for a, b in zip(edges, edges[1:], strict=False) if b - a >= MIN_SHOT_S]


def sample(bounds: list[tuple[float, float]], limit: int = MAX_SHOTS_PER_VIDEO) -> list[tuple[float, float]]:
    if len(bounds) <= limit:
        return bounds
    step = len(bounds) / limit
    return [bounds[int(i * step)] for i in range(limit)]


def keyframes(path: Path, bounds: list[tuple[float, float]]) -> list[Shot]:
    """One frame from the middle of every shot (blocking)."""
    import av

    shots: list[Shot] = []
    with av.open(str(path)) as c:
        stream = c.streams.video[0]
        tb = float(stream.time_base or 1 / 90000)
        for start, end in bounds:
            target = start + (end - start) / 2
            c.seek(int(target / tb), stream=stream, any_frame=False, backward=True)
            frame = None
            for f in c.decode(stream):
                frame = f
                if f.time is not None and f.time >= target - 0.05:
                    break
            if frame is None:
                continue
            img = frame.to_image()  # type: ignore[no-untyped-call]
            img = img.resize((FRAME_WIDTH, max(1, round(img.height * FRAME_WIDTH / img.width))))
            shot = Shot(start, end)
            shot.kind = rules_kind(np.asarray(img.convert("RGB")))
            buf = io.BytesIO()
            img.convert("RGB").save(buf, "JPEG", quality=80)
            shot.jpeg_b64 = base64.b64encode(buf.getvalue()).decode()
            shots.append(shot)
    return shots


def frame_features(rgb: np.ndarray) -> dict[str, float]:
    small = rgb[:: max(1, rgb.shape[0] // 90), :: max(1, rgb.shape[1] // 160)].astype(np.float32) / 255
    grey = small.mean(axis=2)
    gx = np.abs(np.diff(grey, axis=1))
    gy = np.abs(np.diff(grey, axis=0))
    edges = float(((gx[:-1, :] + gy[:, :-1]) > 0.18).mean())
    mx, mn = small.max(axis=2), small.min(axis=2)
    saturation = float(((mx - mn) / (mx + 1e-6)).mean())
    light = float((grey > 0.82).mean())
    quant = (small * 7).astype(np.int32)
    colours = len({tuple(p) for p in quant.reshape(-1, 3)[::3]})
    h, w = grey.shape
    centre = small[h // 5 : h * 4 // 5, w // 4 : w * 3 // 4]
    r, g, b = centre[..., 0], centre[..., 1], centre[..., 2]
    skin = float(((r > 0.35) & (r > g * 1.1) & (g > b) & (r - b > 0.08) & (r - b < 0.5)).mean())
    return {"edges": edges, "saturation": saturation, "light": light, "colours": colours, "skin": skin}


def rules_kind(rgb: np.ndarray) -> str:
    """Approximate shot type from picture statistics (used when no vision model is available)."""
    f = frame_features(rgb)
    if f["light"] > 0.45 and f["edges"] > 0.05:
        return "web_page"
    if f["skin"] > 0.12 and f["edges"] < 0.12:
        return "talking_head"
    if f["edges"] > 0.1 and f["saturation"] < 0.3:
        return "screen_program"
    if f["colours"] < 30:
        return "graphic"
    if f["skin"] > 0.06:
        return "talking_head"
    return "photo"


def _runs(shots: list[Shot], kind: str) -> list[float]:
    """Lengths of continuous stretches of one kind."""
    out: list[float] = []
    current = 0.0
    for s in shots:
        if s.kind == kind:
            current += s.length
        elif current:
            out.append(current)
            current = 0.0
    if current:
        out.append(current)
    return out


def _broll_runs(shots: list[Shot]) -> list[float]:
    """Lengths of stretches without the talking head (several b-roll shots in a row)."""
    out: list[float] = []
    current = 0.0
    for s in shots:
        if s.kind == "talking_head":
            if current:
                out.append(current)
            current = 0.0
        else:
            current += s.length
    if current:
        out.append(current)
    return out


def aggregate(videos: list[list[Shot]], method: str, model: str | None = None) -> dict[str, Any]:
    """Visual style of the channel from labelled shots of several videos."""
    all_shots = [s for v in videos for s in v]
    total = sum(s.length for s in all_shots) or 1.0
    shares = {k: round(sum(s.length for s in all_shots if s.kind == k) / total, 3) for k in KINDS}
    lengths = {
        k: round(statistics.median([s.length for s in all_shots if s.kind == k]), 1)
        for k in KINDS
        if any(s.kind == k for s in all_shots)
    }
    head_runs = [r for v in videos for r in _runs(v, "talking_head")]
    broll_runs = [r for v in videos for r in _broll_runs(v)]
    broll = [s for s in all_shots if s.kind != "talking_head"]
    seq: Counter[tuple[str, str, str]] = Counter()
    for v in videos:
        kinds = [s.kind for s in v]
        merged = [k for i, k in enumerate(kinds) if i == 0 or k != kinds[i - 1]]
        seq.update(zip(merged, merged[1:], merged[2:], strict=False))
    hook_shots = [s for v in videos for s in v if s.start < 30]
    hook_total = sum(min(s.end, 30) - s.start for s in hook_shots) or 1.0
    hook_head = sum(min(s.end, 30) - s.start for s in hook_shots if s.kind == "talking_head") / hook_total
    visual: dict[str, Any] = {
        "method": method,
        "model": model,
        "shots": len(all_shots),
        "shares": shares,
        "median_len_s": lengths,
        "head_run_s": round(statistics.median(head_runs), 1) if head_runs else None,
        "broll_len_s": round(statistics.median([s.length for s in broll]), 1) if broll else None,
        "broll_run_s": round(statistics.median(broll_runs), 1) if broll_runs else None,
        "pip_share": round(sum(1 for s in all_shots if s.pip) / max(1, len(all_shots)), 2),
        "hook_head_share": round(hook_head, 2),
        "sequences": [[*k, n] for k, n in seq.most_common(5)],
    }
    visual["description"] = describe(visual)
    return visual


def describe(v: dict[str, Any]) -> str:
    top = sorted(((k, s) for k, s in v["shares"].items() if s >= 0.05), key=lambda x: -x[1])
    parts = [
        "Film to głównie " + ", ".join(f"{KIND_LABELS[k]} ({round(s * 100)}%)" for k, s in top[:4]) + "."
    ]
    if v.get("head_run_s") and v.get("broll_len_s"):
        head, broll = _n(v["head_run_s"]), _n(v["broll_len_s"])
        parts.append(f"Prowadzący mówi zwykle ok. {head} s, potem przebitki po ok. {broll} s każda")
        if v.get("broll_run_s"):
            parts[-1] += f", razem ok. {_n(v['broll_run_s'])} s"
        parts[-1] += "."
    if v.get("pip_share", 0) >= 0.1:
        parts.append("Często widać prowadzącego w okienku na tle innego obrazu.")
    if v["method"] == "rules":
        parts.append("(Wynik przybliżony — bez modelu rozpoznawania obrazów.)")
    return " ".join(parts)


def _n(x: float) -> str:
    return f"{x:.1f}".replace(".", ",")
