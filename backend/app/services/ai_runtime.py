"""Shared runtime of the stage-7 add-ons (voice, avatar): its own Python with PyTorch, downloaded on request.

Like the image generator (`imagegen.py`), the heavy libraries never go into the installer: the official
embeddable Python from python.org is unpacked into `<data>/runtime/ai`, PyTorch (CUDA 12.8 build — has RTX
50xx — or the CPU build) is installed once, and each add-on adds its own packages (`components`). Work runs in
separate worker processes after Ollama has unloaded its models; when a worker exits the GPU memory is free.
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
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings
from app.core.jobs import JobContext

log = logging.getLogger("ytcreator.ai_runtime")

PYTHON_VERSION = "3.12.10"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON_VERSION}/python-{PYTHON_VERSION}-embed-amd64.zip"
GET_PIP_URL = "https://bootstrap.pypa.io/get-pip.py"
TORCH_INDEX_CUDA = "https://download.pytorch.org/whl/cu128"  # includes RTX 50xx (Blackwell)
TORCH_INDEX_CPU = "https://download.pytorch.org/whl/cpu"
TORCH_PACKAGES = ["torch>=2.7,<2.10", "torchaudio>=2.7,<2.10", "torchvision>=0.22,<0.25"]
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def root() -> Path:
    return get_settings().resolved_data_dir / "runtime" / "ai"


def python_exe() -> Path:
    return root() / "python" / "python.exe"


def models_dir() -> Path:
    return root() / "models"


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


def base_ready() -> bool:
    return bool(read_state().get("base")) and python_exe().is_file()


def component_ready(name: str) -> bool:
    return base_ready() and name in (read_state().get("components") or [])


def mark_component(name: str, ready: bool = True) -> None:
    comps = set(read_state().get("components") or [])
    comps = comps | {name} if ready else comps - {name}
    write_state(components=sorted(comps))
    measure_size()


def worker_env() -> dict[str, str]:
    return {
        **os.environ,
        "PYTHONNOUSERSITE": "1",
        "PYTHONIOENCODING": "utf-8",
        "HF_HOME": str(models_dir() / "hf"),
        "HF_HUB_DISABLE_TELEMETRY": "1",
        "TORCH_HOME": str(models_dir() / "torch"),
    }


async def download(url: str, target: Path, ctx: JobContext, start: float, span: float, label: str) -> None:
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
                ctx.check()
                f.write(chunk)
                done += len(chunk)
                if total:
                    ctx.progress(start + span * done / total, label)


async def run(
    cmd: list[str], ctx: JobContext, start: float, span: float, label: str, steps: int = 60
) -> None:
    """Run a command of the add-on's Python, moving the progress bar while pip works."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.STDOUT,
        creationflags=_NO_WINDOW,
        # pip brings its own truststore: injecting ours as well makes ssl recurse
        env={**worker_env(), "PIP_DISABLE_PIP_VERSION_CHECK": "1", "YTC_NO_TRUSTSTORE": "1"},
    )
    assert proc.stdout is not None
    tail: list[str] = []
    seen = 0
    try:
        while True:
            if ctx.cancelled:
                proc.kill()
                ctx.check()
            line = await proc.stdout.readline()
            if not line:
                break
            text = line.decode(errors="replace").rstrip()
            tail = [*tail[-40:], text]
            if re.match(r"\s*(Collecting|Downloading|Installing|Fetching)", text):
                seen += 1
                ctx.progress(start + span * min(0.95, seen / steps), label)
        code = await proc.wait()
    finally:
        if proc.returncode is None:
            proc.kill()
    if code != 0:
        log.warning("AI add-on step failed (%s):\n%s", label, "\n".join(tail))
        raise RuntimeError(f"Instalacja dodatku nie powiodła się ({label}): {tail[-1] if tail else code}")


async def pip(
    ctx: JobContext, args: list[str], start: float, span: float, label: str, steps: int = 60
) -> None:
    await run(
        [str(python_exe()), "-m", "pip", "install", "--no-warn-script-location", *args],
        ctx,
        start,
        span,
        label,
        steps,
    )


async def ensure_base(ctx: JobContext, cuda: bool, start: float = 0.0, span: float = 0.5) -> None:
    """Python + pip + PyTorch, once for all stage-7 add-ons."""
    if sys.platform != "win32":
        raise RuntimeError("Dodatki z głosem i avatarem są na razie dostępne tylko w systemie Windows.")
    if base_ready() and read_state().get("cuda") == cuda:
        return
    base = root()
    await asyncio.to_thread(shutil.rmtree, base / "python", True)
    write_state(base=False, components=[])
    zip_path = base / "python.zip"
    await download(PYTHON_URL, zip_path, ctx, start, span * 0.04, "Pobieram Pythona dla dodatku…")

    def unpack() -> None:
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(base / "python")
        zip_path.unlink(missing_ok=True)
        # the embeddable build ignores site-packages until "import site" is enabled in its ._pth file
        for pth in (base / "python").glob("python*._pth"):
            lines = pth.read_text(encoding="utf-8").splitlines()
            lines = [ln.replace("#import site", "import site") for ln in lines]
            pth.write_text("\n".join([*lines, "Lib\\site-packages"]) + "\n", encoding="utf-8")

    await asyncio.to_thread(unpack)
    get_pip = base / "get-pip.py"
    await download(
        GET_PIP_URL, get_pip, ctx, start + span * 0.04, span * 0.02, "Pobieram instalator pakietów…"
    )
    await run(
        [str(python_exe()), str(get_pip), "--no-warn-script-location"],
        ctx,
        start + span * 0.06,
        span * 0.06,
        "Instaluję pip…",
    )
    get_pip.unlink(missing_ok=True)
    index = TORCH_INDEX_CUDA if cuda else TORCH_INDEX_CPU
    await pip(
        ctx,
        [*TORCH_PACKAGES, "--index-url", index],
        start + span * 0.12,
        span * 0.88,
        "Pobieram PyTorch (największa część, ok. 3 GB)…",
        steps=25,
    )
    await pip(ctx, ["truststore"], start + span * 0.99, span * 0.01, "Kończę instalację…", steps=2)
    await asyncio.to_thread(write_sitecustomize)
    write_state(base=True, cuda=cuda)


def write_sitecustomize() -> None:
    """The add-on's Python uses the Windows certificate store too (proxies that inspect HTTPS)."""
    site = root() / "python" / "Lib" / "site-packages" / "sitecustomize.py"
    site.parent.mkdir(parents=True, exist_ok=True)
    site.write_text(
        "# YTCreator: use the Windows certificate store for HTTPS (not in pip, which has its own)\n"
        "import os\n\n"
        "if not os.environ.get('YTC_NO_TRUSTSTORE'):\n"
        "    try:\n        import truststore\n\n        truststore.inject_into_ssl()\n"
        "    except Exception:  # noqa: BLE001\n        pass\n",
        encoding="utf-8",
    )


async def run_worker(
    ctx: JobContext,
    script: Path,
    job: dict[str, Any],
    job_file: Path,
    start: float,
    span: float,
    label: str,
    cwd: Path | None = None,
) -> dict[str, Any]:
    """Run a worker script in the add-on's Python; it prints JSON lines: progress/message, then done or error.

    The caller holds the LLM slot, so no Ollama model is loaded meanwhile (one model in VRAM at a time).
    """
    from app.llm.service import client

    try:
        freed = await client().unload_all()
        if freed:
            log.info("Zwolniono modele Ollamy przed dodatkiem: %s", freed)
    except Exception as exc:  # noqa: BLE001 — Ollama not running is fine here
        log.info("Ollama: %s", exc)
    await asyncio.to_thread(job_file.parent.mkdir, parents=True, exist_ok=True)
    await asyncio.to_thread(job_file.write_text, json.dumps(job), "utf-8")
    proc = await asyncio.create_subprocess_exec(
        str(python_exe()),
        str(script),
        str(job_file),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        creationflags=_NO_WINDOW,
        env={**worker_env(), "HF_HUB_OFFLINE": "1"},
        cwd=str(cwd) if cwd else None,
        limit=1 << 20,
    )
    assert proc.stdout is not None and proc.stderr is not None
    result: dict[str, Any] | None = None
    error = ""
    stderr_task = asyncio.ensure_future(proc.stderr.read())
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
                ctx.progress(start + span * float(msg["progress"]), str(msg.get("message") or label))
            elif "done" in msg:
                result = msg["done"]
            elif "error" in msg:
                error = str(msg["error"])
                log.warning("AI worker %s: %s\n%s", script.name, error, msg.get("trace", ""))
        await proc.wait()
    finally:
        await asyncio.to_thread(job_file.unlink, missing_ok=True)
        if proc.returncode is None:
            proc.kill()
    stderr = (await stderr_task).decode(errors="replace")
    if result is None:
        log.warning("AI worker %s stderr:\n%s", script.name, stderr[-3000:])
        last = stderr.strip().splitlines()[-1] if stderr.strip() else f"kod {proc.returncode}"
        raise RuntimeError(error or last)
    return result


def size_gb() -> float:
    """Size on disk, measured after each install (walking ~10 GB of files takes seconds)."""
    return float(read_state().get("size_gb") or 0.0)


def measure_size() -> None:
    write_state(size_gb=round(_walk_size_gb(), 2) if root().exists() else 0.0)


def _walk_size_gb() -> float:
    total = 0
    for p in root().rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            continue
    return round(total / 1024**3, 1)


def remove() -> None:
    shutil.rmtree(root(), ignore_errors=True)
