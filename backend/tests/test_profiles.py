import pytest

from app.core.hardware import GpuInfo, HardwareInfo, _merge_gpus
from app.llm.profiles import PROFILES, Role, normalize_tag, recommend_profile


def hw(ram: float, gpus: list[GpuInfo] | None = None, apple: bool = False) -> HardwareInfo:
    return HardwareInfo("x", "cpu", 8, 16, ram, gpus or [], apple)


def gpu(vram_mb: int | None, discrete: bool = True) -> GpuInfo:
    return GpuInfo("GPU", "nvidia", vram_mb, discrete)


@pytest.mark.parametrize(
    ("machine", "expected"),
    [
        (hw(16), "cpu_min"),
        (hw(31.1), "basic"),
        (hw(32, [gpu(8192)]), "basic"),
        (hw(32, [gpu(12227)]), "mid_gpu"),  # RTX 5070
        (hw(32, [gpu(16384)]), "strong_gpu"),
        (hw(64, [gpu(24576)]), "strong_gpu"),
        (hw(64, [gpu(32768)]), "enthusiast"),
        (hw(32, [gpu(512, discrete=False)]), "basic"),  # iGPU ignored, RAM decides
        (hw(36, apple=True), "strong_gpu"),
        (hw(16, apple=True), "basic"),
    ],
)
def test_recommend_profile(machine: HardwareInfo, expected: str) -> None:
    assert recommend_profile(machine)[0] == expected


def test_unknown_vram_falls_back_to_basic() -> None:
    profile_id, reason = recommend_profile(hw(32, [GpuInfo("Radeon RX", "amd", None, True)]))
    assert profile_id == "basic"
    assert "ręcznie" in reason


def test_every_profile_defines_all_roles() -> None:
    for p in PROFILES:
        assert set(p.models) == set(Role)


def test_merge_prefers_nvidia_smi() -> None:
    smi = [GpuInfo("NVIDIA GeForce RTX 5070", "nvidia", 12227, True)]
    os_list = [
        GpuInfo("NVIDIA GeForce RTX 5070", "nvidia", None, True),
        GpuInfo("AMD Radeon(TM) Graphics", "amd", 512, False),
    ]
    merged = _merge_gpus(smi, os_list)
    assert [g.name for g in merged] == ["NVIDIA GeForce RTX 5070", "AMD Radeon(TM) Graphics"]
    assert merged[0].vram_mb == 12227


def test_normalize_tag() -> None:
    assert normalize_tag("bge-m3") == "bge-m3:latest"
    assert normalize_tag("qwen3:4b") == "qwen3:4b"
