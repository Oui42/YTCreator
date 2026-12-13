"""Thumbnail renderer (Pillow): a concept (headline, layout, palette) on a background → 1920x1080 image.

No AI here — the same concept can be re-rendered instantly after the creator edits the text.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

WIDTH, HEIGHT = 1920, 1080
PREVIEW = (640, 360)


@dataclass(frozen=True)
class Palette:
    label: str
    bg: tuple[str, str]  # gradient: top-left → bottom-right
    text: str
    accent: str
    band: str  # pill / band behind the subline


PALETTES: dict[str, Palette] = {
    "violet": Palette("fioletowa", ("#1a0f3c", "#6d4aff"), "#ffffff", "#ffd400", "#6d4aff"),
    "fire": Palette("ognista", ("#2b0a00", "#ff5a1f"), "#ffffff", "#ffe14d", "#e63900"),
    "ocean": Palette("morska", ("#031d3a", "#00a6d6"), "#ffffff", "#7cff6b", "#0077b6"),
    "neon": Palette("neonowa", ("#05010f", "#2a0a4a"), "#ffffff", "#39ff14", "#ff2bd6"),
    "contrast": Palette("żółto-czarna", ("#111111", "#2b2b2b"), "#ffffff", "#ffd400", "#ffd400"),
    "clean": Palette("jasna", ("#f4f4f6", "#d9dce3"), "#111111", "#e60023", "#111111"),
}

LAYOUTS: dict[str, str] = {
    "text_left": "napis po lewej, obraz po prawej",
    "text_right": "napis po prawej, obraz po lewej",
    "center": "duży napis na środku",
    "bottom_band": "obraz na całość, napis na pasku u dołu",
    "badge": "napis po lewej i plakietka w rogu (np. NOWOŚĆ)",
}

_FONT_FILES = [
    "seguibl.ttf",
    "ariblk.ttf",
    "impact.ttf",
    "segoeuib.ttf",
    "arialbd.ttf",
    "DejaVuSans-Bold.ttf",
]


def _font_dirs() -> list[Path]:
    dirs = [Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"]
    if local := os.environ.get("LOCALAPPDATA"):
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    if sys.platform != "win32":
        dirs += [Path("/usr/share/fonts"), Path("/Library/Fonts"), Path.home() / ".fonts"]
    return dirs


@lru_cache
def font_path() -> str | None:
    for name in _FONT_FILES:
        for d in _font_dirs():
            if (d / name).is_file():
                return str(d / name)
            if sys.platform != "win32" and d.is_dir():
                found = next(d.rglob(name), None)
                if found:
                    return str(found)
    return None


@lru_cache(maxsize=64)
def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = font_path()
    if path:
        return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def gradient(palette: Palette, size: tuple[int, int] = (WIDTH, HEIGHT)) -> Image.Image:
    w, h = size
    a, b = np.array(_hex(palette.bg[0]), dtype=np.float32), np.array(_hex(palette.bg[1]), dtype=np.float32)
    xs = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    ys = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    t = np.clip(xs * 0.65 + ys * 0.35, 0, 1)[..., None]
    arr = a * (1 - t) + b * t
    # soft light blob for depth
    cx, cy = 0.72 * w, 0.35 * h
    d = np.sqrt((np.arange(w)[None, :] - cx) ** 2 + (np.arange(h)[:, None] - cy) ** 2) / (0.6 * w)
    arr = arr + (np.clip(1 - d, 0, 1) ** 2 * 40)[..., None]
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def cover(img: Image.Image, size: tuple[int, int] = (WIDTH, HEIGHT), focus_x: float = 0.5) -> Image.Image:
    img = ImageOps.exif_transpose(img).convert("RGB")
    return ImageOps.fit(img, size, Image.Resampling.LANCZOS, centering=(focus_x, 0.4))


def _shade(img: Image.Image, side: str, strength: float = 0.85) -> Image.Image:
    """Darken one side (or the bottom / everything) so white text stays readable."""
    w, h = img.size
    xs = np.linspace(0, 1, w, dtype=np.float32)[None, :]
    ys = np.linspace(0, 1, h, dtype=np.float32)[:, None]
    if side == "left":
        mask = np.clip(1.25 - xs * 1.6, 0, 1) * np.ones_like(ys)
    elif side == "right":
        mask = np.clip(xs * 1.6 - 0.35, 0, 1) * np.ones_like(ys)
    elif side == "bottom":
        mask = np.clip(ys * 2.2 - 1.0, 0, 1) * np.ones_like(xs)
    else:  # all, with a vignette
        d = np.sqrt((xs - 0.5) ** 2 + (ys - 0.5) ** 2)
        mask = 0.45 + np.clip(d * 1.1, 0, 0.5)
    arr = np.asarray(img, dtype=np.float32) * (1 - strength * mask[..., None])
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB")


def _wrap(words: list[str], size: int, max_w: int, max_lines: int) -> list[list[str]] | None:
    font = _font(size)
    lines: list[list[str]] = [[]]
    for word in words:
        trial = " ".join([*lines[-1], word])
        if font.getlength(trial) <= max_w or not lines[-1]:
            lines[-1].append(word)
            if font.getlength(" ".join(lines[-1])) > max_w:
                return None  # one word wider than the box
        else:
            lines.append([word])
    return lines if len(lines) <= max_lines else None


def block_metrics(lines: list[list[str]], size: int) -> tuple[int, int]:
    """(offset from the drawing origin to the top of the visible glyphs, visible height) for a text block,
    measured on the real glyphs — accents like Ś/Ł and the outline included."""
    font = _font(size)
    stroke = max(4, size // 14)
    first = font.getbbox(" ".join(lines[0]), anchor="la", stroke_width=stroke)
    last = font.getbbox(" ".join(lines[-1]), anchor="la", stroke_width=stroke)
    top = int(first[1])
    bottom = int((len(lines) - 1) * size * 1.08 + last[3])
    return top, bottom - top


def fit_text(
    text: str, box: tuple[int, int], max_lines: int = 3, max_size: int = 260
) -> tuple[int, list[list[str]]]:
    """Largest font size at which the text fits the box (width, height)."""
    words = text.split()
    lo, hi, best = 40, max_size, (40, [words])
    while lo <= hi:
        mid = (lo + hi) // 2
        lines = _wrap(words, mid, box[0], max_lines)
        if lines is not None and block_metrics(lines, mid)[1] <= box[1]:
            best = (mid, lines)
            lo = mid + 2
        else:
            hi = mid - 2
    return best


def _line_x(x0: int, box_w: int, width: float, align: str) -> float:
    if align == "center":
        return x0 + (box_w - width) / 2
    return x0 + box_w - width if align == "right" else x0


def _draw_lines(
    canvas: Image.Image,
    lines: list[list[str]],
    size: int,
    origin: tuple[int, int],
    align: str,
    box_w: int,
    color: str,
    accent: str,
    accent_word: str,
) -> int:
    """Draw words line by line (the accent word in its own colour) with a thick outline and a soft shadow."""
    font = _font(size)
    stroke = max(4, size // 14)
    line_h = int(size * 1.08)
    key = accent_word.strip().lower()
    outline = "#ffffff" if _readable_on(color) == "#ffffff" else "#000000"  # dark text → light outline
    placed: list[tuple[float, int, str, str]] = []  # x, y, word, colour
    top, visible_h = block_metrics(lines, size)
    y = origin[1] - top  # origin is the top of the visible glyphs
    for line in lines:
        x = _line_x(origin[0], box_w, font.getlength(" ".join(line)), align)
        for word in line:
            fill = accent if key and word.strip(".,!?:;").lower() == key else color
            placed.append((x, y, word, fill))
            x += font.getlength(word + " ")
        y += line_h
    shadow = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for x, wy, word, _ in placed:
        sd.text(
            (x + size * 0.05, wy + size * 0.07), word, font=font, fill=(0, 0, 0, 120), stroke_width=stroke
        )
    shadow = shadow.filter(ImageFilter.GaussianBlur(size / 18))
    canvas.paste(shadow, (0, 0), shadow)
    draw = ImageDraw.Draw(canvas)
    for x, wy, word, fill in placed:
        draw.text((x, wy), word, font=font, fill=fill, stroke_width=stroke, stroke_fill=outline)
    return origin[1] + visible_h  # bottom of the visible text


def _pill(
    canvas: Image.Image, text: str, xy: tuple[int, int], size: int, bg: str, fg: str, align: str
) -> None:
    font = _font(size)
    draw = ImageDraw.Draw(canvas)
    w = int(font.getlength(text))
    pad_x, pad_y = size // 2, size // 4
    x, y = xy
    if align == "right":
        x -= w + 2 * pad_x
    elif align == "center":
        x -= (w + 2 * pad_x) // 2
    draw.rounded_rectangle((x, y, x + w + 2 * pad_x, y + size + 2 * pad_y), radius=size // 3, fill=bg)
    draw.text((x + pad_x, y + pad_y - size * 0.08), text, font=font, fill=fg)


def _readable_on(bg: str) -> str:
    r, g, b = _hex(bg)
    return "#111111" if (0.299 * r + 0.587 * g + 0.114 * b) > 150 else "#ffffff"


def render(concept: dict[str, Any], background: Image.Image | None) -> Image.Image:
    """Concept keys: headline, subline, accent_word, layout, palette, badge, uppercase."""
    palette = PALETTES.get(str(concept.get("palette")), PALETTES["violet"])
    layout = str(concept.get("layout") or "text_left")
    if layout not in LAYOUTS:
        layout = "text_left"
    headline = str(concept.get("headline") or "").strip() or "TYTUŁ"
    if concept.get("uppercase", True):
        headline = headline.upper()
    subline = str(concept.get("subline") or "").strip()
    accent_word = str(concept.get("accent_word") or "").strip()
    has_image = background is not None

    if has_image:
        assert background is not None
        focus = {"text_left": 0.75, "badge": 0.75, "text_right": 0.25}.get(layout, 0.5)
        canvas = cover(background, focus_x=focus)
        side = {"text_left": "left", "badge": "left", "text_right": "right", "bottom_band": "bottom"}.get(
            layout, "all"
        )
        canvas = _shade(canvas, side, 0.82 if side != "all" else 0.6)
    else:
        canvas = gradient(palette)
    text_color = palette.text if not has_image or palette.text != "#111111" else "#ffffff"

    margin = 90
    if layout in ("text_left", "text_right", "badge"):
        box = (int(WIDTH * 0.56), int(HEIGHT * 0.62))
        x = margin if layout != "text_right" else WIDTH - margin - box[0]
        align = "right" if layout == "text_right" else "left"
        size, lines = fit_text(headline, box)
        block_h = block_metrics(lines, size)[1] + (int(size * 0.75) if subline else 0)
        y = max(margin, (HEIGHT - block_h) // 2)
        end = _draw_lines(canvas, lines, size, (x, y), align, box[0], text_color, palette.accent, accent_word)
        if subline:
            sub_x = x if align == "left" else x + box[0]
            _pill(
                canvas,
                subline.upper(),
                (sub_x, end + size // 6),
                max(48, size // 2),
                palette.band,
                _readable_on(palette.band),
                align,
            )
    elif layout == "center":
        box = (WIDTH - 2 * margin, int(HEIGHT * 0.6))
        size, lines = fit_text(headline, box, max_lines=2, max_size=300)
        block_h = block_metrics(lines, size)[1] + (int(size * 0.5) if subline else 0)
        y = (HEIGHT - block_h) // 2
        end = _draw_lines(
            canvas, lines, size, (margin, y), "center", box[0], text_color, palette.accent, accent_word
        )
        if subline:
            _pill(
                canvas,
                subline.upper(),
                (WIDTH // 2, end + size // 8),
                max(48, size // 3),
                palette.band,
                _readable_on(palette.band),
                "center",
            )
    else:  # bottom_band
        band_h = int(HEIGHT * 0.34)
        draw = ImageDraw.Draw(canvas)
        if not has_image:
            draw.rectangle((0, HEIGHT - band_h, WIDTH, HEIGHT), fill=palette.band)
        box = (WIDTH - 2 * margin, band_h - 60)
        size, lines = fit_text(headline, box, max_lines=2, max_size=200)
        block_h = block_metrics(lines, size)[1]
        y = HEIGHT - band_h + (band_h - block_h) // 2
        _draw_lines(
            canvas, lines, size, (margin, y), "center", box[0], "#ffffff", palette.accent, accent_word
        )
        if subline:
            _pill(
                canvas,
                subline.upper(),
                (margin, margin),
                64,
                palette.accent,
                _readable_on(palette.accent),
                "left",
            )

    badge = str(concept.get("badge") or "").strip()
    if layout == "badge" or badge:
        text = (badge or "NOWOŚĆ").upper()
        _badge(canvas, text, palette)
    return canvas


def _badge(canvas: Image.Image, text: str, palette: Palette) -> None:
    size = 70
    font = _font(size)
    w = int(font.getlength(text)) + 80
    h = size + 50
    tag = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(tag)
    d.rounded_rectangle((0, 0, w - 1, h - 1), radius=22, fill=palette.accent, outline="#000000", width=6)
    d.text((40, 16), text, font=font, fill=_readable_on(palette.accent))
    tag = tag.rotate(6, expand=True, resample=Image.Resampling.BICUBIC)
    canvas.paste(tag, (WIDTH - tag.width - 70, 60), tag)


def sharpness(img: Image.Image) -> float:
    """Variance of a Laplacian-like filter — higher means a sharper frame."""
    g = np.asarray(img.convert("L").resize((480, 270)), dtype=np.float32)
    lap = 4 * g[1:-1, 1:-1] - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    return float(lap.var())


def video_frame(path: Path, time_s: float | None = None, candidates: int = 7) -> tuple[Image.Image, float]:
    """A frame from a local video: at `time_s`, or the sharpest of several evenly spaced frames."""
    import av

    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        duration = float(container.duration / 1_000_000) if container.duration else 0.0
        times = (
            [time_s]
            if time_s is not None
            else [duration * (i + 1) / (candidates + 1) for i in range(candidates)]
        )
        best: tuple[float, Image.Image, float] | None = None
        for t in times:
            container.seek(int(max(0.0, t) * 1_000_000), any_frame=False, backward=True)
            for frame in container.decode(stream):
                if frame.time is None or frame.time >= t - 0.05:
                    img: Image.Image = frame.to_image()  # type: ignore[no-untyped-call]
                    score = sharpness(img) if time_s is None else 0.0
                    if best is None or score > best[0]:
                        best = (score, img, float(frame.time or t))
                    break
    if best is None:
        raise ValueError("Nie udało się odczytać klatki z nagrania.")
    return best[1], best[2]


def preview(img: Image.Image) -> Image.Image:
    return img.resize(PREVIEW, Image.Resampling.LANCZOS)


def ensure_rgb(img: Image.Image) -> Image.Image:
    return img if img.mode == "RGB" else img.convert("RGB")
