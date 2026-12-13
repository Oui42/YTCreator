"""Application icon drawn with Pillow (no binary assets needed)."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ACCENT = (109, 74, 255, 255)  # #6d4aff
ICON_PATH = Path(__file__).resolve().parent / "assets" / "ytcreator.ico"


def draw_icon(size: int = 256) -> Image.Image:
    scale = 4  # draw large and downsample for smooth edges
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill=ACCENT)
    # play triangle, optically centred
    d.polygon([(s * 0.38, s * 0.28), (s * 0.38, s * 0.72), (s * 0.74, s * 0.50)], fill=(255, 255, 255, 255))
    return img.resize((size, size), Image.Resampling.LANCZOS)


def ensure_icon_file() -> Path:
    if not ICON_PATH.exists():
        ICON_PATH.parent.mkdir(parents=True, exist_ok=True)
        draw_icon(256).save(
            ICON_PATH, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
        )
    return ICON_PATH


if __name__ == "__main__":
    print(ensure_icon_file())
