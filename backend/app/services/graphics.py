"""B-roll graphics drawn without AI: infographics, title cards, lower thirds and the source bar (1920×1080).

Every element is a plain dict spec (filled by the planner's LLM or by the creator) → PNG. Full-screen elements
are opaque; overlays (lower third) keep transparency so Premiere shows the recording underneath.
"""

from __future__ import annotations

from typing import Any

from PIL import Image, ImageDraw, ImageFilter

from app.services.thumbs import HEIGHT, PALETTES, WIDTH, Palette, _font, _hex, gradient

GRAPHIC_KINDS = {
    "big_number": "duża liczba",
    "compare": "porównanie A vs B",
    "steps": "lista kroków",
    "bar_chart": "wykres słupkowy",
    "timeline": "oś czasu",
    "quote": "cytat",
    "section_card": "plansza sekcji",
    "lower_third": "podpis (pasek u dołu)",
}
OVERLAY_KINDS = {"lower_third"}
MARGIN = 140


def _palette(spec: dict[str, Any]) -> Palette:
    return PALETTES.get(str(spec.get("palette") or "violet"), PALETTES["violet"])


def _text_w(draw: ImageDraw.ImageDraw, text: str, size: int) -> float:
    return float(draw.textlength(text, font=_font(size)))


def _fit_size(draw: ImageDraw.ImageDraw, text: str, max_w: float, start: int, minimum: int = 28) -> int:
    size = start
    while size > minimum and _text_w(draw, text, size) > max_w:
        size -= 4
    return size


def _wrap(draw: ImageDraw.ImageDraw, text: str, size: int, max_w: float, max_lines: int = 3) -> list[str]:
    lines: list[str] = []
    current = ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and _text_w(draw, trial, size) > max_w:
            lines.append(current)
            current = word
        else:
            current = trial
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(".,;:") + "…"
    return lines


def _shadow_text(canvas: Image.Image, xy: tuple[float, float], text: str, size: int, fill: str) -> None:
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((xy[0] + 4, xy[1] + 6), text, font=_font(size), fill=(0, 0, 0, 150))
    canvas.alpha_composite(layer.filter(ImageFilter.GaussianBlur(8)))
    ImageDraw.Draw(canvas).text(xy, text, font=_font(size), fill=fill)


def _title(canvas: Image.Image, text: str, p: Palette, y: int = 110) -> int:
    if not text:
        return y
    draw = ImageDraw.Draw(canvas)
    size = _fit_size(draw, text, WIDTH - 2 * MARGIN, 84)
    _shadow_text(canvas, (MARGIN, y), text, size, p.text)
    bar_y = y + int(size * 1.25)
    draw.rounded_rectangle((MARGIN, bar_y, MARGIN + 160, bar_y + 12), 6, fill=p.accent)
    return bar_y + 70


def _num(value: Any) -> float:
    try:
        return float(str(value).replace(",", ".").replace(" ", ""))
    except ValueError:
        return 0.0


def render(spec: dict[str, Any]) -> Image.Image:
    kind = str(spec.get("kind", "section_card"))
    p = _palette(spec)
    if kind in OVERLAY_KINDS:
        canvas = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    else:
        canvas = gradient(p).convert("RGBA")
    draw_fn = {
        "big_number": _big_number,
        "compare": _compare,
        "steps": _steps,
        "bar_chart": _bar_chart,
        "timeline": _timeline,
        "quote": _quote,
        "section_card": _section_card,
        "lower_third": _lower_third,
    }.get(kind, _section_card)
    draw_fn(canvas, spec, p)
    if spec.get("source") and kind not in OVERLAY_KINDS:
        source_bar(canvas, str(spec["source"]))
    return canvas


def _big_number(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    draw = ImageDraw.Draw(canvas)
    value = str(spec.get("value", ""))[:14]
    size = _fit_size(draw, value, WIDTH - 2 * MARGIN, 360, 120)
    w = _text_w(draw, value, size)
    y = 250
    _shadow_text(canvas, ((WIDTH - w) / 2, y), value, size, p.accent)
    label = str(spec.get("label", ""))
    y += int(size * 1.15)
    for line in _wrap(draw, label, 72, WIDTH - 2 * MARGIN, 2):
        lw = _text_w(draw, line, 72)
        _shadow_text(canvas, ((WIDTH - lw) / 2, y), line, 72, p.text)
        y += 92
    caption = str(spec.get("caption", ""))
    if caption:
        cw = _text_w(draw, caption, 40)
        draw.text(((WIDTH - cw) / 2, y + 20), caption, font=_font(40), fill=p.text)


def _panel(canvas: Image.Image, box: tuple[float, float, float, float], alpha: int = 100) -> None:
    """Semi-transparent dark card (drawn on a layer so it blends with the background)."""
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).rounded_rectangle(box, 28, fill=(0, 0, 0, alpha))
    canvas.alpha_composite(layer)


def _compare(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    y0 = _title(canvas, str(spec.get("title", "")), p)
    draw = ImageDraw.Draw(canvas)
    gap = 160
    col_w = (WIDTH - 2 * MARGIN - gap) // 2
    area_top, area_bottom = max(y0, 140), HEIGHT - 130
    name_size, point_size = 72, 52
    sides = []
    for key in ("left", "right"):
        name = _wrap(draw, str(spec.get(key, "A" if key == "left" else "B")), name_size, col_w - 100, 3)
        points = [
            _wrap(draw, str(x), point_size, col_w - 150, 2) for x in (spec.get(f"{key}_points") or [])[:5]
        ]
        sides.append((name, points))

    def content_h(name: list[str], points: list[list[str]]) -> int:
        return int(len(name) * name_size * 1.2 + 30 + sum(len(pt) * point_size * 1.25 + 24 for pt in points))

    inner = max(content_h(*side) for side in sides)
    panel_h = min(area_bottom - area_top, max(320, inner + 100))
    top = area_top + (area_bottom - area_top - panel_h) // 2
    for i in range(2):
        x = MARGIN + i * (col_w + gap)
        _panel(canvas, (x, top, x + col_w, top + panel_h))
    draw = ImageDraw.Draw(canvas)
    for i, (name, points) in enumerate(sides):
        x = MARGIN + i * (col_w + gap)
        y = top + 50
        for line in name:
            draw.text((x + 50, y), line, font=_font(name_size), fill=p.accent if i == 0 else p.text)
            y += int(name_size * 1.2)
        y += 30
        for lines in points:
            for j, line in enumerate(lines):
                if j == 0:
                    draw.ellipse((x + 56, y + 20, x + 78, y + 42), fill=p.accent)
                draw.text((x + 100, y), line, font=_font(point_size), fill=p.text)
                y += int(point_size * 1.25)
            y += 24
    vs = "VS"
    vw = _text_w(draw, vs, 64)
    cx, cy = WIDTH / 2, top + panel_h / 2
    draw.ellipse((cx - 66, cy - 66, cx + 66, cy + 66), fill=p.accent)
    draw.text((cx - vw / 2, cy - 40), vs, font=_font(64), fill=_hex_to_text(p.accent))


def _hex_to_text(colour: str) -> str:
    r, g, b = _hex(colour)
    return "#111111" if 0.299 * r + 0.587 * g + 0.114 * b > 150 else "#ffffff"


def _steps(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    title = str(spec.get("title", ""))
    items = [str(x) for x in spec.get("items") or []][:6]
    draw = ImageDraw.Draw(canvas)
    row_h = 150 if len(items) <= 3 else max(100, (HEIGHT - 380) // max(1, len(items)))
    size = 64 if len(items) <= 3 else min(56, int(row_h * 0.45))
    block = (int(110 * 1.25) + 70 if title else 0) + row_h * len(items)
    y = max(90, (HEIGHT - block) // 2 - 20)  # the whole list sits in the middle of the frame
    y = _title(canvas, title, p, y) if title else y
    for i, item in enumerate(items):
        cy = y + i * row_h
        r = int(min(row_h, 130) * 0.36)
        draw.ellipse((MARGIN, cy, MARGIN + 2 * r, cy + 2 * r), fill=p.accent)
        n = str(i + 1)
        nw = _text_w(draw, n, int(r * 1.1))
        draw.text(
            (MARGIN + r - nw / 2, cy + r * 0.32), n, font=_font(int(r * 1.1)), fill=_hex_to_text(p.accent)
        )
        line = _wrap(draw, item, size, WIDTH - 2 * MARGIN - 3 * r, 1)[0] if item else ""
        draw.text((MARGIN + 3 * r, cy + r - size * 0.62), line, font=_font(size), fill=p.text)


def _bar_chart(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    y0 = _title(canvas, str(spec.get("title", "")), p)
    draw = ImageDraw.Draw(canvas)
    bars = [(str(b.get("label", "")), _num(b.get("value"))) for b in (spec.get("bars") or [])][:8]
    if not bars:
        return
    unit = str(spec.get("unit", ""))
    top = max(v for _, v in bars) or 1.0
    label_w = max(_text_w(draw, lbl, 44) for lbl, _ in bars) + 40
    label_w = min(label_w, 560)
    area_w = WIDTH - 2 * MARGIN - label_w - 220
    row_h = min(120, (HEIGHT - y0 - 140) // len(bars))
    for i, (label, value) in enumerate(bars):
        y = y0 + i * row_h
        draw.text(
            (MARGIN, y + row_h * 0.2), _wrap(draw, label, 44, label_w - 20, 1)[0], font=_font(44), fill=p.text
        )
        w = max(8, int(area_w * value / top))
        x = MARGIN + label_w
        draw.rounded_rectangle((x, y + row_h * 0.15, x + w, y + row_h * 0.8), 12, fill=p.accent)
        text = f"{value:g} {unit}".strip().replace(".", ",")
        draw.text((x + w + 24, y + row_h * 0.2), text, font=_font(44), fill=p.text)


def _timeline(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    y0 = _title(canvas, str(spec.get("title", "")), p)
    draw = ImageDraw.Draw(canvas)
    events = [(str(e.get("date", "")), str(e.get("text", ""))) for e in (spec.get("events") or [])][:6]
    if not events:
        return
    line_y = (y0 + HEIGHT) // 2 - 40
    draw.rounded_rectangle((MARGIN, line_y - 6, WIDTH - MARGIN, line_y + 6), 6, fill=p.text)
    step = (WIDTH - 2 * MARGIN) / max(1, len(events))
    col_w = step - 30
    for i, (date, text) in enumerate(events):
        cx = MARGIN + step * (i + 0.5)
        draw.ellipse((cx - 24, line_y - 24, cx + 24, line_y + 24), fill=p.accent)
        dsize = _fit_size(draw, date, col_w, 52)
        dw = _text_w(draw, date, dsize)
        draw.text((cx - dw / 2, line_y - 50 - dsize * 1.2), date, font=_font(dsize), fill=p.accent)
        y = line_y + 60
        for line in _wrap(draw, text, 34, col_w, 4):
            lw = _text_w(draw, line, 34)
            draw.text((cx - lw / 2, y), line, font=_font(34), fill=p.text)
            y += 44


def _quote(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    draw = ImageDraw.Draw(canvas)
    draw.text((MARGIN - 10, 20), "„", font=_font(260), fill=p.accent)
    text = str(spec.get("text", ""))
    size = 76
    lines = _wrap(draw, text, size, WIDTH - 2 * MARGIN - 80, 5)
    while len(lines) >= 5 and size > 44:
        size -= 6
        lines = _wrap(draw, text, size, WIDTH - 2 * MARGIN - 80, 5)
    y = 400
    for line in lines:
        _shadow_text(canvas, (MARGIN + 60, y), line, size, p.text)
        y += int(size * 1.3)
    author = str(spec.get("author", ""))
    if author:
        draw.text((MARGIN + 60, y + 30), f"— {author}", font=_font(48), fill=p.accent)


def _section_card(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    draw = ImageDraw.Draw(canvas)
    number = str(spec.get("number", ""))
    title = str(spec.get("title", ""))
    y = 360
    if number:
        draw.text((MARGIN, y - 140), number, font=_font(120), fill=p.accent)
    size = 110
    lines = _wrap(draw, title, size, WIDTH - 2 * MARGIN, 3)
    while len(lines) == 3 and size > 70:
        size -= 8
        lines = _wrap(draw, title, size, WIDTH - 2 * MARGIN, 3)
    for line in lines:
        _shadow_text(canvas, (MARGIN, y), line, size, p.text)
        y += int(size * 1.2)
    draw.rounded_rectangle((MARGIN, y + 20, MARGIN + 220, y + 36), 8, fill=p.accent)
    subtitle = str(spec.get("subtitle", ""))
    if subtitle:
        draw.text((MARGIN, y + 70), subtitle, font=_font(48), fill=p.text)


def _lower_third(canvas: Image.Image, spec: dict[str, Any], p: Palette) -> None:
    draw = ImageDraw.Draw(canvas)
    name = str(spec.get("title", ""))
    subtitle = str(spec.get("subtitle", ""))
    w = max(_text_w(draw, name, 64), _text_w(draw, subtitle, 40)) + 120
    x, y = MARGIN - 40, HEIGHT - 300
    draw.rounded_rectangle((x, y, x + w, y + 170), 18, fill=(*_hex(p.bg[0]), 230))
    draw.rectangle((x, y, x + 14, y + 170), fill=p.accent)
    draw.text((x + 60, y + 24), name, font=_font(64), fill=p.text)
    if subtitle:
        draw.text((x + 60, y + 106), subtitle, font=_font(40), fill=p.accent)


def source_bar(canvas: Image.Image, source: str) -> None:
    """Small semi-transparent bar with the source (site name / address) at the bottom left."""
    text = source if len(source) <= 90 else source[:87] + "…"
    size = 30
    draw = ImageDraw.Draw(canvas)
    w = _text_w(draw, text, size)
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    x, y = 40, canvas.height - 40 - size - 24
    ld.rounded_rectangle((x, y, x + w + 40, y + size + 24), 12, fill=(0, 0, 0, 165))
    ld.text((x + 20, y + 10), text, font=_font(size), fill=(255, 255, 255, 235))
    canvas.alpha_composite(layer)
