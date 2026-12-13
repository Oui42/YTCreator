"""Hardware detection: CPU, RAM and GPUs (NVIDIA via nvidia-smi, others via OS queries)."""

from __future__ import annotations

import json
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from typing import Any

import psutil

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_INTEGRATED_PATTERNS = re.compile(
    r"(Radeon\(TM\) Graphics|Radeon Graphics|Vega \d+ Graphics|Intel\(R\) (UHD|HD|Iris)|Microsoft Basic|"
    r"Parsec|Virtual|Meta Virtual)",
    re.IGNORECASE,
)


@dataclass
class GpuInfo:
    name: str
    vendor: str  # nvidia | amd | intel | apple | other
    vram_mb: int | None  # None = unknown / unreliable
    discrete: bool


@dataclass
class HardwareInfo:
    os: str
    cpu_name: str
    cpu_cores: int
    cpu_threads: int
    ram_gb: float
    gpus: list[GpuInfo] = field(default_factory=list)
    apple_silicon: bool = False

    @property
    def best_gpu(self) -> GpuInfo | None:
        discrete = [g for g in self.gpus if g.discrete]
        if not discrete:
            return None
        return max(discrete, key=lambda g: g.vram_mb or 0)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        best = self.best_gpu
        data["best_gpu"] = asdict(best) if best else None
        return data


def _run(cmd: list[str], timeout: float = 8.0) -> str | None:
    try:
        out = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def _vendor(name: str) -> str:
    lowered = name.lower()
    if "nvidia" in lowered or "geforce" in lowered or "rtx" in lowered or "quadro" in lowered:
        return "nvidia"
    if "amd" in lowered or "radeon" in lowered:
        return "amd"
    if "intel" in lowered:
        return "intel"
    if "apple" in lowered:
        return "apple"
    return "other"


def detect_nvidia() -> list[GpuInfo]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    out = _run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    if not out:
        return []
    gpus = []
    for line in out.strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[1].isdigit():
            gpus.append(GpuInfo(name=parts[0], vendor="nvidia", vram_mb=int(parts[1]), discrete=True))
    return gpus


def _windows_info() -> tuple[str | None, list[GpuInfo]]:
    script = (
        "$c=(Get-CimInstance Win32_Processor | Select-Object -First 1).Name;"
        "$g=@(Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM);"
        "@{cpu=$c;gpus=$g} | ConvertTo-Json -Compress -Depth 3"
    )
    out = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=15)
    if not out:
        return None, []
    try:
        data = json.loads(out)
    except json.JSONDecodeError:
        return None, []
    gpus = []
    for g in data.get("gpus") or []:
        name = (g.get("Name") or "").strip()
        if not name:
            continue
        ram = g.get("AdapterRAM")
        # AdapterRAM is a uint32 — capped at 4 GB and unreliable; trust only small values.
        vram = int(ram) // (1024 * 1024) if isinstance(ram, int) and 0 < ram < 4 * 1024**3 - 1 else None
        integrated = bool(_INTEGRATED_PATTERNS.search(name))
        gpus.append(GpuInfo(name=name, vendor=_vendor(name), vram_mb=vram, discrete=not integrated))
    cpu = data.get("cpu")
    return (cpu.strip() if isinstance(cpu, str) else None), gpus


def _merge_gpus(nvidia: list[GpuInfo], others: list[GpuInfo]) -> list[GpuInfo]:
    """Prefer nvidia-smi entries (exact VRAM); keep non-NVIDIA adapters from the OS list."""
    merged = list(nvidia)
    if nvidia:
        others = [g for g in others if g.vendor != "nvidia"]
    merged.extend(others)
    return merged


@lru_cache
def detect_hardware() -> HardwareInfo:
    cpu_name = platform.processor() or "Nieznany procesor"
    os_gpus: list[GpuInfo] = []
    apple = sys.platform == "darwin" and platform.machine() == "arm64"

    if sys.platform == "win32":
        win_cpu, os_gpus = _windows_info()
        cpu_name = win_cpu or cpu_name
    elif apple:
        brand = _run(["sysctl", "-n", "machdep.cpu.brand_string"])
        cpu_name = (brand or "Apple Silicon").strip()
        os_gpus = [GpuInfo(name=cpu_name, vendor="apple", vram_mb=None, discrete=False)]
    else:
        model = _run(["sh", "-c", "grep -m1 'model name' /proc/cpuinfo | cut -d: -f2"])
        cpu_name = (model or cpu_name).strip() or cpu_name

    ram_gb = round(psutil.virtual_memory().total / 1024**3, 1)
    return HardwareInfo(
        os=f"{platform.system()} {platform.release()}",
        cpu_name=cpu_name,
        cpu_cores=psutil.cpu_count(logical=False) or 1,
        cpu_threads=psutil.cpu_count(logical=True) or 1,
        ram_gb=ram_gb,
        gpus=_merge_gpus(detect_nvidia(), os_gpus),
        apple_silicon=apple,
    )
