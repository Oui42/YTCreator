import os
from collections.abc import Iterator
from pathlib import Path

import pytest

os.environ["YTC_BUILTIN_YTDLP"] = "1"
from fastapi.testclient import TestClient

from app.core import hardware
from app.core.config import get_settings
from app.core.hardware import GpuInfo, HardwareInfo
from app.db.session import get_engine

FAKE_HW = HardwareInfo(
    os="Test OS",
    cpu_name="Test CPU",
    cpu_cores=8,
    cpu_threads=16,
    ram_gb=32.0,
    gpus=[GpuInfo(name="NVIDIA Test 12GB", vendor="nvidia", vram_mb=12288, discrete=True)],
)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("YTC_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("YTC_OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    get_settings.cache_clear()
    get_engine.cache_clear()
    monkeypatch.setattr(hardware, "detect_hardware", lambda: FAKE_HW)
    import app.api.system as system_api
    import app.services.ai_config as ai_config

    monkeypatch.setattr(system_api, "detect_hardware", lambda: FAKE_HW)
    monkeypatch.setattr(ai_config, "detect_hardware", lambda: FAKE_HW)

    import app.main as main_module
    from app.main import create_app

    monkeypatch.setattr(main_module, "detect_hardware", lambda: FAKE_HW)

    with TestClient(create_app()) as c:
        yield c
    get_engine().dispose()
    get_settings.cache_clear()
    get_engine.cache_clear()
