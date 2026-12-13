"""B-roll plan for a rough cut (stage 6): what to show over the talking head, when, and from which source.

Deterministic part: script sentences get times on the edited timeline (recognised words), slots copy the
channel's rhythm (how long the host talks, how long a b-roll lasts, faster start), and every slot gets the
kinds it may use (channel's proportions, never the same kind twice in a row, a source page where the sentence
cites one). The LLM only picks among those kinds and fills the element (page + phrase, graphic, recording,
picture). Then files are made: graphics drawn, pages captured, recordings listed, pictures generated (add-on).
"""

from __future__ import annotations

import asyncio
import logging
import re
import statistics
import time
from dataclasses import asdict, dataclass, field
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlmodel import Session

from app.agents import rough_cut as rc
from app.core.config import get_settings
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, RoughCut, Script, utcnow
from app.db.session import get_engine
from app.llm.profiles import Role
from app.llm.service import chat_json, render_prompt
from app.services import graphics, imagegen, screenshots, thumbs, xmeml
from app.services import video_sources as vs

log = logging.getLogger(__name__)

BrollKind = Literal["web_page", "graphic", "screen_program", "photo", "video"]
BROLL_KINDS: tuple[str, ...] = ("web_page", "graphic", "screen_program", "photo", "video")
KIND_LABELS = {
    "web_page": "Strona / artykuł",
    "graphic": "Grafika",
    "screen_program": "Nagranie ekranu",
    "photo": "Zdjęcie / ilustracja",
    "video": "Film ze źródła",
}
DEFAULT_SHARES = {"web_page": 0.3, "graphic": 0.35, "screen_program": 0.2, "photo": 0.15, "video": 0.0}
VIDEO_OF_WEB_SHARE = 0.5  # with video sources: this part of the "page" share shows the videos instead
MIN_CLIP_S = 2.5  # a shorter place gets a frame from the video, a longer one a clip
MAX_VIDEO_SOURCES = 8
DEFAULT_HEAD_S = 8.0  # without the channel's style
DEFAULT_BROLL_S = 3.5
MIN_BROLL_S = 1.5
MAX_BROLL_S = 8.0
MAX_RECORDING_S = 12.0  # a [EKRAN] cue may show a longer screen recording
MAX_RUN_S = 30.0  # a stretch of b-roll between two talking-head parts (cut into shots of ~broll_s)
MAX_SHOTS_PER_RUN = 8
HOOK_S = 30.0
MIN_GAP_S = 1.0  # between two b-rolls
PHOTO_WITHOUT_GENERATOR = 0.3  # keep this part of the photo share when no image generator is installed
SLOTS_PER_CALL = 6

_SOURCE_LINE = re.compile(r"^\s*\[?(\d+)\]?[.)]?\s*\[([^\]]+)\]\((\S+?)\)")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9„\"(])")
_CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
# what a script cue asks for → kind that serves it first (checked in this order, on the cue's text only)
_CUE_HINTS: list[tuple[str, re.Pattern[str]]] = [
    (
        "screen_program",
        re.compile(
            r"nagra\w* ekran|w programie|okn\w* program|interfejs|blender|photoshop|krita|gimp|illustrator"
            r"|figma|affinity|after effects|premiere|davinci",
            re.I,
        ),
    ),
    ("video", re.compile(r"film\w*|wideo|video|klip\w*|trailer\w*|zwiastun\w*", re.I)),
    ("web_page", re.compile(r"stron\w*|artyku\w*|wpis\w*|nagłówek|news|ogłoszeni\w*|tweet|post\w*", re.I)),
    (
        "graphic",
        re.compile(r"schemat|animacj|napis|tytuł|cytat|palet|podsumowani|wykres|lista|kroki|porównani", re.I),
    ),
    ("photo", re.compile(r"zdjęci|fotograf|ilustracj|render|logo|plakat|znak", re.I)),
]
_DIGITS = re.compile(r"\d+(?:[.,]\d+)?")


def broll_dir(cut_id: int) -> Path:
    path = get_settings().resolved_data_dir / "broll" / str(cut_id)
    path.mkdir(parents=True, exist_ok=True)
    return path


# ---------------- script ----------------


@dataclass
class Sentence:
    text: str
    section: str
    citations: list[int]
    a: int  # first token
    b: int  # one past the last token
    cue: str = ""  # [EKRAN]-like cue right before this sentence
    t0: float = 0.0
    t1: float = 0.0
    approx: bool = False


def is_video_page(url: str) -> bool:
    """Video pages are not captured as pages: a frame or a clip of the video is shown, with its link."""
    return vs.is_video_page(url)


def parse_sources(markdown: str) -> list[dict[str, Any]]:
    """The '## Źródła' list of a script: [{n, title, url}] (user edits included)."""
    out: list[dict[str, Any]] = []
    inside = False
    for line in markdown.splitlines():
        if line.startswith("#"):
            inside = line.lstrip("#").strip().lower().startswith("źródła")
            continue
        m = _SOURCE_LINE.match(line) if inside else None
        if m:
            out.append({"n": int(m.group(1)), "title": m.group(2).strip(), "url": m.group(3).strip()})
    return out


_VARIANTS = re.compile(r"#+\s*haczyk", re.I)
_TIMING = re.compile(r"_?\(~[^)]*\)_?")  # "(~40 s)" after a heading


def script_sentences(markdown: str, skip_variants: bool = False) -> tuple[list[str], list[Sentence]]:
    """Spoken tokens (same normalisation as the rough cut) and the sentences they form.

    `skip_variants`: leave out the hook variants (only one is recorded) — used when there are no recognised
    words to tell which one was said.
    """
    tokens: list[str] = []
    sentences: list[Sentence] = []
    section = ""
    skip = False
    cue = ""
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            skip = bool(rc._SKIP_SECTIONS.match(line)) or (skip_variants and bool(_VARIANTS.match(line)))
            if not skip and line.startswith("##"):
                section = _TIMING.sub("", line.lstrip("#")).strip(" _*")
            continue
        if skip:
            continue
        m = rc._CUE.match(line)
        if m:
            cue = f"{m.group(1).strip()}: {m.group(2).strip()}".strip(": ")
            continue
        body = line.lstrip("-*> ").replace("**", "")
        for part in _SENTENCE_SPLIT.split(body):
            cites = sorted({int(n) for g in _CITE.findall(part) for n in g.split(",")})
            text = _CITE.sub("", part).strip()
            words = [n for n in (rc.norm(w) for w in rc._WORD.findall(text)) if n]
            if not words:
                continue
            sentences.append(Sentence(text, section, cites, len(tokens), len(tokens) + len(words), cue))
            tokens += words
            cue = ""
    return tokens, sentences


def time_sentences(
    tokens: list[str], sentences: list[Sentence], words: list[list[Any]], total: float
) -> list[Sentence]:
    """Times on the edited timeline from recognised words; without them — by position in the script."""
    if not sentences:
        return sentences
    spoken = [rc.norm(str(w[0])) for w in words]
    mapping: dict[int, int] = {}
    if spoken and tokens:
        matcher = SequenceMatcher(None, tokens, spoken, autojunk=False)
        for block in matcher.get_matching_blocks():
            for k in range(block.size):
                mapping[block.a + k] = block.b + k
    reliable = len(mapping) >= max(5, len(tokens) // 20)
    known: list[int] = []
    for i, s in enumerate(sentences):
        hits = [mapping[t] for t in range(s.a, s.b) if t in mapping] if reliable else []
        if hits:
            s.t0, s.t1 = float(words[hits[0]][1]), float(words[hits[-1]][2])
            known.append(i)
        else:
            s.approx = True
    n_tokens = max(1, len(tokens))
    for i, s in enumerate(sentences):
        if not s.approx:
            continue
        before = max((k for k in known if k < i), default=None)
        after = min((k for k in known if k > i), default=None)
        lo_t, lo_tok = (sentences[before].t1, sentences[before].b) if before is not None else (0.0, 0)
        hi_t, hi_tok = (sentences[after].t0, sentences[after].a) if after is not None else (total, n_tokens)
        span = max(1, hi_tok - lo_tok)
        s.t0 = lo_t + (hi_t - lo_t) * (s.a - lo_tok) / span
        s.t1 = lo_t + (hi_t - lo_t) * (s.b - lo_tok) / span
    return sentences


# ---------------- slots ----------------


@dataclass
class Slot:
    n: int
    t0: float
    t1: float
    text: str
    section: str
    citations: list[int] = field(default_factory=list)
    cue: str = ""
    kinds: list[str] = field(default_factory=list)
    approx: bool = False


@dataclass
class Rhythm:
    head_s: float  # talking head between two b-roll stretches
    broll_s: float  # one b-roll shot
    hook_head_s: float
    shares: dict[str, float]
    from_style: bool
    run_s: float = 0.0  # one stretch of b-roll (several shots); 0 → a single shot
    hook_run_s: float = 0.0


def broll_runs(videos: list[dict[str, Any]]) -> list[float]:
    """Lengths of b-roll stretches (consecutive shots other than the talking head) in analysed videos."""
    runs: list[float] = []
    for v in videos:
        current = 0.0
        for shot in v.get("shots") or []:
            if shot.get("kind") == "talking_head":
                if current:
                    runs.append(current)
                current = 0.0
            else:
                current += float(shot["end"]) - float(shot["start"])
        if current:
            runs.append(current)
    return runs


def rhythm(
    visual: dict[str, Any] | None,
    has_sources: bool,
    generator: bool,
    videos: list[dict[str, Any]] | None = None,
    has_videos: bool = False,
) -> Rhythm:
    v = visual or {}
    head = float(v.get("head_run_s") or DEFAULT_HEAD_S)
    broll = min(MAX_BROLL_S, max(MIN_BROLL_S, float(v.get("broll_len_s") or DEFAULT_BROLL_S)))
    shares_in = v.get("shares") or {}
    shares = {k: float(shares_in.get(k, 0.0)) for k in BROLL_KINDS}
    if sum(shares.values()) < 0.05:
        shares = dict(DEFAULT_SHARES)
    if not generator and shares["photo"]:
        moved = shares["photo"] * (1 - PHOTO_WITHOUT_GENERATOR)
        shares["photo"] -= moved
        shares["graphic"] += moved * (0.5 if has_sources else 1.0)
        shares["web_page"] += moved * (0.5 if has_sources else 0.0)
    if has_videos:  # someone else's video is shown where the channel shows a page or an article
        moved = shares["web_page"] * (VIDEO_OF_WEB_SHARE if has_sources else 1.0)
        shares["web_page"] -= moved
        shares["video"] += moved
    if not has_sources:
        shares["graphic"] += shares["web_page"]
        shares["web_page"] = 0.0
    total = sum(shares.values()) or 1.0
    shares = {k: round(x / total, 3) for k, x in shares.items()}
    head_share = float((v.get("shares") or {}).get("talking_head") or 0)
    hook = float(v.get("hook_head_share") or 0)
    factor = min(1.0, max(0.4, hook / head_share)) if head_share and hook else 0.7
    run = float(v.get("broll_run_s") or 0)
    if not run and visual:
        runs = broll_runs(videos or [])
        run = statistics.median(runs) if runs else 0.0
    run = min(MAX_RUN_S, max(broll, run)) if run else broll
    hook_run = run
    if head_share and hook > head_share:  # more talking at the start than usual → shorter b-roll stretches
        hook_run = max(broll, run * max(0.3, (1 - hook) / max(0.05, 1 - head_share)))
    return Rhythm(
        round(head, 1),
        round(broll, 1),
        round(head * factor, 1),
        shares,
        bool(visual),
        round(run, 1),
        round(hook_run, 1),
    )


def _sentence_at(sentences: list[Sentence], t: float) -> Sentence | None:
    return next((s for s in sentences if s.t1 > t + 0.2), None)


def _snap(t: float, edges: list[float], within: float) -> float:
    near = min(edges, key=lambda e: abs(e - t), default=t)
    return near if abs(near - t) <= within else t


def _slot(start: float, end: float, sentences: list[Sentence]) -> Slot:
    covered = [s for s in sentences if s.t1 > start and s.t0 < end] or [
        min(sentences, key=lambda s: abs(s.t0 - start))
    ]
    text = " ".join(s.text for s in covered)
    cites = sorted({c for s in covered for c in s.citations})
    return Slot(0, start, end, text, covered[0].section, cites, approx=covered[0].approx)


def place_slots(sentences: list[Sentence], total: float, r: Rhythm) -> list[Slot]:
    """Cue slots first (the script asks for a picture there); then the channel's rhythm: a talking-head part,
    a stretch of b-roll cut into shots of the channel's length, again and again."""
    if not sentences or total <= 0:
        return []
    fixed: list[Slot] = []
    for s in sentences:
        if not s.cue:
            continue
        length = min(MAX_RECORDING_S, max(r.broll_s, s.t1 - s.t0))
        if fixed and s.t0 < fixed[-1].t1 + MIN_BROLL_S:
            continue
        slot = Slot(0, s.t0, min(total - 0.3, s.t0 + length), s.text, s.section, s.citations, s.cue)
        slot.approx = s.approx
        fixed.append(slot)
    starts = [s.t0 for s in sentences]
    ends = [s.t1 for s in sentences]
    windows: list[tuple[float, float]] = []
    cursor = min(r.hook_head_s, total)
    while cursor < total - r.broll_s:
        start = _snap(cursor, [t for t in starts if t >= cursor - 0.5], 1.5)
        run = r.hook_run_s if start < HOOK_S else r.run_s
        run = run or r.broll_s
        end = min(_snap(start + run, ends, 0.3 * run), total - 0.5)
        if end - start >= MIN_BROLL_S:
            windows.append((start, end))
        cursor = max(end, start + MIN_BROLL_S) + (r.hook_head_s if end < HOOK_S else r.head_s)
    pieces: list[Slot] = []
    for w0, w1 in windows:
        free = [(w0, w1)]
        for f in fixed:  # a cue slot inside the stretch is one of its shots
            free = [
                part
                for a, b in free
                for part in ((a, min(b, f.t0)), (max(a, f.t1), b))
                if part[1] - part[0] >= MIN_BROLL_S
            ]
        for a, b in free:
            k = max(1, min(MAX_SHOTS_PER_RUN, round((b - a) / r.broll_s)))
            edges = [a + (b - a) * i / k for i in range(k + 1)]
            inner = [_snap(e, starts, 0.6) for e in edges[1:-1]]
            bounds = [a, *inner, b]
            for p0, p1 in zip(bounds, bounds[1:], strict=False):
                if p1 - p0 >= MIN_BROLL_S:
                    pieces.append(_slot(p0, p1, sentences))
    out = sorted(fixed + pieces, key=lambda x: x.t0)
    for i, sl in enumerate(out, 1):
        sl.n = i
    return out


def cue_kind(cue: str, r: Rhythm) -> str | None:
    """Kind a script cue asks for (its text after the label), if the channel uses that kind at all."""
    text = cue.split(":", 1)[1] if ":" in cue else cue
    for kind, pattern in _CUE_HINTS:
        if pattern.search(text) and (r.shares.get(kind, 0) > 0 or kind == "screen_program"):
            return kind
    return None


MAX_SAME_IN_ROW = 2  # a kind the channel uses most may repeat once, never three times in a row
DOMINANT_SHARE = 0.5


def assign_kinds(
    slots: list[Slot], r: Rhythm, has_sources: bool, video_sources: frozenset[int] = frozenset()
) -> None:
    """Allowed kinds per slot: the channel's proportions, variety, and what the sentence needs."""
    used = dict.fromkeys(BROLL_KINDS, 0.0)
    history: list[str] = []
    for i, sl in enumerate(slots):
        deficit = {k: r.shares.get(k, 0) * (i + 1) - used[k] for k in BROLL_KINDS if r.shares.get(k, 0) > 0}
        order = sorted(deficit, key=lambda k: -deficit[k])
        hinted = cue_kind(sl.cue, r) if sl.cue else None
        cites_video = any(c in video_sources for c in sl.citations)
        cites_page = any(c not in video_sources for c in sl.citations)
        if hinted:
            order = [hinted, *[k for k in order if k != hinted]]
        elif cites_video and (not cites_page or not has_sources or history[-1:] == ["web_page"]):
            order = ["video", *[k for k in order if k != "video"]]
        elif cites_page and has_sources and "web_page" in order:
            order = ["web_page", *[k for k in order if k != "web_page"]]
        if len(order) > 1 and history and order[0] == history[-1] and not hinted:
            repeat_ok = (
                r.shares.get(order[0], 0) >= DOMINANT_SHARE
                and history[-MAX_SAME_IN_ROW:] != [order[0]] * MAX_SAME_IN_ROW
            )
            if not repeat_ok:
                order = [*order[1:], order[0]]
        # the alternative offered to the LLM: a kind the channel really uses (or one that is overdue)
        alternatives = [k for k in order[1:] if r.shares.get(k, 0) >= 0.1 or deficit.get(k, 0) >= 0.5]
        sl.kinds = [order[0], *alternatives[:1]] if order else ["graphic"]
        used[sl.kinds[0]] += 1
        history.append(sl.kinds[0])


# ---------------- LLM fill ----------------


class BarIn(BaseModel):
    label: str = ""
    value: str | float = ""


class EventIn(BaseModel):
    date: str = ""
    text: str = ""


class GraphicIn(BaseModel):
    kind: str = "section_card"
    title: str = ""
    subtitle: str = ""
    value: str = ""
    label: str = ""
    left: str = ""
    right: str = ""
    left_points: list[str] = Field(default_factory=list)
    right_points: list[str] = Field(default_factory=list)
    items: list[str] = Field(default_factory=list)
    unit: str = ""
    bars: list[BarIn] = Field(default_factory=list)
    events: list[EventIn] = Field(default_factory=list)
    text: str = ""
    author: str = ""


class FillIn(BaseModel):
    slot: int
    kind: str = ""
    source: int | None = None
    chapter: int | None = None
    highlight: str = ""
    graphic: GraphicIn | None = None
    recording: str = ""
    image_prompt: str = ""
    caption: str = ""


class FillList(BaseModel):
    items: list[FillIn] = Field(default_factory=list)


def _clean_graphic(g: GraphicIn | None, sl: Slot) -> dict[str, Any]:
    if g is None or g.kind not in graphics.GRAPHIC_KINDS or g.kind == "lower_third":
        return {"kind": "section_card", "title": sl.section or sl.text[:60], "subtitle": ""}
    data = g.model_dump(exclude_defaults=True)
    data["kind"] = g.kind
    for key in ("left_points", "right_points", "items"):
        if key in data:
            data[key] = [str(x)[:70] for x in data[key]][:6]
    return data


_NUMBER_WORDS = {
    "jeden": "1", "jedna": "1", "jedno": "1", "jednego": "1", "dwa": "2", "dwie": "2", "dwoch": "2",
    "trzy": "3", "trzech": "3", "cztery": "4", "czterech": "4", "piec": "5", "pieciu": "5", "szesc": "6",
    "siedem": "7", "osiem": "8", "dziewiec": "9", "dziesiec": "10", "dwanascie": "12", "dwadziescia": "20",
    "sto": "100", "tysiac": "1000",
}  # fmt: skip
NUMERIC_GRAPHICS = {"big_number", "bar_chart", "timeline"}


def said_numbers(text: str) -> set[str]:
    said = {d.replace(",", ".") for d in _DIGITS.findall(text)}
    said |= {_NUMBER_WORDS[w] for w in (rc.norm(x) for x in rc._WORD.findall(text)) if w in _NUMBER_WORDS}
    return said


def needs_check(spec: dict[str, Any], text: str) -> bool:
    """A number on a graphic that the sentence does not say → mark for checking (never trust it silently)."""
    said = said_numbers(text)
    shown: set[str] = set()

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                if k != "kind":
                    walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif x is not None:
            shown.update(d.replace(",", ".") for d in _DIGITS.findall(str(x)))

    walk(spec)
    return bool(shown - said)


def _short(text: str, limit: int = 110) -> str:
    first = re.split(r"(?<=[.!?…])\s+", text.strip())[0]
    return first if len(first) <= limit else first[: limit - 1].rsplit(" ", 1)[0] + "…"


def finish_item(
    sl: Slot,
    fill: FillIn | None,
    sources: dict[int, dict[str, Any]],
    palette: str,
    videos: dict[int, vs.VideoInfo] | None = None,
) -> dict[str, Any]:
    videos = videos or {}
    kind = fill.kind if fill and fill.kind in sl.kinds else sl.kinds[0]
    item: dict[str, Any] = {
        "n": sl.n,
        "t0": round(sl.t0, 2),
        "t1": round(sl.t1, 2),
        "text": sl.text[:400],
        "section": sl.section,
        "citations": sl.citations,
        "kinds": sl.kinds,
        "cue": sl.cue,
        "approx": sl.approx,
        "caption": (fill.caption if fill else "")[:120],
        "status": "todo",
        "note": "",
        "file": "",
    }
    if kind == "video":
        n = fill.source if fill and fill.source in videos else None
        if n is None:
            n = next((c for c in sl.citations if c in videos), None)
        if n is None and sl.kinds == ["video"]:  # the creator asked for a video: any source video will do
            n = next(iter(videos), None)
        if n is None:
            kind = next((k for k in sl.kinds if k != "video"), "graphic")
        else:
            v = videos[n]
            item["source"] = {"n": n, "title": v.title, "url": v.url}
            item["video"] = {
                "n": n,
                "id": v.id,
                "title": v.title,
                "channel": v.channel,
                "duration": v.duration,
            }
            chapter = fill.chapter if fill else None
            item["chapter"] = chapter if chapter is not None and 0 <= chapter < len(v.chapters) else None
            item["mode"] = "clip" if sl.t1 - sl.t0 >= MIN_CLIP_S else "frame"
            item["at"] = None  # chosen when the file is made (away from other clips of the same video)
    if kind == "web_page":
        n = fill.source if fill and fill.source in sources else None
        if n is None:
            n = next((c for c in sl.citations if c in sources), None)
        if n is None and sl.kinds == ["web_page"]:  # the creator asked for a page: any source page will do
            n = next(iter(sources), None)
        if n is None:  # nothing to capture: draw instead
            kind = "graphic" if "graphic" in sl.kinds or not sl.kinds else sl.kinds[-1]
            if kind == "web_page":
                kind = "graphic"
        else:
            item["source"] = sources[n]
            item["highlight"] = (fill.highlight if fill else "")[:120]
    if kind == "graphic":
        spec = _clean_graphic(fill.graphic if fill else None, sl)
        if spec["kind"] in NUMERIC_GRAPHICS and needs_check(spec, sl.text):
            # a chart with numbers nobody said would be made up — show the sentence's point instead
            spec = {"kind": "quote", "text": _short(sl.text), "author": ""}
        spec["palette"] = palette
        cited = [sources[c] for c in sl.citations if c in sources]
        cv = next((c for c in sl.citations if c in videos), None)
        if cited:
            spec["source"] = screenshots.site_label(cited[0]["url"])
            item["source"] = cited[0]
        elif cv is not None:  # a graphic about a video still names it with its link
            spec["source"] = vs.label(videos[cv])
            item["source"] = {"n": cv, "title": videos[cv].title, "url": videos[cv].url}
        item["graphic"] = spec
        item["verify"] = needs_check(spec, sl.text)
    if kind == "screen_program":
        item["recording"] = ((fill.recording if fill else "") or sl.cue or sl.text)[:200]
        item["file_name"] = f"przebitka-{sl.n:02d}-{rc._slug(item['recording'])[:30]}.mp4"
    if kind == "photo":
        item["image_prompt"] = (fill.image_prompt if fill else "")[:300]
    item["kind"] = kind
    return item


def _clock(t: float) -> str:
    m, sec = divmod(int(t), 60)
    return f"{m}:{sec:02d}"


def _source_rows(sources: list[dict[str, Any]], videos: dict[int, vs.VideoInfo]) -> list[dict[str, Any]]:
    rows = []
    for m in sources:
        v = videos.get(m["n"])
        rows.append(
            {
                **m,
                "video": is_video_page(m["url"]),
                "usable": v is not None,
                "channel": v.channel if v else "",
                "chapters": [f"{i}) {_clock(c['start'])} {c['title']}" for i, c in enumerate(v.chapters)][:25]
                if v
                else [],
            }
        )
    return rows


def finish_items(
    slots: list[Slot],
    fills: dict[int, FillIn],
    sources: dict[int, dict[str, Any]],
    palette: str,
    videos: dict[int, vs.VideoInfo],
) -> list[dict[str, Any]]:
    """All items; one source video gives at most `vs.max_uses` b-rolls, the rest become something else."""
    uses: dict[int, int] = {}
    items: list[dict[str, Any]] = []
    for sl in slots:
        item = finish_item(sl, fills.get(sl.n), sources, palette, videos)
        if item["kind"] == "video":
            n = int(item["video"]["n"])
            if uses.get(n, 0) >= vs.max_uses(videos[n]):
                sl.kinds = [k for k in sl.kinds if k != "video"] or ["graphic"]
                others = {k: v for k, v in videos.items() if uses.get(k, 0) < vs.max_uses(v)}
                item = finish_item(sl, fills.get(sl.n), sources, palette, others)
            else:
                uses[n] = uses.get(n, 0) + 1
        items.append(item)
    return items


async def fill_slots(
    ctx: JobContext,
    slots: list[Slot],
    sources: list[dict[str, Any]],
    niche: str,
    videos: dict[int, vs.VideoInfo] | None = None,
) -> dict[int, FillIn]:
    out: dict[int, FillIn] = {}
    groups: list[list[Slot]] = []
    for sl in slots:
        if groups and groups[-1][0].section == sl.section and len(groups[-1]) < SLOTS_PER_CALL:
            groups[-1].append(sl)
        else:
            groups.append([sl])
    for gi, group in enumerate(groups):
        ctx.check()
        ctx.progress(
            0.1 + 0.4 * gi / len(groups), f"Dobieram przebitki: {group[0].section[:50]}…", force=True
        )
        prompt = render_prompt(
            "broll_planner",
            niche=niche,
            section=group[0].section or "(wstęp)",
            sources=_source_rows(sources, videos or {}),
            slots=[
                {
                    "slot": s.n,
                    "length": round(s.t1 - s.t0, 1),
                    "text": s.text[:500],
                    "cue": s.cue,
                    "citations": s.citations,
                    "kinds": s.kinds,
                }
                for s in group
            ],
        )
        try:
            async with ctx.llm():
                result, _ = await chat_json(Role.MAIN, prompt, FillList, temperature=0.5)
        except Exception as exc:  # noqa: BLE001 — a failed group falls back to rule-made items
            log.warning("Plan przebitek (%s): %s", group[0].section, exc)
            continue
        for item in result.items:
            out[item.slot] = item
    return out


# ---------------- files ----------------


def _drop_old_plans(cut_id: int, keep: Path) -> None:
    import shutil

    for d in broll_dir(cut_id).glob("plan-*"):
        if d != keep:
            shutil.rmtree(d, ignore_errors=True)


async def make_files(
    ctx: JobContext,
    folder: Path,
    items: list[dict[str, Any]],
    start: float = 0.5,
    videos: dict[int, vs.VideoInfo] | None = None,
    videos_dir: Path | None = None,
) -> None:
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    shots_ok = screenshots.available()
    taken = taken_moments(items)
    for i, item in enumerate(items):
        ctx.check()
        if (
            item["status"] == "ready"
            and item.get("file")
            and await asyncio.to_thread(Path(item["file"]).is_file)
        ):
            continue
        ctx.progress(start + (0.95 - start) * i / max(1, len(items)), f"Przygotowuję przebitkę {item['n']}…")
        await make_file(item, folder, shots_ok, videos=videos, videos_dir=videos_dir, taken=taken)
    pending = [
        it for it in items if it["kind"] == "photo" and it["status"] != "ready" and it.get("image_prompt")
    ]
    if pending and imagegen.status().get("ready"):
        ctx.progress(0.9, "Generuję obrazy do przebitek…", force=True)
        try:
            async with ctx.llm():
                paths = await imagegen.generate(ctx, [it["image_prompt"] for it in pending], folder / "gen")
            for it, p in zip(pending, paths, strict=False):
                it.update(status="ready", file=str(p), note="")
        except Exception as exc:  # noqa: BLE001
            log.warning("Obrazy do przebitek: %s", exc)


def taken_moments(items: list[dict[str, Any]]) -> dict[str, list[float]]:
    taken: dict[str, list[float]] = {}
    for it in items:
        if it.get("kind") == "video" and it.get("at") is not None:
            taken.setdefault(it["video"]["id"], []).append(float(it["at"]))
    return taken


async def make_video(
    item: dict[str, Any],
    folder: Path,
    target: Path,
    videos: dict[int, vs.VideoInfo],
    videos_dir: Path,
    taken: dict[str, list[float]],
) -> None:
    """A frame (short place) or a clip of a source video; the link to the video is always on screen."""
    from app.services import media_analysis as ma

    v = videos.get(int(item["video"]["n"]))
    link = vs.short_link(item["source"]["url"])
    if v is None:
        item.update(
            status="todo", note=f"Nie udało się odczytać filmu — wstaw fragment ręcznie z linkiem {link}."
        )
        return
    length = float(item["t1"]) - float(item["t0"])
    if item.get("at") is None:
        item["at"] = vs.pick_moment(v, length, item.get("chapter"), taken.get(v.id))
    at = float(item["at"])
    taken.setdefault(v.id, []).append(at)
    item["link"] = "https://" + vs.short_link(v.url, at)
    try:
        path = await asyncio.to_thread(vs.download, v.url, v.id, videos_dir)
        picture = await asyncio.to_thread(vs.frame, path, at)
    except Exception as exc:  # noqa: BLE001 — blocked, removed, private, no H.264 stream…
        log.warning("Film do przebitki %s: %s", v.url, exc)
        item.update(
            status="todo", note=f"Nie udało się pobrać filmu — wstaw fragment ręcznie z linkiem {link}."
        )
        return
    text = vs.label(v)
    graphics.source_bar(picture, text)
    await asyncio.to_thread(picture.save, target)
    if item.get("mode") == "frame":
        item.update(status="ready", file=str(target), preview=str(target), note="")
        item.pop("bar", None)
        return
    bar = target.with_name(target.stem + "_link.png")
    await asyncio.to_thread(vs.bar_layer(text).save, bar)
    info = await asyncio.to_thread(ma.probe, path)
    item.update(
        status="ready",
        file=str(path),
        preview=str(target),
        bar=str(bar),
        src_in=at,
        media={"duration": info.duration, "width": info.width, "height": info.height},
        note="Wycinek bez dźwięku; pasek z linkiem jest na ścieżce nad nim.",
    )


async def make_file(
    item: dict[str, Any],
    folder: Path,
    shots_ok: bool = True,
    target: Path | None = None,
    videos: dict[int, vs.VideoInfo] | None = None,
    videos_dir: Path | None = None,
    taken: dict[str, list[float]] | None = None,
) -> None:
    kind = item["kind"]
    target = target or folder / f"{item['n']:02d}_{kind}.png"
    if kind == "video":
        await make_video(
            item,
            folder,
            target,
            videos or {},
            videos_dir or folder.parent / "videos",
            taken if taken is not None else {},
        )
    elif kind == "graphic":
        img = await asyncio.to_thread(graphics.render, item["graphic"])
        await asyncio.to_thread(img.save, target)
        item.update(
            status="ready", file=str(target), note="Sprawdź liczby na grafice." if item.get("verify") else ""
        )
    elif kind == "web_page":
        url = item["source"]["url"]
        if not shots_ok:
            item.update(status="todo", note="Zrób zrzut tej strony ręcznie (brak przeglądarki Edge).")
            return
        cap = await screenshots.capture(url, item.get("highlight", ""))
        if not cap.ok or cap.image is None:
            item.update(status="todo", note=cap.reason or "Zrób zrzut ręcznie.")
            return
        img = await asyncio.to_thread(screenshots.compose, cap, url)
        await asyncio.to_thread(img.save, target)
        note = "" if cap.found else "Nie znalazłem frazy na stronie — zaznacz ręcznie, jeśli trzeba."
        item.update(status="ready", file=str(target), note=note)
    elif kind == "screen_program":
        item.update(status="todo", note=f"Nagraj: {item.get('recording', '')}")
    elif kind == "photo":
        item.update(status="todo", note="Znajdź zdjęcie albo użyj generatora obrazów.")


# ---------------- job ----------------


def _palette(session: Session, profile: ChannelProfile) -> str:
    from sqlmodel import col, select

    from app.db.models import Thumbnail

    row = session.exec(
        select(Thumbnail).where(Thumbnail.profile_id == profile.id).order_by(col(Thumbnail.created_at).desc())
    ).first()
    palette = (row.concept or {}).get("palette") if row else None
    return palette if palette in thumbs.PALETTES else "violet"


async def fetch_videos(ctx: JobContext, sources: list[dict[str, Any]]) -> dict[int, vs.VideoInfo]:
    """Metadata of the script's source videos (title, channel, chapters, most replayed parts)."""
    out: dict[int, vs.VideoInfo] = {}
    for m in sources[:MAX_VIDEO_SOURCES]:
        ctx.check()
        ctx.progress(0.05, f"Sprawdzam film ze źródeł: {m['title'][:50]}…", force=True)
        try:
            out[m["n"]] = await asyncio.to_thread(vs.info, m["url"])
        except Exception as exc:  # noqa: BLE001 — a removed or private video is simply not used
            log.info("Film ze źródeł %s: %s", m["url"], exc)
    return out


def _videos(broll: dict[str, Any]) -> dict[int, vs.VideoInfo]:
    return {int(n): vs.VideoInfo.from_dict(d) for n, d in (broll.get("videos") or {}).items()}


async def plan_broll(ctx: JobContext, cut_id: int) -> dict[str, Any]:
    with Session(get_engine()) as s:
        cut = s.get(RoughCut, cut_id)
        assert cut is not None
        if cut.status != "done":
            raise ValueError("Najpierw musi się skończyć wstępny montaż.")
        profile = s.get(ChannelProfile, cut.profile_id)
        assert profile is not None
        script = s.get(Script, cut.script_id) if cut.script_id else None
        if script is None:
            raise ValueError(
                "Przebitki dobieram do scenariusza — ten montaż nie ma przypisanego scenariusza."
            )
        md = script.draft_md
        visual = (profile.editing_style or {}).get("visual")
        style_videos = (profile.editing_style or {}).get("videos") or []
        niche = profile.niche or profile.name
        palette = _palette(s, profile)
        result = dict(cut.result or {})
        no_picture = not int((cut.media or {}).get("width") or 0)  # a voice-over without an avatar (stage 7)
        cut.broll = {**(cut.broll or {}), "status": "processing"}  # the old plan stays visible meanwhile
        s.add(cut)
        s.commit()
    try:
        ctx.progress(0.03, "Układam miejsca na przebitki…", force=True)
        sources = parse_sources(md)
        capturable = [m for m in sources if not is_video_page(m["url"])]
        by_n = {m["n"]: m for m in capturable}
        videos = await fetch_videos(ctx, [m for m in sources if is_video_page(m["url"])])
        total = float(result.get("stats", {}).get("timeline_s") or 0)
        words = result.get("words") or []
        tokens, sentences = script_sentences(md, skip_variants=not words)
        time_sentences(tokens, sentences, words, total)
        r = rhythm(visual, bool(capturable), bool(imagegen.status().get("ready")), style_videos, bool(videos))
        if no_picture:  # nothing on V1: the b-roll covers the whole video
            r.head_s = r.hook_head_s = 0.0
        slots = place_slots(sentences, total, r)
        if not slots:
            raise ValueError(
                "Nagranie jest za krótkie albo scenariusz pusty — nie ma gdzie wstawić przebitek."
            )
        assign_kinds(slots, r, bool(capturable), frozenset(videos))
        fills = await fill_slots(ctx, slots, sources, niche, videos)
        items = finish_items(slots, fills, by_n, palette, videos)
        run_dir = broll_dir(cut_id) / f"plan-{int(time.time())}"
        await make_files(ctx, run_dir, items, videos=videos, videos_dir=broll_dir(cut_id) / "videos")
        stats = {
            "items": len(items),
            "ready": sum(1 for it in items if it["status"] == "ready"),
            "todo": sum(1 for it in items if it["status"] != "ready"),
            "approx": any(sl.approx for sl in slots),
        }
        broll = {
            "status": "done",
            "created_at": utcnow().isoformat(),
            "dir": str(run_dir),
            "rhythm": asdict(r),
            "items": items,
            "stats": stats,
            "videos": {str(n): v.to_dict() for n, v in videos.items()},
        }
        await save_and_export(cut_id, broll)
        await asyncio.to_thread(_drop_old_plans, cut_id, run_dir)
        return stats
    except BaseException as exc:
        with Session(get_engine()) as s:
            failed = s.get(RoughCut, cut_id)
            if failed is not None:
                failed.broll = {**(failed.broll or {}), "status": "failed", "error": str(exc)[:300]}
                s.add(failed)
                s.commit()
        raise


def overlays_for(items: list[dict[str, Any]]) -> list[xmeml.Overlay]:
    out: list[xmeml.Overlay] = []
    for it in items:
        path = Path(it.get("file") or "")
        if it.get("status") != "ready" or not path.is_file():
            continue
        bar = Path(it.get("bar") or "")
        if it["kind"] == "video" and it.get("bar") and bar.is_file() and it.get("file") != it.get("preview"):
            out.append(xmeml.Overlay(bar, it["t0"], it["t1"], zoom=None, layer=3))  # link over the clip
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            zoom = (100.0, 106.0) if it["kind"] != "graphic" else (100.0, 103.0)
            out.append(xmeml.Overlay(path, it["t0"], it["t1"], zoom=zoom))
        else:
            media = it.get("media") or {}
            out.append(
                xmeml.Overlay(
                    path,
                    it["t0"],
                    it["t1"],
                    still=False,
                    width=int(media.get("width") or 1920),
                    height=int(media.get("height") or 1080),
                    src_in=float(it.get("src_in") or 0.0),
                    src_duration=float(media.get("duration") or it["t1"] - it["t0"]),
                    zoom=None,
                )
            )
    return out


def source_markers(items: list[dict[str, Any]]) -> list[xmeml.Marker]:
    out: list[xmeml.Marker] = []
    for it in items:
        src = it.get("source") or {}
        label = KIND_LABELS.get(it["kind"], it["kind"])
        if it.get("status") != "ready":
            label += " — do zrobienia"
        comment = " ".join(x for x in (it.get("link") or src.get("url", ""), it.get("note", "")) if x)
        out.append(xmeml.Marker(float(it["t0"]), f"Przebitka {it['n']}: {label}"[:60], comment[:250]))
    return out


async def save_and_export(cut_id: int, broll: dict[str, Any]) -> None:
    """Store the plan and rewrite the cut's XML with b-roll on V2."""
    with Session(get_engine()) as s:
        cut = s.get(RoughCut, cut_id)
        assert cut is not None
        script = s.get(Script, cut.script_id) if cut.script_id else None
        name = (script.title if script else Path(cut.source_path).stem)[:80]
        items = broll.get("items") or []
        xml = rc.build_xml(
            name,
            Path(cut.source_path),
            cut.media,
            (cut.result or {}).get("clips") or [],
            (cut.result or {}).get("shots") or [],
            overlays=overlays_for(items),
            extra_markers=source_markers(items),
        )
        out = Path(cut.xml_path) if cut.xml_path else rc.roughcuts_dir() / f"{cut_id}_{rc._slug(name)}.xml"
        await asyncio.to_thread(out.write_bytes, xml)
        broll = {
            **broll,
            "stats": {**(broll.get("stats") or {}), **_counts(items)},
            "description": description_sources(broll),
        }
        cut.broll = broll
        cut.xml_path = str(out)
        s.add(cut)
        s.commit()


def _counts(items: list[dict[str, Any]]) -> dict[str, int]:
    return {
        "items": len(items),
        "ready": sum(1 for it in items if it.get("status") == "ready"),
        "todo": sum(1 for it in items if it.get("status") != "ready"),
    }


# ---------------- edits: one item again, own files ----------------

VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
_NUMBERED = re.compile(r"^przebitka[-_ ]?(\d{1,3})", re.I)


def _load(cut_id: int) -> tuple[dict[str, Any], str, str, list[dict[str, Any]], str]:
    with Session(get_engine()) as s:
        cut = s.get(RoughCut, cut_id)
        assert cut is not None
        profile = s.get(ChannelProfile, cut.profile_id)
        assert profile is not None
        script = s.get(Script, cut.script_id) if cut.script_id else None
        md = script.draft_md if script else ""
        return (
            dict(cut.broll or {}),
            profile.niche or profile.name,
            _palette(s, profile),
            parse_sources(md),
            md,
        )


async def redo_item(
    ctx: JobContext,
    cut_id: int,
    n: int,
    kind: str | None,
    at: float | None = None,
    mode: str | None = None,
) -> dict[str, Any]:
    """Pick and make one b-roll again (optionally of a chosen kind); the rest of the plan stays.

    For a source video, `at` (seconds) and `mode` (clip / frame) change only the moment or the form.
    """
    broll, niche, palette, sources, _md = _load(cut_id)
    items: list[dict[str, Any]] = broll.get("items") or []
    item = next((it for it in items if it["n"] == n), None)
    if item is None:
        raise ValueError("Nie ma takiej przebitki.")
    videos = _videos(broll)
    missing = [m for m in sources if is_video_page(m["url"]) and m["n"] not in videos]
    if missing and (kind == "video" or item["kind"] == "video"):
        videos.update(await fetch_videos(ctx, missing))
        broll["videos"] = {str(k): v.to_dict() for k, v in videos.items()}
    folder = Path(broll.get("dir") or broll_dir(cut_id))
    await asyncio.to_thread(folder.mkdir, parents=True, exist_ok=True)
    others = [it for it in items if it["n"] != n]
    if item["kind"] == "video" and kind in (None, "video") and (at is not None or mode):
        new = dict(item)
        if at is not None:
            new["at"] = max(0.0, float(at))
        if mode in ("clip", "frame"):
            new["mode"] = mode
        new["status"] = "todo"
        ctx.progress(0.3, "Pobieram fragment filmu…", force=True)
        target = folder / f"{n:02d}_video_{int(time.time())}.png"
        await make_video(new, folder, target, videos, broll_dir(cut_id) / "videos", taken_moments(others))
        broll["items"] = [new if it["n"] == n else it for it in items]
        await save_and_export(cut_id, broll)
        return {"n": n, "kind": "video", "status": new["status"]}
    kinds = (
        [kind] if kind in BROLL_KINDS else [k for k in item.get("kinds") or BROLL_KINDS if k != item["kind"]]
    )
    capturable = [m for m in sources if not is_video_page(m["url"])]
    if kinds == ["web_page"] and not capturable:
        raise ValueError("Ten scenariusz nie ma stron źródłowych do pokazania.")
    if kinds == ["video"] and not videos:
        raise ValueError("Ten scenariusz nie ma w źródłach filmów, które da się pokazać.")
    slot = Slot(
        n,
        item["t0"],
        item["t1"],
        item["text"],
        item["section"],
        item.get("citations") or [],
        item.get("cue", ""),
    )
    slot.kinds = kinds or ["graphic"]
    slot.approx = bool(item.get("approx"))
    fills = await fill_slots(ctx, [slot], sources, niche, videos)
    new = finish_item(slot, fills.get(n), {m["n"]: m for m in capturable}, palette, videos)
    new["kinds"] = item.get("kinds") or new["kinds"]
    ctx.progress(0.6, "Przygotowuję przebitkę…", force=True)
    new_name = (
        folder / f"{n:02d}_{new['kind']}_{int(time.time())}.png"
    )  # a new name refreshes cached previews
    await make_file(
        new,
        folder,
        screenshots.available(),
        target=new_name,
        videos=videos,
        videos_dir=broll_dir(cut_id) / "videos",
        taken=taken_moments(others),
    )
    if new["kind"] == "photo" and new.get("image_prompt") and imagegen.status().get("ready"):
        async with ctx.llm():
            paths = await imagegen.generate(ctx, [new["image_prompt"]], folder / "gen")
        if paths:
            new.update(status="ready", file=str(paths[0]), note="")
    broll["items"] = [new if it["n"] == n else it for it in items]
    await save_and_export(cut_id, broll)
    return {"n": n, "kind": new["kind"], "status": new["status"]}


async def remove_item(cut_id: int, n: int) -> None:
    broll, *_ = _load(cut_id)
    broll["items"] = [it for it in broll.get("items") or [] if it["n"] != n]
    await save_and_export(cut_id, broll)


def match_files(items: list[dict[str, Any]], folder: Path) -> list[int]:
    """Own files for b-roll still to do: 'przebitka-NN…' by number, other recordings in name order (blocking).

    Returns the numbers of items that got a file.
    """
    from app.services import media_analysis as ma

    files = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in VIDEO_EXT | IMAGE_EXT)
    todo = {it["n"]: it for it in items if it.get("status") != "ready"}
    assigned: dict[int, Path] = {}
    loose: list[Path] = []
    for f in files:
        m = _NUMBERED.match(f.stem)
        if m and int(m.group(1)) in todo and int(m.group(1)) not in assigned:
            assigned[int(m.group(1))] = f
        elif f.suffix.lower() in VIDEO_EXT:
            loose.append(f)
    for it in items:  # remaining screen recordings take unnamed videos in order
        if not loose:
            break
        if it["n"] in todo and it["n"] not in assigned and it["kind"] == "screen_program":
            assigned[it["n"]] = loose.pop(0)
    for n, f in assigned.items():
        it = todo[n]
        it.update(status="ready", file=str(f), note="")
        if f.suffix.lower() in VIDEO_EXT:
            info = ma.probe(f)
            it["media"] = {"duration": info.duration, "width": info.width, "height": info.height}
            it["src_in"] = 0.0
            if info.duration and info.duration < it["t1"] - it["t0"]:
                it["t1"] = round(it["t0"] + info.duration, 2)
    return sorted(assigned)


async def attach_folder(cut_id: int, folder: Path) -> list[int]:
    broll, *_ = _load(cut_id)
    items: list[dict[str, Any]] = broll.get("items") or []
    got = await asyncio.to_thread(match_files, items, folder)
    out_dir = Path(broll.get("dir") or broll_dir(cut_id))
    for it in items:  # the creator's own clip of a source video still gets the link above it
        if it["n"] in got and it["kind"] == "video" and it.get("source"):
            video = it.get("video") or {}
            link = vs.short_link(it["source"]["url"])
            text = f"{video['channel']} · {link}" if video.get("channel") else link
            bar = out_dir / f"{it['n']:02d}_video_link.png"
            await asyncio.to_thread(out_dir.mkdir, parents=True, exist_ok=True)
            await asyncio.to_thread(vs.bar_layer(text).save, bar)
            it.update(bar=str(bar), preview="", note="Pasek z linkiem do filmu jest na ścieżce nad nim.")
    broll["items"] = items
    broll["folder"] = str(folder)
    await save_and_export(cut_id, broll)
    return got


def description_sources(broll: dict[str, Any]) -> str:
    """Sources shown on screen, ready to paste into the video's description (videos with their links)."""
    seen: set[str] = set()
    lines: list[str] = []
    for it in sorted(broll.get("items") or [], key=lambda x: x["t0"]):
        src = it.get("source") or {}
        url = src.get("url", "")
        if not url or url in seen:
            continue
        seen.add(url)
        if is_video_page(url):
            video = it.get("video") or {}
            who = f"{video['channel']} — " if video.get("channel") else ""
            lines.append(f"{who}{src.get('title', '')}: https://{vs.short_link(url)}")
        else:
            lines.append(f"{src.get('title', '')}: {url}")
    return "\n".join(lines)


def todo_markdown(broll: dict[str, Any], title: str) -> str:
    """What the creator still has to do by hand: recordings with file names, pages, pictures."""
    items = [it for it in broll.get("items") or [] if it.get("status") != "ready"]
    lines = [f"# Przebitki do zrobienia — {title}", ""]
    described = description_sources(broll)
    if described:
        lines += [
            "## Źródła do opisu filmu",
            "",
            "Pokazujesz fragmenty tych materiałów — wklej linki do opisu filmu:",
            "",
            *[f"- {x}" for x in described.splitlines()],
            "",
            "## Do zrobienia",
            "",
        ]
    if not items:
        return "\n".join([*lines, "Wszystkie przebitki są gotowe.", ""])
    lines += [
        "Nagrane pliki nazwij tak, jak podano (albo zacznij nazwę od „przebitka-NN”),",
        "wrzuć do jednego folderu i wskaż go w programie (Montaż → Przebitki → „Dodaj moje pliki”).",
        "",
    ]
    for it in items:
        m, s = divmod(int(it["t0"]), 60)
        length = round(it["t1"] - it["t0"], 1)
        head = f"- **{it['n']:02d}** ({m}:{s:02d}, {length} s) {KIND_LABELS.get(it['kind'], it['kind'])}"
        lines.append(head)
        if it["kind"] == "screen_program":
            lines.append(f"  - Nagraj: {it.get('recording', '')} → plik `{it.get('file_name', '')}`")
        if it["kind"] == "video" and it.get("source"):
            moment = f" od {_clock(float(it['at']))}" if it.get("at") is not None else ""
            lines.append(f"  - Film{moment}: {it['source'].get('url', '')} (pokaż z linkiem do filmu)")
        elif it.get("source"):
            lines.append(f"  - Strona: {it['source'].get('url', '')}")
        if it.get("image_prompt"):
            lines.append(f"  - Obraz: {it['image_prompt']}")
        if it.get("note") and it["kind"] != "screen_program":
            lines.append(f"  - {it['note']}")
        lines.append(f"  - Prowadzący mówi: „{it['text'][:160]}”")
    return "\n".join([*lines, ""])
