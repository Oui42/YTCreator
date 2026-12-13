"""Script export to Word (.docx) and PDF from the Markdown the editor keeps.

The scripts use a small subset of Markdown (headings, paragraphs, lists, quotes for screen cues, bold/italic,
links), so a tiny parser is enough and keeps both outputs identical.
"""

from __future__ import annotations

import io
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

_INLINE = re.compile(r"(\*\*[^*]+\*\*|__[^_]+__|\*[^*\s][^*]*\*|_[^_\s][^_]*_|`[^`]+`|\[[^\]]+\]\([^)\s]+\))")
_ORDERED = re.compile(r"^(\d+)[.)]\s+(.*)$")


class ExportError(RuntimeError):
    pass


@dataclass
class Run:
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False
    href: str | None = None


@dataclass
class Block:
    kind: str  # heading | paragraph | bullet | number | quote | rule
    runs: list[Run] = field(default_factory=list)
    level: int = 0  # heading level


def parse_inline(text: str) -> list[Run]:
    runs: list[Run] = []
    for part in _INLINE.split(text):
        if not part:
            continue
        if part[:2] in ("**", "__") and part[-2:] == part[:2] and len(part) > 4:
            runs.append(Run(part[2:-2], bold=True))
        elif part[0] in "*_" and part[-1] == part[0] and len(part) > 2:
            runs.append(Run(part[1:-1], italic=True))
        elif part.startswith("`") and part.endswith("`"):
            runs.append(Run(part[1:-1], code=True))
        elif part.startswith("[") and "](" in part:
            label, href = part[1:-1].split("](", 1)
            runs.append(Run(label, href=href))
        else:
            runs.append(Run(part))
    return runs


def parse(markdown: str) -> list[Block]:
    blocks: list[Block] = []
    para: list[str] = []

    def flush() -> None:
        if para:
            blocks.append(Block("paragraph", parse_inline(" ".join(para))))
            para.clear()

    for raw in markdown.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if not line:
            flush()
            continue
        if re.fullmatch(r"(-{3,}|\*{3,}|_{3,})", line):
            flush()
            blocks.append(Block("rule"))
            continue
        heading = re.match(r"^(#{1,6})\s+(.*)$", line)
        if heading:
            flush()
            blocks.append(
                Block("heading", parse_inline(heading.group(2).strip()), level=len(heading.group(1)))
            )
            continue
        if line.startswith(">"):
            flush()
            text = line.lstrip(">").strip()
            if blocks and blocks[-1].kind == "quote" and text:
                blocks[-1].runs.append(Run(" "))
                blocks[-1].runs.extend(parse_inline(text))
            elif text:
                blocks.append(Block("quote", parse_inline(text)))
            continue
        if re.match(r"^[-*+]\s+", line):
            flush()
            blocks.append(Block("bullet", parse_inline(re.sub(r"^[-*+]\s+", "", line))))
            continue
        ordered = _ORDERED.match(line)
        if ordered:
            flush()
            blocks.append(Block("number", parse_inline(ordered.group(2))))
            continue
        para.append(line)
    flush()
    return blocks


def plain(runs: list[Run]) -> str:
    return "".join(r.text for r in runs)


# ---------------- Word ----------------


def to_docx(markdown: str, title: str) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    doc.core_properties.title = title
    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(11)

    def add_runs(paragraph: object, runs: list[Run]) -> None:
        for r in runs:
            run = paragraph.add_run(r.text)  # type: ignore[attr-defined]
            run.bold = r.bold or None
            run.italic = r.italic or None
            if r.code:
                run.font.name = "Consolas"
            if r.href:
                run.font.color.rgb = RGBColor(0x1A, 0x56, 0xDB)
                run.underline = True
                if r.href != r.text:
                    tail = paragraph.add_run(f" ({r.href})")  # type: ignore[attr-defined]
                    tail.font.size = Pt(9)

    for b in parse(markdown):
        if b.kind == "heading":
            add_runs(doc.add_heading("", level=min(b.level, 4) if b.level > 1 else 0), b.runs)
        elif b.kind == "bullet":
            add_runs(doc.add_paragraph(style="List Bullet"), b.runs)
        elif b.kind == "number":
            add_runs(doc.add_paragraph(style="List Number"), b.runs)
        elif b.kind == "quote":
            p = doc.add_paragraph(style="Intense Quote")
            add_runs(p, b.runs)
        elif b.kind == "rule":
            doc.add_paragraph("")
        else:
            add_runs(doc.add_paragraph(), b.runs)
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


# ---------------- PDF ----------------

_FONT_SETS = [
    # (regular, bold, italic, bold italic) — fonts with Polish letters that come with the system
    ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf"),
    ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf"),
    ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans-Oblique.ttf", "DejaVuSans-BoldOblique.ttf"),
    ("Arial.ttf", "Arial Bold.ttf", "Arial Italic.ttf", "Arial Bold Italic.ttf"),
]


def _font_dirs() -> list[Path]:
    dirs: list[Path] = []
    if sys.platform == "win32":
        dirs.append(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    dirs += [
        Path("/usr/share/fonts/truetype/dejavu"),
        Path("/usr/share/fonts/TTF"),
        Path("/Library/Fonts"),
        Path("/System/Library/Fonts/Supplemental"),
    ]
    return dirs


def find_fonts() -> tuple[Path, Path, Path, Path] | None:
    for names in _FONT_SETS:
        for d in _font_dirs():
            paths = tuple(d / n for n in names)
            if all(p.is_file() for p in paths):
                return paths  # type: ignore[return-value]
    return None


def to_pdf(markdown: str, title: str) -> bytes:
    from fpdf import FPDF

    fonts = find_fonts()
    if fonts is None:
        raise ExportError(
            "Nie znalazłem czcionki z polskimi znakami (np. Arial) — eksport do PDF niemożliwy."
        )
    pdf = FPDF(format="A4")
    pdf.set_title(title)
    pdf.set_margins(20, 18, 20)
    pdf.set_auto_page_break(True, margin=18)
    for style, path in zip(("", "B", "I", "BI"), fonts, strict=True):
        pdf.add_font("body", style, str(path))
    pdf.add_page()
    width = pdf.w - pdf.l_margin - pdf.r_margin

    def write_runs(runs: list[Run], size: float, line: float, base: str = "") -> None:
        for r in runs:
            style = (
                base
                + ("B" if r.bold and "B" not in base else "")
                + ("I" if r.italic and "I" not in base else "")
            )
            style = "".join(sorted(set(style), key="BI".index))
            pdf.set_font("body", style, size)
            if r.href:
                pdf.set_text_color(26, 86, 219)
                pdf.write(line, r.text, link=r.href)
                pdf.set_text_color(0, 0, 0)
            else:
                pdf.write(line, r.text)
        pdf.ln(line)

    sizes = {1: 20.0, 2: 15.0, 3: 13.0}
    for b in parse(markdown):
        pdf.set_x(pdf.l_margin)
        if b.kind == "heading":
            size = sizes.get(b.level, 12.0)
            pdf.ln(3 if b.level > 1 else 0)
            write_runs(b.runs, size, size * 0.55, "B")
            pdf.ln(1.5)
        elif b.kind in ("bullet", "number"):
            pdf.set_font("body", "", 11)
            pdf.write(6, "  •  ")
            write_runs(b.runs, 11, 6)
        elif b.kind == "quote":
            pdf.set_fill_color(240, 240, 245)
            pdf.set_text_color(70, 70, 90)
            pdf.set_font("body", "I", 10)
            pdf.multi_cell(width, 5.5, plain(b.runs), fill=True, padding=(2, 3))
            pdf.set_text_color(0, 0, 0)
            pdf.ln(2)
        elif b.kind == "rule":
            y = pdf.get_y() + 2
            pdf.set_draw_color(200, 200, 200)
            pdf.line(pdf.l_margin, y, pdf.l_margin + width, y)
            pdf.ln(5)
        else:
            write_runs(b.runs, 11, 6)
            pdf.ln(2)
    return bytes(pdf.output())
