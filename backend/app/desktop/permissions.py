"""WebView2 permissions of the program window: the microphone for the program's own page (stage 7 consent).

pywebview leaves WebView2's permission requests unhandled (an English Edge prompt, or a silent refusal), so
the consent recording in the window would not work. The program's own page (http://127.0.0.1:<port>) gets the
microphone without a prompt — the creator clicks "Record" there themselves; any other page and any other
permission keep WebView2's default behaviour.
"""

from __future__ import annotations

import logging
import time
from typing import Any

log = logging.getLogger("ytcreator.desktop")


def allow_microphone(window: Any, origin: str, timeout: float = 15.0) -> bool:
    """Called from a worker thread once the window exists; waits for WebView2 to be ready."""
    try:
        from Microsoft.Web.WebView2.Core import (
            CoreWebView2PermissionKind,
            CoreWebView2PermissionState,
        )
        from System import Func
    except Exception as exc:  # noqa: BLE001 — not the WebView2 backend
        log.info("Mikrofon: brak WebView2 (%s)", exc)
        return False

    def on_request(_sender: Any, args: Any) -> None:
        if args.PermissionKind == CoreWebView2PermissionKind.Microphone and str(args.Uri).startswith(origin):
            args.State = CoreWebView2PermissionState.Allow

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        form = getattr(window, "native", None)

        def attach(form: Any = form) -> bool:
            core = getattr(getattr(form, "webview", None), "CoreWebView2", None)
            if core is None:
                return False
            core.PermissionRequested += on_request
            return True

        try:
            if form is not None and bool(form.Invoke(Func[bool](attach))):
                log.info("Mikrofon dozwolony dla %s", origin)
                return True
        except Exception as exc:  # noqa: BLE001 — window still being created
            log.debug("Mikrofon: %s", exc)
        time.sleep(0.2)
    log.warning("Mikrofon: WebView2 nie był gotowy")
    return False
