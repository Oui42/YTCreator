"""Someone else's video as b-roll (stage 6): a frame or a short clip, always shown with a link to the video.

The creator decided (2026-12-13) that frames and clips from YouTube videos may be used when the link to the
video is on screen (and in the description). Metadata comes from yt-dlp without downloading (title, channel,
chapters, "most replayed" heatmap); the picture-only H.264 stream is downloaded once per video into the
cut's b-roll folder (no ffmpeg: one stream, no merging), and Premiere takes the clip's in-point from the XML.
"""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from PIL import Image

from app.services import graphics
from app.services.thumbs import HEIGHT, WIDTH

log = logging.getLogger(__name__)

VIDEO_HOSTS = {"youtube.com", "youtu.be", "vimeo.com", "tiktok.com", "twitch.tv", "dailymotion.com"}
# picture only, H.264 in MP4 (Premiere reads it), up to 1080p — at least 720p at 30 fps first
# (half the size of 60 fps); the last resort is the small 360p file with sound
_AVC = "bestvideo[vcodec^=avc1][ext=mp4][height<=1080]"
FORMATS = (f"{_AVC}[height>=720][fps<=30]/{_AVC}", "18")
MAX_FILE_MB = 700
SKIP_START_S = 15.0  # intros and "subscribe" parts are rarely what the sentence is about
SKIP_END_S = 20.0  # end screens and credits (at most 8% of the video)
MIN_DISTANCE_S = 4.0  # two clips from one video do not show the same moment
MAX_USES = 6
_ID = re.compile(r"^[\w-]{11}$")


def _host(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.").removeprefix("m.")


def is_video_page(url: str) -> bool:
    return _host(url) in VIDEO_HOSTS


def youtube_id(url: str) -> str | None:
    p = urlparse(url)
    host = _host(url)
    if host == "youtu.be":
        vid = p.path.strip("/").split("/")[0]
    elif host == "youtube.com":
        if p.path.startswith(("/shorts/", "/embed/", "/live/")):
            vid = p.path.split("/")[2] if len(p.path.split("/")) > 2 else ""
        else:
            vid = (parse_qs(p.query).get("v") or [""])[0]
    else:
        return None
    return vid if _ID.match(vid) else None


def short_link(url: str, at: float | None = None) -> str:
    """Link for the screen and the description: youtu.be/ID (with ?t= when a moment is given)."""
    vid = youtube_id(url)
    if vid:
        return f"youtu.be/{vid}" + (f"?t={int(at)}" if at else "")
    p = urlparse(url)
    return (_host(url) + p.path).rstrip("/")


@dataclass
class VideoInfo:
    url: str
    id: str
    title: str = ""
    channel: str = ""
    duration: float = 0.0
    chapters: list[dict[str, Any]] = field(default_factory=list)  # {start, end, title}
    heatmap: list[dict[str, float]] = field(default_factory=list)  # {start, end, value}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VideoInfo:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


def info(url: str) -> VideoInfo:
    """Public metadata of a video (blocking, network)."""
    import yt_dlp

    opts = {"quiet": True, "no_warnings": True, "skip_download": True, "noprogress": True}
    with yt_dlp.YoutubeDL(opts) as y:
        data = y.extract_info(url, download=False) or {}
    return VideoInfo(
        url=url,
        id=str(data.get("id") or youtube_id(url) or ""),
        title=str(data.get("title") or ""),
        channel=str(data.get("channel") or data.get("uploader") or ""),
        duration=float(data.get("duration") or 0),
        chapters=[
            {"start": float(c["start_time"]), "end": float(c["end_time"]), "title": str(c.get("title") or "")}
            for c in data.get("chapters") or []
            if c.get("start_time") is not None and c.get("end_time") is not None
        ],
        heatmap=[
            {
                "start": float(h["start_time"]),
                "end": float(h["end_time"]),
                "value": float(h.get("value") or 0),
            }
            for h in data.get("heatmap") or []
            if h.get("start_time") is not None and h.get("end_time") is not None
        ],
    )


def max_uses(video: VideoInfo) -> int:
    """How many b-rolls one source video may give (about one per minute, 2–6)."""
    return max(2, min(MAX_USES, int(video.duration // 60)))


def pick_moment(
    video: VideoInfo, length: float, chapter: int | None = None, taken: list[float] | None = None
) -> float:
    """Where the clip starts: inside the chosen chapter, at the most replayed part, away from other clips."""
    taken = taken or []
    dur = video.duration
    if dur <= 0:
        return 0.0
    lo = min(SKIP_START_S, dur * 0.1)
    hi = max(lo, dur - length - min(SKIP_END_S, max(1.0, dur * 0.08)))
    windows = [(lo, hi)]
    if chapter is not None and 0 <= chapter < len(video.chapters):
        ch = video.chapters[chapter]
        c_lo, c_hi = max(lo, ch["start"]), min(hi, ch["end"] - length)
        if c_hi >= c_lo:
            windows.insert(0, (c_lo, c_hi))  # the chapter first, the whole video when it is taken
    gap = max(MIN_DISTANCE_S, length + 1)
    first: float | None = None
    for w_lo, w_hi in windows:
        candidates = [
            max(w_lo, min(w_hi, h["start"] - 1.0))
            for h in sorted(video.heatmap, key=lambda h: -h["value"])
            if w_lo - 1 <= h["start"] <= w_hi + 1
        ]
        candidates += [w_lo + (w_hi - w_lo) * f for f in (0.3, 0.5, 0.7, 0.15, 0.85, 0.4, 0.6, 0.0, 1.0)]
        first = candidates[0] if first is None else first
        for t in candidates:
            if all(abs(t - x) >= gap for x in taken):
                return round(t, 1)
    return round(first or lo, 1)


def video_path(folder: Path, video_id: str) -> Path | None:
    files = [p for p in folder.glob(f"{video_id}.*") if not p.name.endswith((".part", ".ytdl"))]
    return files[0] if files else None


def download(url: str, video_id: str, folder: Path) -> Path:
    """The picture stream of a video, once per cut (blocking, network)."""
    import yt_dlp

    folder.mkdir(parents=True, exist_ok=True)
    existing = video_path(folder, video_id)
    if existing:
        return existing
    last: Exception | None = None
    for fmt in FORMATS:
        opts = {
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "format": fmt,
            "outtmpl": str(folder / f"{video_id}.%(ext)s"),
            "max_filesize": MAX_FILE_MB * 1024 * 1024,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as y:
                y.download([url])
        except yt_dlp.utils.DownloadError as exc:
            last = exc
            continue
        path = video_path(folder, video_id)
        if path:
            return path
    raise RuntimeError(f"Nie udało się pobrać filmu: {last}" if last else "Nie udało się pobrać filmu.")


def frame(path: Path, at: float) -> Image.Image:
    """The picture at `at` seconds, filling a 1920×1080 frame (blocking)."""
    import av

    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        tb = float(stream.time_base or 1)
        container.seek(int(max(0.0, at) / tb), stream=stream, backward=True)
        picture: Image.Image | None = None
        for f in container.decode(stream):
            picture = f.to_image()  # type: ignore[no-untyped-call]
            if f.pts is not None and f.pts * tb >= at:
                break
    if picture is None:
        raise RuntimeError("Nie udało się odczytać kadru z filmu.")
    return cover(picture.convert("RGBA"))


def cover(img: Image.Image) -> Image.Image:
    scale = max(WIDTH / img.width, HEIGHT / img.height)
    resized = img.resize((round(img.width * scale), round(img.height * scale)), Image.Resampling.LANCZOS)
    x, y = (resized.width - WIDTH) // 2, (resized.height - HEIGHT) // 2
    return resized.crop((x, y, x + WIDTH, y + HEIGHT))


def label(video: VideoInfo, at: float | None = None) -> str:
    """What the source bar says: channel and the link to the video."""
    link = short_link(video.url, at)
    return f"{video.channel} · {link}" if video.channel else link


def bar_layer(text: str) -> Image.Image:
    """Transparent frame with only the source bar — put above a clip (Premiere shows the clip under it)."""
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    graphics.source_bar(layer, text)
    return layer
