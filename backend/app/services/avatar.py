"""Avatar (stage 7c, experiment): the creator's own footage with lips moved to the voice-over (MuseTalk 1.5).

A separate component of the "voice and avatar" add-on (needs the voice part first — the voice-over is its
input). The worker (`app/workers/avatar_worker.py`) runs in the add-on's Python; this module installs it and
runs it as a job. Only footage of the creator's own face is meant to be used (said in the UI) — the consent
recording of stage 7a is required before anything is generated.
"""

from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path
from typing import Any

from sqlmodel import Session

from app.core.jobs import JobContext
from app.db.models import ChannelProfile, Script, Voiceover
from app.db.session import get_engine
from app.services import ai_runtime as rt
from app.services import voice as vc

COMPONENT = "avatar"
PACKAGES = ["face-alignment==1.4.1", "opencv-python-headless", "einops", "av"]
MODELS = [
    ("TMElyralab/MuseTalk", ["musetalkV15/musetalk.json", "musetalkV15/unet.pth"]),  # MIT
    ("stabilityai/sd-vae-ft-mse", ["config.json", "diffusion_pytorch_model.safetensors"]),  # MIT
    ("openai/whisper-tiny", ["config.json", "model.safetensors", "preprocessor_config.json"]),  # Apache-2.0
]
DOWNLOAD_GB = 4.0
PREVIEW_S = 10.0
MIN_FOOTAGE_S = 5.0  # shorter talking-head shots loop too visibly
MAX_FOOTAGE_S = 20.0  # the worker uses at most this much (forward, then back)
EDGE_S = 0.4  # away from the cuts (fades, the previous shot's last frame)
CLEAN_FPS = 4.0  # frames a second compared when looking for the clean part of a shot
POOL_FPS = 1.0  # the sample of the clean background (the video's head shots)
CLEAN_SIZE = (96, 54)
CLEAN_DIFF = 5.0  # mean change of the picture's sides (0-255); a caption ~13, a punch-in 8-25, noise 2-3
DARK_LEVEL = 12.0  # a black frame (a fade) is not footage
MIN_CLEAN_S = 3.0
SCAN_S = 90.0  # a talking-head shot longer than this is scanned in its middle
OPENING_S = 30.0  # a video's opening often has the title and graphics over the face
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".avi", ".m4v", ".webm", ".mts"}


def status() -> dict[str, Any]:
    return {"installed": rt.component_ready(COMPONENT), "download_gb": DOWNLOAD_GB}


def worker_script() -> Path:
    return Path(__file__).resolve().parent.parent / "workers" / "avatar_worker.py"


async def install(ctx: JobContext) -> dict[str, Any]:
    if not rt.component_ready(vc.COMPONENT):
        raise RuntimeError("Najpierw zainstaluj dodatek „Głos i avatar” (część głosowa).")
    await rt.pip(ctx, PACKAGES, 0.0, 0.2, "Instaluję wykrywanie twarzy…", steps=30)
    code = (
        "import json, sys\nfrom huggingface_hub import hf_hub_download\n"
        "for repo, files in json.loads(sys.argv[1]):\n"
        "    for f in files:\n        print(hf_hub_download(repo, f), flush=True)\n"
        "import face_alignment\n"  # downloads the face detector and landmark weights (adrianbulat.com)
        "face_alignment.FaceAlignment(face_alignment.LandmarksType.TWO_D, device='cpu')\n"
    )
    await rt.run(
        [str(rt.python_exe()), "-c", code, json.dumps(MODELS)],
        ctx,
        0.2,
        0.78,
        f"Pobieram model avatara (ok. {DOWNLOAD_GB:.0f} GB)…",
        steps=10,
    )
    rt.mark_component(COMPONENT)
    return status()


def footage(editing_style: dict[str, Any], limit: int = 8) -> list[dict[str, Any]]:
    """Talking-head shots of the creator's own videos (found by the editing-style analysis), best first.

    The whole shot is offered: after the download `clean_range` picks its part without captions or reframing.
    One shot at a time (across a cut the framing jumps, and the worker loops the fragment); picture-in-picture
    is skipped (the face is small); the opening of a video goes last (titles and graphics over the face would
    be copied into the avatar); then the longest shots win (fewer visible repeats). A video may give several.
    """
    out: list[dict[str, Any]] = []
    for video in editing_style.get("videos") or []:
        vid = video.get("youtube_id")
        if not vid:
            continue
        for shot in video.get("shots") or []:
            if shot.get("kind") != "talking_head" or shot.get("pip"):
                continue
            a, b = float(shot["start"]) + EDGE_S, float(shot["end"]) - EDGE_S
            if b - a < MIN_FOOTAGE_S:
                continue
            if b - a > SCAN_S:
                mid = (a + b) / 2
                a, b = mid - SCAN_S / 2, mid + SCAN_S / 2
            out.append(
                {
                    "youtube_id": vid,
                    "title": video.get("title") or vid,
                    "start_s": round(a, 1),
                    "end_s": round(b, 1),
                    "seconds": round(b - a, 1),
                    "opening": a < OPENING_S,
                }
            )
    out.sort(key=lambda f: (f["opening"], -f["seconds"]))
    return out[:limit]


def _gray_frames(path: Path, start: float, end: float, fps: float) -> list[tuple[float, Any]]:
    import av
    import numpy as np

    out: list[tuple[float, Any]] = []
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        stream.thread_type = "AUTO"
        base = stream.time_base
        assert base is not None
        container.seek(int(max(0.0, start - 1.0) / base), stream=stream, backward=True)
        nxt = start
        for frame in container.decode(stream):
            if frame.pts is None:
                continue
            t = float(frame.pts * base)
            if t < nxt:
                continue
            if t > end:
                break
            small = frame.to_image().convert("L").resize(CLEAN_SIZE)  # type: ignore[no-untyped-call]
            out.append((t, np.asarray(small, dtype=np.float32)))
            nxt += 1.0 / fps
    return out


def _sides() -> Any:
    import numpy as np

    w, h = CLEAN_SIZE
    side = np.zeros((h, w), dtype=bool)
    side[:, : int(w * 0.28)] = True  # the creator sits in the middle
    side[:, int(w * 0.72) :] = True
    return side


def _reference(path: Path, shots: list[tuple[float, float]]) -> Any:
    """The clean background: the look the picture's sides have most often across the video's head shots.

    Captions and graphics change from one to the next, a punch-in is the exception; the set stays.
    """
    import numpy as np

    side = _sides()
    samples = [f for a, b in shots for _, f in _gray_frames(path, a, b, POOL_FPS) if f.mean() >= DARK_LEVEL]
    if not samples:
        return None
    x = np.stack([f[side] for f in samples])
    near = [int((np.abs(x - row).mean(axis=1) < CLEAN_DIFF).sum()) for row in x]
    return x[int(np.argmax(near))]


def _clean_run(path: Path, start: float, end: float, reference: Any) -> tuple[float, float] | None:
    """The longest run of frames whose sides match the clean background (at most MAX_FOOTAGE_S)."""
    import numpy as np

    side = _sides()
    frames = _gray_frames(path, start, end, CLEAN_FPS)
    clean = [
        float(np.abs(f[side] - reference).mean()) < CLEAN_DIFF and float(f.mean()) >= DARK_LEVEL
        for _, f in frames
    ]
    best, run_start = (0, -1), None
    for k, ok in enumerate([*clean, False]):
        if ok and run_start is None:
            run_start = k
        elif not ok and run_start is not None:
            if k - 1 - run_start > best[1] - best[0]:
                best = (run_start, k - 1)
            run_start = None
    if best[1] < 0:
        return None
    a, b = frames[best[0]][0], frames[best[1]][0]
    if b - a > MAX_FOOTAGE_S:
        mid = (a + b) / 2
        a, b = mid - MAX_FOOTAGE_S / 2, mid + MAX_FOOTAGE_S / 2
    return round(a, 2), round(b, 2)


def clean_range(
    path: Path, start: float, end: float, shots: list[tuple[float, float]] | None = None
) -> tuple[float, float]:
    """The part of the chosen talking-head shot where only the creator moves (blocking).

    Captions and graphics over the shot, a punch-in (reframing) or a fade would be copied into the avatar,
    which loops this fragment. When the chosen shot has no clean run of MIN_FOOTAGE_S, the longest clean run
    of the video's other head shots (`shots`) is used; without any clean run the range stays as given.
    """
    if end <= start:
        return start, end
    others = [(a, b) for a, b in shots or [] if b - a >= MIN_CLEAN_S and (b <= start or a >= end)]
    reference = _reference(path, [(start, end), *others])
    if reference is None:
        return start, end
    found = _clean_run(path, start, end, reference)
    if found is None or found[1] - found[0] < MIN_FOOTAGE_S:
        for a, b in sorted(others, key=lambda r: r[0] - r[1]):  # the longest shots first
            if found and b - a <= found[1] - found[0]:
                break  # a shorter shot cannot give a longer run
            run = _clean_run(path, a + EDGE_S, b - EDGE_S, reference)
            if run and (found is None or run[1] - run[0] > found[1] - found[0]):
                found = run
    if found is None or found[1] - found[0] < MIN_CLEAN_S:
        return start, end
    return found


def head_shots(editing_style: dict[str, Any], youtube_id: str) -> list[tuple[float, float]]:
    """All talking-head shots of one video (the sample of its clean background)."""
    for video in editing_style.get("videos") or []:
        if video.get("youtube_id") == youtube_id:
            return [
                (float(s["start"]), float(s["end"]))
                for s in video.get("shots") or []
                if s.get("kind") == "talking_head" and not s.get("pip")
            ]
    return []


def fetch_footage(profile_id: int, youtube_id: str) -> Path:
    """The creator's own video, downloaded once (1080p when available) into the voice folder (blocking)."""
    from app.services import video_sources as vs

    folder = vc.voice_dir(profile_id) / "footage"
    folder.mkdir(parents=True, exist_ok=True)
    done = next((p for p in folder.glob(f"{youtube_id}.*") if p.suffix.lower() in VIDEO_EXT), None)
    return done or vs.download(f"https://www.youtube.com/watch?v={youtube_id}", youtube_id, folder)


def avatar_dir(vo_id: int) -> Path:
    from app.agents.voiceover import voiceover_dir

    return voiceover_dir(vo_id)


def _after_failure(previous: dict[str, Any], exc: BaseException) -> dict[str, Any]:
    """A failed run keeps an earlier finished avatar on the timeline."""
    restore = previous.get("path") and previous.get("status") != "processing"
    return {"status": "done" if restore else "failed", "error": str(exc)[:300] or type(exc).__name__}


def _set(vo_id: int, **fields: Any) -> dict[str, Any]:
    with Session(get_engine()) as s:
        vo = s.get(Voiceover, vo_id)
        assert vo is not None
        vo.avatar = {**(vo.avatar or {}), **fields}
        s.add(vo)
        s.commit()
        return dict(vo.avatar)


async def render(
    ctx: JobContext,
    profile_id: int,
    audio: str,
    out: Path,
    source: Path | None,
    youtube_id: str | None,
    start_s: float,
    end_s: float,
    preview_s: float,
    start: float = 0.0,
    span: float = 1.0,
) -> tuple[dict[str, Any], Path, float, float]:
    """The face (own file or channel video) lip-synced to `audio` → (worker result, source, start, end)."""
    if not rt.component_ready(COMPONENT):
        raise RuntimeError("Najpierw pobierz model avatara.")
    if youtube_id:  # the channel's video: download once, then the part without captions or reframing
        with Session(get_engine()) as s:
            profile = s.get(ChannelProfile, profile_id)
            pool = head_shots(profile.editing_style or {}, youtube_id) if profile else []
        ctx.progress(start, "Pobieram Twój film z kanału…", force=True)
        source = await asyncio.to_thread(fetch_footage, profile_id, youtube_id)
        ctx.progress(start + 0.03 * span, "Szukam fragmentu bez napisów i zmian kadru…", force=True)
        start_s, end_s = await asyncio.to_thread(clean_range, source, start_s, end_s, pool)
        start, span = start + 0.05 * span, span * 0.95
    assert source is not None
    job = {
        "task": "avatar",
        "source": str(source),
        "start_s": start_s,
        "end_s": end_s,
        "audio": audio,
        "out": str(out),
        "preview_s": preview_s,
    }
    async with ctx.llm():
        result = await rt.run_worker(
            ctx,
            worker_script(),
            job,
            out.parent / f"avatar_{int(time.time())}.job.json",
            start,
            span,
            "Tworzę avatara…",
        )
    return result, source, start_s, end_s


async def run(
    ctx: JobContext,
    vo_id: int,
    source: Path | None,
    preview: bool,
    start_s: float = 0.0,
    end_s: float = 0.0,
    youtube_id: str | None = None,
) -> dict[str, Any]:
    with Session(get_engine()) as s:
        vo = s.get(Voiceover, vo_id)
        assert vo is not None
        audio = vo.audio_path or ""
        profile_id = vo.profile_id
        script = s.get(Script, vo.script_id)
        title = script.title if script else "avatar"
    folder = avatar_dir(vo_id)
    out = folder / ("avatar_podglad.mp4" if preview else "avatar.mp4")
    name = f"youtu.be/{youtube_id}" if youtube_id else source.name if source else ""
    previous = _set(vo_id, status="processing", error="", source_name=name, youtube_id=youtube_id)
    try:
        result, used, start_s, end_s = await render(
            ctx,
            profile_id,
            audio,
            out,
            source,
            youtube_id,
            start_s,
            end_s,
            PREVIEW_S if preview else 0,
            0.0,
            0.97,
        )
    except BaseException as exc:
        _set(vo_id, **_after_failure(previous, exc))
        raise
    if preview:
        _set(vo_id, status="preview", preview_path=str(out), source=str(used), start_s=start_s, end_s=end_s)
        return {"preview": True, "seconds_per_frame": result.get("seconds_per_frame")}
    _set(
        vo_id,
        status="done",
        path=str(out),
        media=result["media"],
        source=str(used),
        start_s=start_s,
        end_s=end_s,
        duration=result["media"]["duration"],
    )
    from app.agents import voiceover

    ctx.progress(0.98, "Wstawiam avatara do montażu…", force=True)
    cut_id = await voiceover.assemble(vo_id, title)
    await asyncio.sleep(0)
    return {"rough_cut_id": cut_id, "duration": result["media"]["duration"]}


def video_file(vo: Voiceover) -> Path | None:
    a = vo.avatar or {}
    key = "path" if a.get("status") == "done" else "preview_path"
    path = Path(a.get(key) or "")
    return path if path.is_file() else None
