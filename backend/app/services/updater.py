"""Keeps yt-dlp current without reinstalling the program.

YouTube changes often and old yt-dlp versions stop working. A newer yt-dlp wheel (pure Python) is
downloaded from PyPI, checked against PyPI's SHA-256, unpacked into the data folder and put first on
sys.path at the next start. Works the same in the development venv and in the packaged program.
Only depends on the configuration (no database) because it runs before anything imports yt_dlp.
"""

from __future__ import annotations

import hashlib
import io
import json
import logging
import shutil
import sys
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.core.config import get_settings

log = logging.getLogger("ytcreator.updater")

PYPI_URL = "https://pypi.org/pypi/yt-dlp/json"
CHECK_HOURS = 24
_loaded_from_override: str | None = None


def runtime_dir() -> Path:
    return get_settings().resolved_data_dir / "runtime" / "yt-dlp"


def _state_file() -> Path:
    return runtime_dir() / "state.json"


def read_state() -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads(_state_file().read_text(encoding="utf-8"))
        return data
    except (OSError, ValueError):
        return {}


def write_state(**changes: Any) -> dict[str, Any]:
    state = read_state() | changes
    runtime_dir().mkdir(parents=True, exist_ok=True)
    _state_file().write_text(json.dumps(state), encoding="utf-8")
    return state


def version_key(version: str) -> tuple[int, ...]:
    parts = []
    for p in version.split("."):
        digits = "".join(ch for ch in p if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def activate() -> str | None:
    """Put the downloaded yt-dlp first on sys.path; call before anything imports yt_dlp."""
    global _loaded_from_override
    version: str | None = read_state().get("active")
    if not version:
        return None
    folder = runtime_dir() / version
    if not (folder / "yt_dlp" / "__init__.py").is_file():
        write_state(active=None)
        return None
    sys.path.insert(0, str(folder))
    try:
        import yt_dlp  # noqa: F401
    except Exception:  # noqa: BLE001 — a broken download must never stop the program
        log.exception("Pobrana wersja yt-dlp %s nie działa — wracam do wbudowanej", version)
        sys.path.remove(str(folder))
        for name in [m for m in sys.modules if m == "yt_dlp" or m.startswith("yt_dlp.")]:
            del sys.modules[name]
        write_state(active=None)
        return None
    _loaded_from_override = version
    return version


def loaded_version() -> str:
    from yt_dlp.version import __version__

    return str(__version__)


def latest_release(client: httpx.Client | None = None) -> tuple[str, str, str]:
    """(version, wheel url, sha256) of the newest yt-dlp on PyPI."""
    http = client or httpx.Client(timeout=20.0)
    try:
        data = http.get(PYPI_URL).raise_for_status().json()
    finally:
        if client is None:
            http.close()
    version = data["info"]["version"]
    for f in data.get("urls", []):
        if f.get("packagetype") == "bdist_wheel" and f["filename"].endswith("py3-none-any.whl"):
            return version, f["url"], f["digests"]["sha256"]
    raise RuntimeError("PyPI nie ma paczki wheel dla najnowszego yt-dlp")


def install(version: str, url: str, sha256: str, client: httpx.Client | None = None) -> None:
    http = client or httpx.Client(timeout=120.0, follow_redirects=True)
    try:
        blob = http.get(url).raise_for_status().content
    finally:
        if client is None:
            http.close()
    if hashlib.sha256(blob).hexdigest() != sha256:
        raise RuntimeError("Suma kontrolna pobranego yt-dlp się nie zgadza — przerwano.")
    target = runtime_dir() / version
    tmp = runtime_dir() / f".{version}.tmp"
    shutil.rmtree(tmp, ignore_errors=True)
    with zipfile.ZipFile(io.BytesIO(blob)) as zf:
        members = [m for m in zf.namelist() if m.startswith("yt_dlp/")]
        if not members:
            raise RuntimeError("Paczka yt-dlp nie zawiera modułu yt_dlp.")
        for m in members:
            zf.extract(m, tmp)
    shutil.rmtree(target, ignore_errors=True)
    tmp.rename(target)
    previous = read_state().get("active")
    write_state(active=version)
    # keep the version in use (it is loaded now) and the new one; remove older downloads
    keep = {version, previous, _loaded_from_override}
    for d in runtime_dir().iterdir():
        if d.is_dir() and d.name not in keep and not d.name.startswith("."):
            shutil.rmtree(d, ignore_errors=True)


def status() -> dict[str, Any]:
    state = read_state()
    loaded = loaded_version()
    active = state.get("active")
    return {
        "version": loaded,
        "latest": state.get("latest"),
        "last_check": state.get("last_check"),
        "auto": state.get("auto", True),
        "restart_needed": bool(active) and active != loaded,
        "pending": active if active and active != loaded else None,
    }


def check_and_update(force: bool = False) -> dict[str, Any]:
    """Blocking. Downloads a newer yt-dlp when there is one; the program uses it after a restart."""
    state = read_state()
    if not force and state.get("last_check"):
        last = datetime.fromisoformat(state["last_check"])
        if (datetime.now(UTC) - last).total_seconds() < CHECK_HOURS * 3600:
            return status()
    latest, url, sha = latest_release()
    write_state(latest=latest, last_check=datetime.now(UTC).isoformat())
    current = state.get("active") or loaded_version()
    if version_key(latest) > version_key(current):
        log.info("Pobieram nowszy yt-dlp %s (jest %s)", latest, current)
        install(latest, url, sha)
    return status()
