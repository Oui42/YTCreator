"""YTCreator desktop shell: native window (WebView2), tray icon, embedded backend, no console.

Start with `pythonw -m app.desktop` from backend/. Lifecycle:
  1. single-instance check (a running copy is asked to show its window instead),
  2. Ollama started in the background if it is not running (and stopped on exit if we started it),
  3. FastAPI/uvicorn in a background thread on 127.0.0.1:<port>,
  4. window opens; closing it asks: minimise to tray / quit / cancel (choice can be remembered),
  5. quitting stops tray, server and our Ollama, then the process exits.
"""

from __future__ import annotations

import logging
import os
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

os.environ.setdefault("YTC_DESKTOP_MODE", "1")

import contextlib

import httpx  # noqa: E402

from app.core.config import get_settings  # noqa: E402

log = logging.getLogger("ytcreator.desktop")

LOADING_HTML = """<!doctype html><html lang="pl"><head><meta charset="utf-8"><style>
body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;flex-direction:column;
font-family:'Segoe UI',system-ui,sans-serif;background:#09090b;color:#e4e4e7}
.logo{width:64px;height:64px;border-radius:14px;background:#6d4aff;display:flex;align-items:center;
justify-content:center;margin-bottom:20px}
.logo:after{content:'';border-left:22px solid #fff;border-top:14px solid transparent;
border-bottom:14px solid transparent;margin-left:6px}
p{color:#a1a1aa;margin:6px 0 0}</style></head><body><div class="logo"></div>
<div style="font-size:20px;font-weight:600">YTCreator</div><p id="m">Uruchamianie…</p></body></html>"""


def _setup_logging() -> None:
    logs = get_settings().resolved_data_dir / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(logs / "app.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(handler)
    # pythonw has no console: route stray prints to the void instead of crashing.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")  # noqa: SIM115


def _existing_instance(port: int) -> str | None:
    """Return 'desktop' / 'other' when something already answers on our port, else None."""
    try:
        r = httpx.get(f"http://127.0.0.1:{port}/api/system/health", timeout=1.5)
        return "desktop" if r.json().get("desktop") else "other"
    except (httpx.HTTPError, ValueError):
        return None


class DesktopApp:
    def __init__(self) -> None:
        self.settings = get_settings()
        self.port = self.settings.port
        self.url = f"http://127.0.0.1:{self.port}"
        self.window: Any = None
        self.tray: Any = None
        self.server: Any = None
        self.quitting = False
        self._tray_hint_shown = False

    # ---------- startup ----------

    def run(self) -> None:
        from app.desktop import winutil

        _setup_logging()
        winutil.set_app_user_model_id("YTCreator.Desktop")

        existing = _existing_instance(self.port)
        if existing == "desktop":
            with contextlib.suppress(httpx.HTTPError):
                httpx.post(f"{self.url}/api/desktop/show", timeout=2)
            return
        if existing == "other":
            winutil.message_box(
                f"Port {self.port} jest zajęty przez inny program (np. tryb deweloperski YTCreator).\n"
                "Zamknij go i spróbuj ponownie.",
                error=True,
            )
            return

        import webview

        from app.desktop import state
        from app.desktop.icon import ensure_icon_file

        self.icon_path = ensure_icon_file()
        state.shell = self

        threading.Thread(target=self._ensure_ollama, name="ollama-start", daemon=True).start()
        self._start_server()

        self.window = webview.create_window(
            "YTCreator",
            html=LOADING_HTML,
            js_api=JsApi(self),
            width=1280,
            height=840,
            min_size=(1000, 680),
            background_color="#09090b",
            text_select=True,
        )
        self.window.events.closing += self._on_closing
        self._start_tray()
        webview.start(self._after_gui_start, private_mode=False, storage_path=str(self._webview_storage()))
        # GUI loop ended — all windows are gone.
        self._shutdown()

    def _webview_storage(self) -> Any:
        path = self.settings.resolved_data_dir / "webview"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _ensure_ollama(self) -> None:
        from app.llm.client import start_ollama_server

        try:
            httpx.get(f"{self.settings.ollama_url}/api/version", timeout=2)
            return  # already running (user's own instance — we will not stop it)
        except httpx.HTTPError:
            pass
        if start_ollama_server():
            log.info("Uruchomiono Ollamę")
        else:
            log.warning("Nie znaleziono Ollamy")

    def _start_server(self) -> None:
        import uvicorn

        from app.main import app as fastapi_app

        config = uvicorn.Config(
            fastapi_app, host="127.0.0.1", port=self.port, log_config=None, access_log=False, lifespan="on"
        )
        self.server = uvicorn.Server(config)
        threading.Thread(target=self.server.run, name="uvicorn", daemon=True).start()

    def _after_gui_start(self) -> None:
        """Runs in a worker thread once the GUI loop is up."""
        from app.desktop import winutil

        deadline = time.monotonic() + 30
        while not getattr(self.server, "started", False) and time.monotonic() < deadline:
            time.sleep(0.05)
        if not self.server.started:
            self.window.evaluate_js(
                "document.getElementById('m').textContent="
                "'Nie udało się uruchomić. Szczegóły w pliku logs/app.log.'"
            )
            return
        from app.desktop.permissions import allow_microphone

        allow_microphone(self.window, self.url)  # consent recording (stage 7) — the program's page only
        self.window.load_url(self.url)
        for _ in range(20):  # the native window may appear a moment later
            if winutil.set_window_icon_for_process(self.icon_path):
                break
            time.sleep(0.25)

    # ---------- tray ----------

    def _start_tray(self) -> None:
        import pystray

        from app.desktop.icon import draw_icon

        menu = pystray.Menu(
            pystray.MenuItem("Otwórz YTCreator", lambda: self.show_window(), default=True),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Zamknij", lambda: self.quit()),
        )
        self.tray = pystray.Icon("YTCreator", draw_icon(64), "YTCreator", menu)
        self.tray.run_detached()

    # ---------- window actions (callable from any thread) ----------

    def show_window(self) -> None:
        if self.window is None:
            return
        self.window.show()
        self.window.restore()

    def hide_to_tray(self) -> None:
        self.window.hide()
        if not self._tray_hint_shown and self.tray is not None:
            self._tray_hint_shown = True
            with contextlib.suppress(Exception):  # notifications are best-effort
                self.tray.notify(
                    "YTCreator działa w tle. Kliknij ikonę obok zegara, aby go otworzyć.", "YTCreator"
                )

    def quit(self) -> None:
        self.quitting = True
        if self.window is not None:
            self.window.destroy()

    # ---------- closing ----------

    def _on_closing(self) -> bool:
        """Runs on the GUI thread. Return False to keep the window open."""
        if self.quitting:
            return True
        action = self._close_action()
        if action == "quit":
            self.quitting = True
            return True
        if action == "tray":
            threading.Thread(target=self.hide_to_tray, daemon=True).start()
            return False
        # ask: show the in-app dialog (evaluate_js must not run on the GUI thread)
        threading.Thread(
            target=lambda: self.window.evaluate_js(
                "window.__ytcShowCloseDialog && window.__ytcShowCloseDialog()"
            ),
            daemon=True,
        ).start()
        return False

    def _close_action(self) -> str:
        if not getattr(self.server, "started", False):
            return "quit"  # backend not up — nothing to ask with
        from sqlmodel import Session

        from app.db.session import get_engine
        from app.desktop.state import CLOSE_ACTION_KEY, CLOSE_ACTIONS
        from app.services.settings_store import get_value

        try:
            with Session(get_engine()) as s:
                value = get_value(s, CLOSE_ACTION_KEY, "ask")
        except Exception:  # noqa: BLE001
            log.exception("Nie udało się odczytać ustawienia zamykania")
            value = "ask"
        return value if value in CLOSE_ACTIONS else "ask"

    def remember_close_action(self, action: str) -> None:
        from sqlmodel import Session

        from app.db.session import get_engine
        from app.desktop.state import CLOSE_ACTION_KEY
        from app.services.settings_store import set_value

        with Session(get_engine()) as s:
            set_value(s, CLOSE_ACTION_KEY, action)

    # ---------- shutdown ----------

    def _shutdown(self) -> None:
        from app.desktop import state
        from app.llm.client import stop_started_ollama

        log.info("Zamykanie YTCreator")
        state.shell = None
        if self.tray is not None:
            with contextlib.suppress(Exception):
                self.tray.stop()
        if self.server is not None:
            self.server.should_exit = True
        stop_started_ollama()
        time.sleep(0.3)
        logging.shutdown()
        os._exit(0)  # make sure no stray thread keeps the process alive


class JsApi:
    """Exposed to the page as window.pywebview.api.* (each call runs in its own thread)."""

    def __init__(self, app: DesktopApp) -> None:
        self._app = app

    def minimize_to_tray(self, remember: bool = False) -> None:
        if remember:
            self._app.remember_close_action("tray")
        self._app.hide_to_tray()

    def quit_app(self, remember: bool = False) -> None:
        if remember:
            self._app.remember_close_action("quit")
        self._app.quit()

    def save_text_file(self, filename: str, content: str) -> bool:
        """Native "Save as" dialog (downloads are disabled in the embedded browser)."""
        import webview

        result = self._app.window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=filename,
            file_types=("Markdown (*.md)", "Wszystkie pliki (*.*)"),
        )
        if not result:
            return False
        path = result if isinstance(result, str) else result[0]
        Path(path).write_text(content, encoding="utf-8")
        return True

    def save_binary_file(self, filename: str, content_b64: str) -> bool:
        """Native "Save as" dialog for exported Word/PDF files (content comes base64-encoded)."""
        import base64

        import webview

        ext = Path(filename).suffix.lower()
        kinds = {
            ".docx": "Dokument Word (*.docx)",
            ".pdf": "Dokument PDF (*.pdf)",
            ".png": "Obraz PNG (*.png)",
            ".jpg": "Obraz JPG (*.jpg)",
            ".xml": "Oś czasu Premiere (*.xml)",
        }
        result = self._app.window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=filename,
            file_types=(kinds.get(ext, "Wszystkie pliki (*.*)"), "Wszystkie pliki (*.*)"),
        )
        if not result:
            return False
        path = result if isinstance(result, str) else result[0]
        Path(path).write_bytes(base64.b64decode(content_b64))
        return True

    def open_file(self, kind: str = "image") -> str | None:
        """Native "Open" dialog; returns the chosen path (the local server reads the file itself)."""
        import webview

        types = {
            "image": ("Obrazy (*.png;*.jpg;*.jpeg;*.webp;*.bmp)", "Wszystkie pliki (*.*)"),
            "video": ("Nagrania (*.mp4;*.mov;*.mkv;*.avi;*.webm;*.m4v;*.mts;*.mxf)", "Wszystkie pliki (*.*)"),
            "audio": (
                "Dźwięk i nagrania (*.wav;*.mp3;*.m4a;*.flac;*.ogg;*.opus;*.webm;*.mp4;*.mov;*.mkv)",
                "Wszystkie pliki (*.*)",
            ),
        }
        if kind == "folder":
            result = self._app.window.create_file_dialog(webview.FileDialog.FOLDER)
        else:
            result = self._app.window.create_file_dialog(
                webview.FileDialog.OPEN, allow_multiple=False, file_types=types.get(kind, types["image"])
            )
        if not result:
            return None
        return str(result if isinstance(result, str) else result[0])


def main() -> None:
    try:
        DesktopApp().run()
    except Exception:
        log.exception("Błąd krytyczny")
        from app.desktop import winutil

        winutil.message_box(
            "YTCreator napotkał błąd i musi się zamknąć.\nSzczegóły w pliku logs/app.log.", error=True
        )
        os._exit(1)
