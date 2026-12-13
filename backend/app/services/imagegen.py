"""Optional local image generator for thumbnail backgrounds (add-on, downloaded on request).

Ollama cannot generate images on Windows, and PyTorch (~3 GB) must not weigh down the installer, so the add-on
is a separate Python (the official embeddable build from python.org) with PyTorch + diffusers, installed into
`<data>/runtime/imagegen`. Generation runs as a separate process (`imagegen_worker.py`) after Ollama has
unloaded its models; when the process exits the GPU memory is free again.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.jobs import JobContext

log = logging.getLogger("ytcreator.imagegen")

PYTHON_VERSION = "3.12.10"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"
TORCH_INDEX_CUDA = "https://download.pytorch.org/whl/cu128"  # includes RTX 50xx (Blackwell)
TORCH_INDEX_CPU = "https://download.pytorch.org/whl/cpu"
PACKAGES = ["diffusers>=0.36", "transformers>=4.50", "accelerate", "safetensors", "sentencepiece", "pillow"]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass(frozen=True)
class ImageModel:
    key: str
    label: str
    repo: str
    variant: str | None
    steps: int
    guidance: float
    width: int
    height: int
    download_gb: float
    min_vram_gb: int  # below this the worker offloads parts of the model to RAM
    license: str


MODELS: dict[str, ImageModel] = {
    "sdxl": ImageModel(
        "sdxl",
        "Stable Diffusion XL (polecany)",
        "stabilityai/stable-diffusion-xl-base-1.0",
        "fp16",
        28,
        6.0,
        1344,
        768,
        7.0,
        10,
        "CreativeML Open RAIL++-M — użycie komercyjne dozwolone",
    ),
    "sdxl-turbo": ImageModel(
        "sdxl-turbo",
        "SDXL Turbo (szybki, słabszy sprzęt)",
        "stabilityai/sdxl-turbo",
        "fp16",
        4,
        0.0,
        1024,
        576,
        7.0,
        8,
        "Stability AI Community License — komercyjnie do 1 mln USD przychodu rocznie",
    ),
}
PROMPT_SUFFIX = ", youtube thumbnail background, high contrast, vivid colors, sharp focus, no text"
NEGATIVE = "text, letters, words, watermark, logo, signature, blurry, low quality, deformed"


def root() -> Path:
    return get_settings().resolved_data_dir / "runtime" / "imagegen"


def python_exe() -> Path:
    return root() / "python" / "python.exe"


def _state_path() -> Path:
    return root() / "state.json"


def read_state() -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(_state_path().read_text(encoding="utf-8"))
        return data
    except (OSError, ValueError):
        return {}


def write_state(**changes: Any) -> None:
    root().mkdir(parents=True, exist_ok=True)
    _state_path().write_text(json.dumps(read_state() | changes), encoding="utf-8")


def worker_script() -> Path:
    return Path(__file__).with_name("imagegen_worker.py")


def model_cache() -> Path:
    return root() / "models"


def status() -> dict[str, Any]:
    state = read_state()
    installed = bool(state.get("installed")) and python_exe().is_file()
    model = MODELS.get(state.get("model", "sdxl"), MODELS["sdxl"])
    downloaded = set(state.get("downloaded", []))
    return {
        "supported": sys.platform == "win32",
        "installed": installed,
        "cuda": state.get("cuda"),
        "model": model.key,
        "model_downloaded": model.key in downloaded,
        "ready": installed and model.key in downloaded,
        "models": {
            k: {
                "label": m.label,
                "download_gb": m.download_gb,
                "license": m.license,
                "downloaded": k in downloaded,
            }
            for k, m in MODELS.items()
        },
        "runtime_gb": 3.5 if state.get("cuda", True) else 1.0,
    }


async def _download(url: str, target: Path, ctx: JobContext, start: float, span: float, label: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    async with (
        httpx.AsyncClient(timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=True) as c,
        c.stream("GET", url) as r,
    ):
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        done = 0
        with target.open("wb") as f:
            async for chunk in r.aiter_bytes(1 << 16):
                f.write(chunk)
                done += len(chunk)
                if total:
                    ctx.progress(start + span * done / total, label)


async def _run(cmd: list[str], ctx: JobContext, start: float, span: float, label: str) -> None:
    """Run a command of the add-on's Python, moving the progress bar while pip works."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        creationflags=_NO_WINDOW,
        env={**os.environ, "PYTHONNOUSERSITE": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1"},
    )
    assert proc.stdout is not None
    tail: list[str] = []
    steps = 0
    while True:
        if ctx.cancelled:
            proc.kill()
            ctx.check()
        line = await proc.stdout.readline()
        if not line:
            break
        text = line.decode(errors="replace").rstrip()
        tail = [*tail[-30:], text]
        if re.match(r"\s*(Collecting|Downloading|Installing)", text):
            steps += 1
            ctx.progress(start + span * min(0.95, steps / 60), label)
    code = await proc.wait()
    if code != 0:
        log.warning("imagegen install failed: %s", "\n".join(tail))
        raise RuntimeError(f"Instalacja dodatku nie powiodła się ({label}): {tail[-1] if tail else code}")


async def install(ctx: JobContext, model_key: str, cuda: bool) -> dict[str, Any]:
    """Python + PyTorch + diffusers (if missing), then the chosen model's files."""
    if sys.platform != "win32":
        raise RuntimeError("Dodatek jest na razie dostępny tylko w systemie Windows.")
    model = MODELS[model_key]
    base = root()
    if not (read_state().get("installed") and python_exe().is_file()):
        shutil.rmtree(base / "python", ignore_errors=True)
        zip_path = base / "python.zip"
        await _download(PYTHON_URL, zip_path, ctx, 0.0, 0.03, "Pobieram Pythona dla dodatku…")
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(base / "python")
        zip_path.unlink(missing_ok=True)
        # the embeddable build ignores site-packages until "import site" is enabled in its ._pth file
        for pth in (base / "python").glob("python*._pth"):
            lines = pth.read_text(encoding="utf-8").splitlines()
            lines = [ln.replace("#import site", "import site") for ln in lines]
            pth.write_text("\n".join([*lines, "Lib\\site-packages"]) + "\n", encoding="utf-8")
        get_pip = base / "get-pip.py"
        await _download(GET_PIP_URL, get_pip, ctx, 0.03, 0.01, "Pobieram instalator pakietów…")
        py = str(python_exe())
        await _run([py, str(get_pip), "--no-warn-script-location"], ctx, 0.04, 0.03, "Instaluję pip…")
        get_pip.unlink(missing_ok=True)
        index = TORCH_INDEX_CUDA if cuda else TORCH_INDEX_CPU
        await _run(
            [py, "-m", "pip", "install", "--no-warn-script-location", "torch", "--index-url", index],
            ctx,
            0.07,
            0.45,
            "Pobieram PyTorch (największa część, ok. 3 GB)…",
        )
        await _run(
            [py, "-m", "pip", "install", "--no-warn-script-location", *PACKAGES],
            ctx,
            0.52,
            0.1,
            "Instaluję bibliotekę do generowania obrazów…",
        )
        write_state(installed=True, cuda=cuda)

    ctx.progress(0.62, f"Pobieram model obrazów ({model.download_gb:.0f} GB)…", force=True)
    # only the diffusers folders (".fp16.safetensors"), not the single-file checkpoints in the repo root
    weights = "*.fp16.safetensors" if model.variant == "fp16" else "*/*.safetensors"
    script = (
        "import sys\n"
        "from huggingface_hub import snapshot_download\n"
        "snapshot_download(sys.argv[1], cache_dir=sys.argv[2],"
        " allow_patterns=['*.json', '*.txt', '*.model', sys.argv[3]])\n"
    )
    await _run(
        [str(python_exe()), "-c", script, model.repo, str(model_cache()), weights],
        ctx,
        0.62,
        0.37,
        f"Pobieram model obrazów ({model.download_gb:.0f} GB)…",
    )
    downloaded = set(read_state().get("downloaded", [])) | {model.key}
    write_state(model=model.key, downloaded=sorted(downloaded))
    return {"model": model.key}


def _write_job(model: ImageModel, prompts: list[str], out_dir: Path, name: str) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    job_file = out_dir / f"{name}.json"
    job_file.write_text(
        json.dumps(
            {
                "model": model.repo,
                "variant": model.variant,
                "cache_dir": str(model_cache()),
                "out_dir": str(out_dir),
                "name": name,
                "prompts": prompts,
                "prompt_suffix": PROMPT_SUFFIX,
                "negative": NEGATIVE if model.guidance > 0 else "",
                "width": model.width,
                "height": model.height,
                "steps": model.steps,
                "guidance": model.guidance,
                "min_vram_gb": model.min_vram_gb,
            }
        ),
        encoding="utf-8",
    )
    return job_file


async def generate(ctx: JobContext, prompts: list[str], out_dir: Path) -> list[Path]:
    """Generate one image per prompt. The caller holds the LLM slot, so no model runs in parallel."""
    from app.llm.service import client

    state = read_state()
    model = MODELS.get(state.get("model", "sdxl"), MODELS["sdxl"])
    try:
        freed = await client().unload_all()  # one model in VRAM at a time
        if freed:
            log.info("Zwolniono modele Ollamy przed generowaniem obrazów: %s", freed)
    except Exception as exc:  # noqa: BLE001 — Ollama not running is fine here
        log.info("Ollama: %s", exc)
    name = f"gen_{os.getpid()}_{abs(hash(tuple(prompts))) % 10**8}"
    job_file = await asyncio.to_thread(_write_job, model, prompts, out_dir, name)
    proc = await asyncio.create_subprocess_exec(
        str(python_exe()),
        str(worker_script()),
        str(job_file),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=_NO_WINDOW,
        env={**os.environ, "PYTHONNOUSERSITE": "1", "HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1"},
    )
    assert proc.stdout is not None and proc.stderr is not None
    result: list[Path] = []
    error = ""
    try:
        while True:
            if ctx.cancelled:
                proc.kill()
                ctx.check()
            line = await proc.stdout.readline()
            if not line:
                break
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "progress" in msg:
                ctx.progress(0.35 + 0.5 * float(msg["progress"]), "Rysuję obrazy w tle…")
            elif "done" in msg:
                result = [Path(p) for p in msg["done"]]
            elif "error" in msg:
                error = str(msg["error"])
                log.warning("imagegen worker: %s\n%s", error, msg.get("trace", ""))
        await proc.wait()
    finally:
        await asyncio.to_thread(job_file.unlink, missing_ok=True)
        if proc.returncode is None:
            proc.kill()
    if not result:
        stderr = (await proc.stderr.read()).decode(errors="replace")[-500:]
        raise RuntimeError(f"Generator obrazów nie zadziałał: {error or stderr or proc.returncode}")
    return result


def remove() -> None:
    shutil.rmtree(root(), ignore_errors=True)
