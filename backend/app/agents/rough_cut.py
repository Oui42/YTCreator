"""RoughCut: a first edit of a raw recording — no LLM, everything local.

1. Speech is found from the audio level (always works, fast).
2. With speech recognition switched on, words get timestamps: repeated takes are removed (the last take
   stays) and the script's headings and "> [EKRAN]" cues are placed where they are actually said.
3. Silences longer than the creator's typical pause (from EditingStyle) are cut out.
4. The result is a Premiere timeline (FCP7 XML) with markers, plus a shot list.

The source file is never changed; Premiere reads it from where it is.
"""

from __future__ import annotations

import asyncio
import logging
import re
import unicodedata
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.core.config import get_settings
from app.core.jobs import JobContext
from app.db.models import ChannelProfile, RoughCut, Script
from app.db.session import get_engine
from app.services import asr, xmeml
from app.services import media_analysis as ma

log = logging.getLogger("ytcreator.roughcut")

DEFAULT_MAX_PAUSE_S = 0.5
DEFAULT_PADDING_S = 0.1
MIN_CLIP_S = 0.2  # shorter kept bits are dropped (clicks, breaths)
PHRASE_GAP_S = 0.7  # a pause this long between words starts a new phrase (a take usually starts after one)
RETAKE_LOOKAHEAD = 2  # a phrase is a retake when one of the next two phrases says the same
RETAKE_SIMILARITY = 0.6
PACE_GAP_FACTOR = 2.5  # suggest a change of shot after this many typical shot lengths without any cue
MIN_PACE_GAP_S = 8.0

_SKIP_SECTIONS = re.compile(
    r"#+\s*(propozycje tytułu|pomysły na miniaturę|źródła|do weryfikacji|opis pod filmem"
    r"|twoje powiązane filmy)",
    re.I,
)  # not spoken (written by the script agent around the script)
_CUE = re.compile(r"^>\s*\[([^\]]+)\]\s*(.*)$")
_CITATION = re.compile(r"\[\d+(?:\s*,\s*\d+)*\]")
_WORD = re.compile(r"[\w']+", re.UNICODE)


def roughcuts_dir() -> Path:
    path = get_settings().resolved_data_dir / "roughcuts"
    path.mkdir(parents=True, exist_ok=True)
    return path


def norm(word: str) -> str:
    text = unicodedata.normalize("NFKD", word.lower())
    return "".join(ch for ch in text if ch.isalnum())


# ---------------- script ----------------


@dataclass
class ScriptEvent:
    token: int  # index of the next spoken word in the script
    kind: str  # section | screen
    text: str


def script_tokens(markdown: str) -> tuple[list[str], list[ScriptEvent]]:
    """Spoken words of the script (normalized) and where headings and cues sit between them."""
    tokens: list[str] = []
    events: list[ScriptEvent] = []
    skip = False
    for raw in markdown.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            skip = bool(_SKIP_SECTIONS.match(line))
            level = len(line) - len(line.lstrip("#"))
            if not skip and level >= 2:
                events.append(ScriptEvent(len(tokens), "section", line.lstrip("#").strip()))
            continue
        if skip:
            continue
        cue = _CUE.match(line)
        if cue:
            label = cue.group(1).strip()
            events.append(ScriptEvent(len(tokens), "screen", f"{label}: {cue.group(2).strip()}".strip(": ")))
            continue
        text = _CITATION.sub(" ", line.lstrip("-*> ").replace("**", ""))
        tokens += [n for n in (norm(w) for w in _WORD.findall(text)) if n]
    return tokens, events


# ---------------- words, phrases, retakes ----------------


@dataclass
class Phrase:
    start: float
    end: float
    words: list[str]  # normalized
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {"start": round(self.start, 2), "end": round(self.end, 2), "text": self.text}


def phrases(words: list[tuple[str, float, float]]) -> list[Phrase]:
    out: list[Phrase] = []
    for text, start, end in words:
        n = norm(text)
        if out and start - out[-1].end < PHRASE_GAP_S:
            p = out[-1]
            p.end = end
            p.text += " " + text
            if n:
                p.words.append(n)
        else:
            out.append(Phrase(start, end, [n] if n else [], text))
    return [p for p in out if p.words]


def find_retakes(items: list[Phrase]) -> list[int]:
    """Indexes of phrases said again right after (the creator restarted the sentence)."""
    dropped: list[int] = []
    for i, p in enumerate(items):
        for j in range(i + 1, min(len(items), i + 1 + RETAKE_LOOKAHEAD)):
            q = items[j]
            head = q.words[: len(p.words) + 2]
            if not head:
                continue
            short_restart = len(p.words) <= 3 and q.words[: len(p.words)] == p.words
            same_start = p.words[0] == q.words[0] or p.words[:2] == q.words[1:3]
            similar = SequenceMatcher(None, p.words, head, autojunk=False).ratio() >= RETAKE_SIMILARITY
            if short_restart or (same_start and similar and len(p.words) >= 2):
                dropped.append(i)
                break
    return dropped


RESTART_GAP_S = 0.25  # a restart without a long pause still has at least this short break
RESTART_LOOKBACK = 12  # words


def find_restarts(words: list[tuple[str, float, float]]) -> list[tuple[int, int]]:
    """Word ranges [i, j) said again from word j on (same two words after a short break) — earlier take."""
    keys = [norm(w) for w, _, _ in words]
    out: list[tuple[int, int]] = []
    floor = 0
    for j in range(1, len(words) - 1):
        if words[j][1] - words[j - 1][2] < RESTART_GAP_S or not keys[j]:
            continue
        for i in range(max(floor, j - RESTART_LOOKBACK), j):
            if keys[i] == keys[j] and keys[i + 1] == keys[j + 1] and i + 1 < j:
                out.append((i, j))
                floor = j
                break
    return out


def retake_holes(
    words: list[tuple[str, float, float]], remove: bool
) -> tuple[list[tuple[float, float]], list[dict[str, Any]]]:
    """Time ranges to cut (earlier takes) and their text, from phrases and from restarts inside a phrase."""
    if not remove or not words:
        return [], []
    starts = [w[1] for w in words]

    def next_start(t: float) -> float:
        """The cut runs up to the next word said after the dropped take (its trailing sound goes too)."""
        return next((x for x in starts if x > t + 0.01), t + 0.05)

    found: list[tuple[float, float, str]] = []
    items = phrases(words)
    for i in find_retakes(items):
        found.append((items[i].start, items[i].end, items[i].text))
    for i, j in find_restarts(words):
        start, end = words[i][1], words[j - 1][2]
        if not any(s <= start and end <= e for s, e, _ in found):
            found.append((start, end, " ".join(w for w, _, _ in words[i:j])))
    found.sort()
    holes = [(s - 0.05, next_start(e) - 0.05) for s, e, _ in found]
    info = [{"start": round(s, 2), "end": round(e, 2), "text": t} for s, e, t in found]
    return holes, info


# ---------------- cutting ----------------


def subtract(
    segments: list[tuple[float, float]], holes: list[tuple[float, float]]
) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for s, e in segments:
        pieces = [(s, e)]
        for hs, he in holes:
            nxt: list[tuple[float, float]] = []
            for ps, pe in pieces:
                if he <= ps or hs >= pe:
                    nxt.append((ps, pe))
                    continue
                if hs > ps:
                    nxt.append((ps, hs))
                if he < pe:
                    nxt.append((he, pe))
            pieces = nxt
        out += pieces
    return [(s, e) for s, e in out if e - s > 0.05]


def keep_segments(
    speech: list[tuple[float, float]], duration: float, max_pause: float, padding: float
) -> list[tuple[float, float]]:
    """Speech joined across short pauses, padded; long silences fall out between the pieces."""
    groups: list[list[float]] = []
    for s, e in sorted(speech):
        if groups and s - groups[-1][1] <= max_pause:
            groups[-1][1] = max(groups[-1][1], e)
        else:
            groups.append([s, e])
    out: list[tuple[float, float]] = []
    for s, e in groups:
        s, e = max(0.0, s - padding), min(duration, e + padding)
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], e)
        else:
            out.append((s, e))
    return [(round(s, 3), round(e, 3)) for s, e in out if e - s >= MIN_CLIP_S]


def to_timeline(clips: list[tuple[float, float]], src: float) -> float:
    """Timeline time of a source time (a removed moment maps to the start of the next clip)."""
    t = 0.0
    for s, e in clips:
        if src < s:
            return t
        if src <= e:
            return t + (src - s)
        t += e - s
    return t


# ---------------- markers ----------------


@dataclass
class Shot:
    t: float  # timeline seconds
    kind: str  # section | screen | pace
    text: str
    approx: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self) | {"t": round(self.t, 2)}


def place_events(
    events: list[ScriptEvent],
    tokens: list[str],
    words: list[tuple[str, float, float]],
    clips: list[tuple[float, float]],
) -> list[Shot]:
    total = sum(e - s for s, e in clips)
    if not events:
        return []
    spoken = [norm(w) for w, _, _ in words]
    mapping: dict[int, int] = {}
    if words and tokens:
        matcher = SequenceMatcher(None, tokens, spoken, autojunk=False)
        for block in matcher.get_matching_blocks():
            for k in range(block.size):
                mapping[block.a + k] = block.b + k
    matched = sorted(mapping)
    shots: list[Shot] = []
    for ev in events:
        nxt = next((i for i in matched if i >= ev.token), None)
        if nxt is not None and len(matched) >= max(5, len(tokens) // 20):
            src = words[mapping[nxt]][1]
            shots.append(Shot(to_timeline(clips, src), ev.kind, ev.text))
        else:  # no recognised speech: spread by position in the script
            frac = ev.token / max(1, len(tokens))
            shots.append(Shot(frac * total, ev.kind, ev.text, approx=True))
    return shots


def timeline_words(
    words: list[tuple[str, float, float]], clips: list[tuple[float, float]]
) -> list[list[Any]]:
    """Recognised words that stayed in the edit, with times on the timeline (for placing b-roll)."""
    out: list[list[Any]] = []
    offset = 0.0
    k = 0
    for s, e in clips:
        while k < len(words) and words[k][1] < s:
            k += 1
        while k < len(words) and words[k][1] < e:
            w, ws, we = words[k]
            out.append([w, round(offset + ws - s, 2), round(offset + min(we, e) - s, 2)])
            k += 1
        offset += e - s
    return out


def pace_marks(shots: list[Shot], clips: list[tuple[float, float]], every_s: float) -> list[Shot]:
    """Where nothing changes on screen for long, suggest a change of shot at a natural cut."""
    gap_limit = max(MIN_PACE_GAP_S, PACE_GAP_FACTOR * every_s)
    total = sum(e - s for s, e in clips)
    joins: list[float] = []
    t = 0.0
    for s, e in clips[:-1]:
        t += e - s
        joins.append(t)
    times = sorted([0.0, *[s.t for s in shots], total])
    out: list[Shot] = []
    for a, b in zip(times, times[1:], strict=False):
        cursor = a
        while b - cursor > gap_limit:
            target = cursor + every_s * 2
            candidates = [j for j in joins if cursor + every_s <= j <= b - every_s]
            at = min(candidates, key=lambda j: abs(j - target)) if candidates else target
            if at <= cursor or at >= b:
                break
            out.append(Shot(at, "pace", "Zmiana kadru albo przebitka"))
            cursor = at
    return out


# ---------------- job ----------------


def defaults(profile: ChannelProfile) -> dict[str, Any]:
    rc = (profile.editing_style or {}).get("rough_cut") or {}
    return {
        "max_pause_s": float(rc.get("max_pause_s", DEFAULT_MAX_PAUSE_S)),
        "padding_s": float(rc.get("padding_s", DEFAULT_PADDING_S)),
        "broll_every_s": float(rc.get("broll_every_s", 6.0)),
        "from_style": bool(rc),
        "asr": asr.ready() is not None,
    }


async def run_rough_cut(ctx: JobContext, cut_id: int) -> dict[str, Any]:
    with Session(get_engine()) as s:
        cut = s.get(RoughCut, cut_id)
        assert cut is not None
        profile = s.get(ChannelProfile, cut.profile_id)
        assert profile is not None
        script = s.get(Script, cut.script_id) if cut.script_id else None
        source = Path(cut.source_path)
        cfg = {**defaults(profile), **(cut.settings or {})}
        language = profile.language or None
        script_md = script.draft_md if script else ""
        name = (script.title if script else source.stem)[:80]
    try:
        return await _run(ctx, cut_id, source, cfg, language, script_md, name)
    except BaseException as exc:
        with Session(get_engine()) as s:
            failed = s.get(RoughCut, cut_id)
            if failed is not None:
                failed.status = "failed"
                failed.result = {"error": str(exc)[:300]}
                s.add(failed)
                s.commit()
        raise


async def _run(
    ctx: JobContext,
    cut_id: int,
    source: Path,
    cfg: dict[str, Any],
    language: str | None,
    script_md: str,
    name: str,
) -> dict[str, Any]:
    ctx.progress(0.02, "Sprawdzam nagranie…", force=True)
    info = await asyncio.to_thread(ma.probe, source)
    if not info.has_audio:
        raise ValueError(
            "To nagranie nie ma dźwięku — wstępny montaż szuka mowy, więc potrzebuje ścieżki audio."
        )
    ctx.progress(0.05, "Szukam mowy i ciszy…", force=True)
    speech = ma.speech_segments(ma.speech_mask(await asyncio.to_thread(ma.audio_energy, source)))
    if not speech:
        raise ValueError("Nie znalazłem mowy w nagraniu.")

    words: list[tuple[str, float, float]] = []
    model = asr.ready() if cfg.get("use_asr", True) else None
    if model:
        state = {"done": 0.0, "stop": False}

        def keep_going(seconds: float) -> bool:
            state["done"] = seconds
            return not state["stop"]

        task = asyncio.ensure_future(
            asyncio.to_thread(asr.transcribe_words, source, model, language, keep_going)
        )
        while not task.done():
            await asyncio.sleep(0.5)
            if ctx.cancelled:
                state["stop"] = True
            else:
                frac = min(1.0, state["done"] / max(info.duration, 1))
                ctx.progress(
                    0.1 + 0.75 * frac, f"Rozpoznaję mowę: {_clock(state['done'])} z {_clock(info.duration)}"
                )
        words = await task
        ctx.check()

    ctx.progress(0.88, "Układam oś czasu…", force=True)
    holes, retakes = retake_holes(words, bool(cfg.get("remove_retakes", True)))
    clips = keep_segments(subtract(speech, holes), info.duration, cfg["max_pause_s"], cfg["padding_s"])
    tokens, events = script_tokens(script_md)
    shots = place_events(events, tokens, words, clips)
    shots += pace_marks(shots, clips, cfg["broll_every_s"])
    shots.sort(key=lambda s: s.t)
    timeline = sum(e - s for s, e in clips)

    xml = build_xml(
        name,
        source,
        info.to_dict(),
        clips,
        [sh.to_dict() for sh in shots],
    )
    out = roughcuts_dir() / f"{cut_id}_{_slug(name)}.xml"
    await asyncio.to_thread(out.write_bytes, xml)

    stats: dict[str, Any] = {
        "source_s": round(info.duration, 1),
        "timeline_s": round(timeline, 1),
        "removed_s": round(info.duration - timeline, 1),
        "clips": len(clips),
        "retakes": len(retakes),
        "words": len(words),
        "asr": bool(model),
    }
    result = {
        "clips": [[s, e] for s, e in clips],
        "retakes": retakes,
        "shots": [s.to_dict() for s in shots],
        "words": timeline_words(words, clips),
        "stats": stats,
    }
    with Session(get_engine()) as s:
        cut = s.get(RoughCut, cut_id)
        assert cut is not None
        cut.status = "done"
        cut.media = info.to_dict()
        cut.result = result
        cut.xml_path = str(out)
        s.add(cut)
        s.commit()
    return stats


def build_xml(
    name: str,
    source: Path,
    media: dict[str, Any],
    clips: list[tuple[float, float]] | list[list[float]],
    shots: list[dict[str, Any]],
    overlays: list[xmeml.Overlay] | None = None,
    extra_markers: list[xmeml.Marker] | None = None,
) -> bytes:
    """The Premiere timeline of a cut: V1/A1 the recording, markers, and (stage 6) b-roll on V2."""
    markers = [
        xmeml.Marker(
            float(sh["t"]),
            str(sh["text"])[:60],
            ("≈ " if sh.get("approx") else "")
            + {"section": "Sekcja", "screen": "Ekran"}.get(sh["kind"], "Tempo"),
        )
        for sh in shots
    ]
    markers += extra_markers or []
    markers.sort(key=lambda m: m.at)
    return xmeml.build(
        name=f"{name} — wstępny montaż",
        source=source,
        duration_s=float(media["duration"]),
        width=int(media["width"]),
        height=int(media["height"]),
        fps=float(media["fps"]),
        sample_rate=int(media["sample_rate"]),
        audio_channels=int(media.get("channels", 0)),
        has_video=int(media["width"]) > 0,
        clips=[xmeml.Clip(float(s), float(e)) for s, e in clips],
        markers=markers,
        overlays=overlays,
    )


def _clock(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def _slug(text: str) -> str:
    ascii_ = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-zA-Z0-9]+", "-", ascii_).strip("-").lower()[:50] or "montaz"


def shot_list_markdown(cut: RoughCut, title: str) -> str:
    lines = [f"# Lista ujęć — {title}", ""]
    stats = (cut.result or {}).get("stats", {})
    if stats:
        lines.append(
            f"Nagranie {_clock(stats.get('source_s', 0))} → po montażu {_clock(stats.get('timeline_s', 0))}"
            f" (usunięto {_clock(stats.get('removed_s', 0))}, powtórek: {stats.get('retakes', 0)})."
        )
        lines.append("")
    lines += ["| Czas | Rodzaj | Co zrobić |", "|---|---|---|"]
    kinds = {"section": "Sekcja", "screen": "Ekran", "pace": "Tempo"}
    for sh in (cut.result or {}).get("shots", []):
        approx = "≈" if sh.get("approx") else ""
        text = str(sh.get("text", "")).replace("|", "/")
        lines.append(f"| {approx}{_clock(sh['t'])} | {kinds.get(sh['kind'], sh['kind'])} | {text} |")
    return "\n".join(lines) + "\n"
