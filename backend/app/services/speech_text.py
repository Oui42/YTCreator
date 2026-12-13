"""Script → text to read aloud (stage 7, voice-over): what the host says, written the way it is spoken.

Leaves out what is not spoken (title/thumbnail ideas, sources, "to check", [EKRAN] cues, citation numbers,
markdown, all hook variants but the first), applies the creator's pronunciation dictionary (whole words), and
writes numbers, percentages, decimals and common abbreviations out in Polish. The result is split into chunks
of whole sentences (the TTS model reads short pieces best), each with its section and the pause after it.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from typing import Any

from num2words import num2words

MAX_CHUNK_CHARS = 220  # one TTS call; longer pieces drift (rushed speech, skipped words)
DEFAULT_PAUSE_S = 0.4  # between sentences, when the channel's pace is unknown
SECTION_PAUSE_S = 0.9

_SKIP = re.compile(
    r"#+\s*(propozycje tytułu|pomysły na miniaturę|źródła|do weryfikacji|opis pod filmem"
    r"|twoje powiązane filmy)",
    re.I,
)
_RULE = re.compile(r"^(-{3,}|\*{3,}|_{3,})$")
_VARIANTS = re.compile(r"#+\s*haczyk", re.I)
_CUE = re.compile(r"^>\s*\[[^\]]+\]")
_CITE = re.compile(r"\s*\[\d+(?:\s*,\s*\d+)*\]")
_LIST_NUMBER = re.compile(r"^\s*(?:\d+[.)]|[-*+])\s+")
_TIMING = re.compile(r"_?\(~[^)]*\)_?")
_MD = re.compile(r"(\*\*|__|\*|_|`|~~)")
_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_SENTENCE = re.compile(r"(?<=[.!?…])\s+(?=[A-ZĄĆĘŁŃÓŚŹŻ0-9„\"(])")

# general Polish abbreviations (the creator's own words go into the editable dictionary)
ABBREVIATIONS = {
    "np.": "na przykład",
    "itd.": "i tak dalej",
    "itp.": "i tym podobne",
    "tzw.": "tak zwany",
    "m.in.": "między innymi",
    "ok.": "około",
    "tj.": "to jest",
    "wg": "według",
    "dot.": "dotyczący",
    "godz.": "godzina",
    "min.": "minimum",
    "max.": "maksimum",
    "zł": "złotych",
    "%": " procent",
    "&": " i ",
}
# suggestions shown to every creator at first (edited per channel in the voice settings)
DEFAULT_LEXICON = {
    "AI": "a i",
    "3D": "trzy de",
    "2D": "dwa de",
    "GPU": "dżi pi ju",
    "CPU": "si pi ju",
    "RGB": "er gie be",
    "UI": "ju aj",
    "YouTube": "jutub",
    "YouTube'a": "jutuba",
    "YouTubie": "jutubie",
}

_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:[  ]\d{3})+|\d+)(?:[.,](\d+))?(?![\w])")


@dataclass
class Chunk:
    n: int
    text: str  # as written in the script (for subtitles)
    spoken: str  # as it should be read
    section: str
    pause_after: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _number_words(whole: str, frac: str | None) -> str:
    value = int(re.sub(r"[  ]", "", whole))
    words = str(num2words(value, lang="pl"))
    if frac:
        frac_words = (
            " ".join(str(num2words(int(d), lang="pl")) for d in frac) if frac.startswith("0") else None
        )
        words += " przecinek " + (frac_words or str(num2words(int(frac), lang="pl")))
    return words


def apply_lexicon(text: str, lexicon: dict[str, str]) -> str:
    for written, spoken in sorted(lexicon.items(), key=lambda kv: -len(kv[0])):
        if not written.strip():
            continue
        text = re.sub(rf"(?<![\w']){re.escape(written)}(?![\w'])", spoken, text)
    return text


def speakable(text: str, lexicon: dict[str, str] | None = None) -> str:
    """One piece of text, written the way it is read."""
    out = apply_lexicon(text, lexicon or {})
    for abbr, full in ABBREVIATIONS.items():
        if abbr.isalpha() or abbr.endswith("."):
            out = re.sub(rf"(?<![\w]){re.escape(abbr)}(?![\w])", full, out)
        else:
            out = out.replace(abbr, full)
    out = re.sub(r"(\d)\s*[x×]\s*(?=\s|$)", r"\1 razy", out)
    out = re.sub(r"(\d)\s*[–-]\s*(\d)", r"\1 do \2", out)  # "3–5" → "3 do 5"
    out = _NUMBER.sub(lambda m: _number_words(m.group(1), m.group(2)), out)
    out = out.replace("„", "").replace("”", "").replace('"', "").replace("—", ",").replace("–", ",")
    out = re.sub(r"[()\[\]]", "", out)
    return re.sub(r"\s+", " ", out).strip()


_LABEL = re.compile(r"^(\*\*|__)[^*_]{1,40}:(\*\*|__)\s*|^(\*\*|__)[^*_]{1,40}(\*\*|__):\s*")
_FOOTNOTE = re.compile(r"^\[\d+\]\s")


def _clean(line: str) -> str:
    body = _LIST_NUMBER.sub("", line.lstrip("> "))
    body = _LABEL.sub("", body)  # outline bullets: "**Pożegnanie:** Do zobaczenia…"
    body = _LINK.sub(r"\1", body)
    return _CITE.sub("", _MD.sub("", body)).strip()


def _same_start(hook: str, para: str) -> bool:
    a = re.sub(r"\W+", " ", hook.lower()).strip()
    b = re.sub(r"\W+", " ", para.lower()).strip()
    return bool(a) and (a in b or SequenceMatcher(None, a, b[: len(a) + 20]).ratio() >= 0.8)


def script_text(markdown: str) -> list[tuple[str, str]]:
    """(section, paragraph) pairs of what the host says.

    Nothing before the first "##" section (title, format line); of the hook variants only the first, and only
    when the intro does not already start with it.
    """
    out: list[tuple[str, str]] = []
    section = ""
    started = False
    skip = False
    variants = False
    hook: tuple[str, str] | None = None
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            started = started or line.startswith("##")
            skip = bool(_SKIP.match(line))
            variants = bool(_VARIANTS.match(line))
            if line.startswith("##") and not skip:
                section = _TIMING.sub("", line.lstrip("#")).strip(" _*")
            continue
        if not started or skip or _CUE.match(line) or _RULE.match(line) or _FOOTNOTE.match(line):
            continue
        body = _clean(line)
        if not body:
            continue
        if variants:  # only one hook is recorded: the first variant
            if hook is None:
                hook = (section, body)
            continue
        if hook is not None:
            if not _same_start(hook[1], body):
                out.append(hook)
            hook = None
        out.append((section, body))
    if hook is not None:
        out.append(hook)
    return out


def chunks(
    markdown: str,
    lexicon: dict[str, str] | None = None,
    pause_s: float = DEFAULT_PAUSE_S,
    max_chars: int = MAX_CHUNK_CHARS,
) -> list[Chunk]:
    """Whole sentences grouped into pieces of at most `max_chars` (a longer sentence stays whole)."""
    result: list[Chunk] = []
    pause = max(0.15, min(1.2, pause_s))
    paragraphs = script_text(markdown)
    for i, (section, para) in enumerate(paragraphs):
        sentences = [s.strip() for s in _SENTENCE.split(para) if s.strip()]
        group: list[str] = []
        for s in sentences:
            if group and len(" ".join([*group, s])) > max_chars:
                result.append(Chunk(0, " ".join(group), "", section, pause))
                group = []
            group.append(s)
        if group:
            result.append(Chunk(0, " ".join(group), "", section, pause))
        nxt = paragraphs[i + 1][0] if i + 1 < len(paragraphs) else None
        if result and nxt is not None and nxt != section:
            result[-1].pause_after = SECTION_PAUSE_S
        elif result:
            result[-1].pause_after = max(pause, min(1.2, pause * 1.6))  # end of a paragraph
    for n, c in enumerate(result, 1):
        c.n = n
        c.spoken = speakable(c.text, lexicon)
    if result:
        result[-1].pause_after = 0.5
    return result


def _lines(text: str, max_line: int) -> list[str]:
    lines: list[str] = []
    line = ""
    for w in text.split():
        if line and len(line) + 1 + len(w) > max_line:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        lines.append(line)
    return lines


def srt(items: list[tuple[float, float, str]], max_line: int = 42) -> str:
    """Subtitles: (start, end, text) → SRT; lines of at most `max_line` characters, two lines per cue."""
    cues: list[tuple[float, float, str]] = []
    for start, end, text in items:
        lines = _lines(text, max_line)
        parts = ["\n".join(lines[i : i + 2]) for i in range(0, len(lines), 2)]
        total = sum(len(p) for p in parts) or 1
        t = start
        for p in parts:
            dur = (end - start) * len(p) / total
            cues.append((t, t + dur, p))
            t += dur

    def stamp(x: float) -> str:
        ms = int(round(x * 1000))
        h, rest = divmod(ms, 3_600_000)
        m, rest = divmod(rest, 60_000)
        sec, ms = divmod(rest, 1000)
        return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"

    return "".join(f"{i}\n{stamp(a)} --> {stamp(b)}\n{t}\n\n" for i, (a, b, t) in enumerate(cues, 1))


def word_times(text: str, start: float, end: float) -> list[list[Any]]:
    """Words of a chunk with times spread by length — the b-roll planner times sentences with them."""
    words = re.findall(r"[\w'’-]+", text)
    total = sum(len(w) + 1 for w in words) or 1
    out: list[list[Any]] = []
    t = start
    for w in words:
        dur = (end - start) * (len(w) + 1) / total
        out.append([w, round(t, 3), round(t + dur, 3)])
        t += dur
    return out
