"""yt-dlp self-update: PyPI lookup, checksum, unpacking, activation (fake HTTP, temporary folders)."""

from __future__ import annotations

import hashlib
import io
import sys
import zipfile
from pathlib import Path

import httpx
import pytest

from app.core.config import get_settings
from app.services import updater


def wheel(version: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("yt_dlp/__init__.py", f"FAKE = '{version}'\n")
        zf.writestr("yt_dlp/version.py", f"__version__ = '{version}'\n")
        zf.writestr(f"yt_dlp-{version}.dist-info/METADATA", "Name: yt-dlp\n")
    return buf.getvalue()


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("YTC_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def fake_pypi(version: str, blob: bytes, sha: str | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "pypi.org":
            return httpx.Response(
                200,
                json={
                    "info": {"version": version},
                    "urls": [
                        {
                            "packagetype": "sdist",
                            "filename": "x.tar.gz",
                            "url": "u",
                            "digests": {"sha256": ""},
                        },
                        {
                            "packagetype": "bdist_wheel",
                            "filename": f"yt_dlp-{version}-py3-none-any.whl",
                            "url": "https://files.example/whl",
                            "digests": {"sha256": sha or hashlib.sha256(blob).hexdigest()},
                        },
                    ],
                },
            )
        return httpx.Response(200, content=blob)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_version_key() -> None:
    assert updater.version_key("2027.1.2") > updater.version_key("2026.12.12.1")
    assert updater.version_key("2026.12.12.1") > updater.version_key("2026.12.12")


def test_install_and_activate(data_dir: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    blob = wheel("2099.1.1")
    client = fake_pypi("2099.1.1", blob)
    version, url, sha = updater.latest_release(client)
    assert version == "2099.1.1" and url.endswith("/whl")
    updater.install(version, url, sha, client)
    assert (updater.runtime_dir() / "2099.1.1" / "yt_dlp" / "__init__.py").is_file()
    assert updater.read_state()["active"] == "2099.1.1"
    assert updater.status()["restart_needed"] is True

    # next start: the downloaded copy wins over the installed one
    saved = {k: v for k, v in sys.modules.items() if k == "yt_dlp" or k.startswith("yt_dlp.")}
    for k in saved:
        del sys.modules[k]
    try:
        assert updater.activate() == "2099.1.1"
        import yt_dlp

        assert getattr(yt_dlp, "FAKE", None) == "2099.1.1"
    finally:
        sys.path.remove(str(updater.runtime_dir() / "2099.1.1"))
        for k in [k for k in sys.modules if k == "yt_dlp" or k.startswith("yt_dlp.")]:
            del sys.modules[k]
        sys.modules.update(saved)


def test_bad_checksum_is_rejected(data_dir: Path) -> None:
    blob = wheel("2099.1.1")
    client = fake_pypi("2099.1.1", blob, sha="0" * 64)
    version, url, sha = updater.latest_release(client)
    with pytest.raises(RuntimeError, match="Suma kontrolna"):
        updater.install(version, url, sha, client)
    assert updater.read_state().get("active") is None


def test_broken_download_falls_back(data_dir: Path) -> None:
    folder = updater.runtime_dir() / "2099.9.9" / "yt_dlp"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text("raise ImportError('broken')\n")
    updater.write_state(active="2099.9.9")
    saved = {k: v for k, v in sys.modules.items() if k == "yt_dlp" or k.startswith("yt_dlp.")}
    for k in saved:
        del sys.modules[k]
    try:
        assert updater.activate() is None
        assert updater.read_state()["active"] is None
    finally:
        sys.modules.update(saved)
