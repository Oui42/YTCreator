"""Program updates: the newest YTCreator release on GitHub, downloaded and run only on the creator's click.

Only public data is read (the release list). The installer comes from the release's own files on GitHub and
replaces the program in place (Inno Setup closes the running program first).
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app import __version__
from app.core.config import FROZEN, get_settings
from app.db.models import utcnow

log = logging.getLogger("ytcreator.app_update")

REPO = "Oui42/YTCreator"
RELEASES_URL = f"https://api.github.com/repos/{REPO}/releases/latest"
ALLOWED_HOSTS = {"github.com", "objects.githubusercontent.com", "release-assets.githubusercontent.com"}
INSTALLER = re.compile(r"^YTCreator-[\w.]+-setup\.exe$", re.I)
MAX_INSTALLER_MB = 600


def updates_dir() -> Path:
    path = get_settings().resolved_data_dir / "updates"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _state_file() -> Path:
    return updates_dir() / "state.json"


def read_state() -> dict[str, Any]:
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_state(data: dict[str, Any]) -> None:
    _state_file().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", version)[:4]) or (0,)


def is_newer(latest: str, current: str = __version__) -> bool:
    return version_key(latest) > version_key(current)


def _installer_path(state: dict[str, Any]) -> Path | None:
    name = state.get("asset_name")
    if not name:
        return None
    path = updates_dir() / str(name)
    return path if path.is_file() and path.stat().st_size == state.get("asset_size") else None


def status() -> dict[str, Any]:
    state = read_state()
    latest = state.get("latest")
    return {
        "current": __version__,
        "latest": latest,
        "newer": bool(latest and is_newer(str(latest))),
        "notes": state.get("notes", ""),
        "published_at": state.get("published_at"),
        "page_url": state.get("page_url"),
        "asset_name": state.get("asset_name"),
        "asset_size": state.get("asset_size"),
        "checked_at": state.get("checked_at"),
        "error": state.get("error"),
        "downloaded": _installer_path(state) is not None,
        "can_install": FROZEN and os.name == "nt",  # from source code the creator updates with git
    }


def parse_release(data: dict[str, Any]) -> dict[str, Any]:
    tag = str(data.get("tag_name") or "").lstrip("vV")
    asset = next(
        (a for a in data.get("assets") or [] if INSTALLER.match(str(a.get("name", "")))),
        None,
    )
    out: dict[str, Any] = {
        "latest": tag,
        "notes": str(data.get("body") or "")[:4000],
        "published_at": data.get("published_at"),
        "page_url": data.get("html_url"),
        "asset_name": None,
        "asset_size": None,
        "asset_url": None,
    }
    if asset is not None:
        url = str(asset.get("browser_download_url", ""))
        if urlparse(url).scheme == "https" and urlparse(url).hostname in ALLOWED_HOSTS:
            out |= {"asset_name": asset["name"], "asset_size": int(asset.get("size") or 0), "asset_url": url}
    return out


def check(client: httpx.Client | None = None) -> dict[str, Any]:
    own = client is None
    http = client or httpx.Client(timeout=20, follow_redirects=True)
    state = read_state()
    try:
        res = http.get(
            RELEASES_URL, headers={"Accept": "application/vnd.github+json", "User-Agent": "YTCreator"}
        )
        if res.status_code == 404:
            state |= {"error": "Nie ma jeszcze żadnego wydania programu."}
        else:
            res.raise_for_status()
            state = {**state, **parse_release(res.json()), "error": None}
    except httpx.HTTPError as exc:
        log.warning("Sprawdzanie aktualizacji: %s", exc)
        state |= {"error": "Nie udało się sprawdzić aktualizacji — sprawdź połączenie z internetem."}
    finally:
        if own:
            http.close()
    state["checked_at"] = utcnow().isoformat()
    _write_state(state)
    return status()


def download(progress: Any = None, client: httpx.Client | None = None) -> Path:
    """Downloads the installer of the newest release (blocking; call in a thread)."""
    state = read_state()
    url, name, size = state.get("asset_url"), state.get("asset_name"), state.get("asset_size")
    if not url or not name or not is_newer(str(state.get("latest") or "0")):
        raise ValueError("Nie ma nowszej wersji do pobrania.")
    if not size or size > MAX_INSTALLER_MB * 1024 * 1024:
        raise ValueError("Plik instalatora ma nieoczekiwany rozmiar.")
    for old in updates_dir().glob("*.exe"):
        old.unlink(missing_ok=True)
    target = updates_dir() / str(name)
    part = target.with_suffix(".part")
    own = client is None
    http = client or httpx.Client(timeout=60, follow_redirects=True)
    try:
        with http.stream("GET", str(url), headers={"User-Agent": "YTCreator"}) as res:
            res.raise_for_status()
            got = 0
            with part.open("wb") as f:
                for chunk in res.iter_bytes(1 << 16):
                    f.write(chunk)
                    got += len(chunk)
                    if progress:
                        progress(got / size)
    finally:
        if own:
            http.close()
    if part.stat().st_size != size:
        part.unlink(missing_ok=True)
        raise ValueError("Pobrany plik jest niekompletny — spróbuj jeszcze raz.")
    part.replace(target)
    return target


def start_installer() -> Path:
    """Starts the downloaded installer; the program closes itself right after."""
    path = _installer_path(read_state())
    if path is None:
        raise ValueError("Najpierw pobierz aktualizację.")
    os.startfile(str(path))  # Windows only (see can_install)
    return path
