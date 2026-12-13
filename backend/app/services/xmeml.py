"""Final Cut Pro 7 XML (xmeml v4) — the timeline format Adobe Premiere Pro imports with File → Import.

One source file, cut into clips placed back to back on V1 and A1(/A2), plus sequence markers.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree as ET

NTSC = {23.976: 24, 29.97: 30, 59.94: 60, 47.952: 48, 119.88: 120}


@dataclass
class Rate:
    timebase: int
    ntsc: bool
    fps: float  # real frames per second

    @classmethod
    def from_fps(cls, fps: float) -> Rate:
        for real, base in NTSC.items():
            if abs(fps - real) < 0.01:
                return cls(base, True, base * 1000 / 1001)
        base = max(1, round(fps))
        return cls(base, False, float(base))

    def frames(self, seconds: float) -> int:
        return int(round(seconds * self.fps))

    def element(self) -> ET.Element:
        rate = ET.Element("rate")
        ET.SubElement(rate, "timebase").text = str(self.timebase)
        ET.SubElement(rate, "ntsc").text = "TRUE" if self.ntsc else "FALSE"
        return rate


@dataclass
class Clip:
    src_in: float  # seconds in the source file
    src_out: float


@dataclass
class Marker:
    at: float  # seconds on the timeline
    name: str
    comment: str = ""


def path_url(path: Path) -> str:
    """file://localhost/C:/Users/... with spaces and non-ASCII characters percent-encoded."""
    posix = path.resolve().as_posix()
    if not posix.startswith("/"):
        posix = "/" + posix
    return "file://localhost" + quote(posix, safe="/:")


def _text(parent: ET.Element, tag: str, value: object) -> ET.Element:
    el = ET.SubElement(parent, tag)
    el.text = str(value)
    return el


def build(
    *,
    name: str,
    source: Path,
    duration_s: float,
    width: int,
    height: int,
    fps: float,
    sample_rate: int,
    audio_channels: int,
    has_video: bool,
    clips: list[Clip],
    markers: list[Marker],
) -> bytes:
    rate = Rate.from_fps(fps)
    total_src = rate.frames(duration_s)
    seq_len = sum(rate.frames(c.src_out) - rate.frames(c.src_in) for c in clips)
    channels = max(0, min(2, audio_channels))

    root = ET.Element("xmeml", version="4")
    seq = ET.SubElement(root, "sequence", id="sequence-1")
    _text(seq, "name", name)
    _text(seq, "duration", seq_len)
    seq.append(rate.element())
    tc = ET.SubElement(seq, "timecode")
    tc.append(rate.element())
    _text(tc, "string", "00:00:00:00")
    _text(tc, "frame", 0)
    _text(tc, "displayformat", "NDF")
    media = ET.SubElement(seq, "media")

    def file_element(first: bool) -> ET.Element:
        f = ET.Element("file", id="file-1")
        if not first:
            return f  # later references point at the first full definition
        _text(f, "name", source.name)
        _text(f, "pathurl", path_url(source))
        f.append(rate.element())
        _text(f, "duration", total_src)
        fm = ET.SubElement(f, "media")
        if has_video:
            fv = ET.SubElement(fm, "video")
            sc = ET.SubElement(fv, "samplecharacteristics")
            sc.append(rate.element())
            _text(sc, "width", width)
            _text(sc, "height", height)
        if channels:
            fa = ET.SubElement(fm, "audio")
            sc = ET.SubElement(fa, "samplecharacteristics")
            _text(sc, "depth", 16)
            _text(sc, "samplerate", sample_rate or 48000)
            _text(fa, "channelcount", channels)
        return f

    # place clips back to back
    placed: list[tuple[int, int, int, int]] = []  # timeline start, end, source in, out (frames)
    cursor = 0
    for c in clips:
        src_in, src_out = rate.frames(c.src_in), rate.frames(c.src_out)
        if src_out <= src_in:
            continue
        placed.append((cursor, cursor + src_out - src_in, src_in, src_out))
        cursor += src_out - src_in

    tracks: list[tuple[str, int]] = []  # (media type, track index in the source)
    if has_video:
        tracks.append(("video", 1))
    tracks += [("audio", i + 1) for i in range(channels)]
    first_file = True

    def clip_id(kind: str, track: int, n: int) -> str:
        return f"clipitem-{kind[0]}{track}-{n + 1}"

    video_el = ET.SubElement(media, "video")
    fmt = ET.SubElement(video_el, "format")
    sc = ET.SubElement(fmt, "samplecharacteristics")
    sc.append(rate.element())
    _text(sc, "width", width or 1920)
    _text(sc, "height", height or 1080)
    _text(sc, "pixelaspectratio", "square")
    audio_el = ET.SubElement(media, "audio")
    _text(audio_el, "numOutputChannels", 2)

    for kind, track_index in tracks:
        parent = video_el if kind == "video" else audio_el
        track = ET.SubElement(parent, "track")
        for n, (start, end, src_in, src_out) in enumerate(placed):
            item = ET.SubElement(track, "clipitem", id=clip_id(kind, track_index, n))
            _text(item, "name", source.name)
            _text(item, "enabled", "TRUE")
            _text(item, "duration", total_src)
            item.append(rate.element())
            _text(item, "start", start)
            _text(item, "end", end)
            _text(item, "in", src_in)
            _text(item, "out", src_out)
            item.append(file_element(first_file))
            first_file = False
            if kind == "audio":
                st = ET.SubElement(item, "sourcetrack")
                _text(st, "mediatype", "audio")
                _text(st, "trackindex", track_index)
            for other_kind, other_track in tracks:  # keep picture and sound together when moved
                link = ET.SubElement(item, "link")
                _text(link, "linkclipref", clip_id(other_kind, other_track, n))
                _text(link, "mediatype", other_kind)
                _text(link, "trackindex", other_track)
                _text(link, "clipindex", n + 1)

    for m in markers:
        mk = ET.SubElement(seq, "marker")
        _text(mk, "name", m.name)
        _text(mk, "comment", m.comment)
        _text(mk, "in", rate.frames(m.at))
        _text(mk, "out", -1)

    ET.indent(root)
    body = ET.tostring(root, encoding="unicode")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>\n' + body + "\n").encode("utf-8")
