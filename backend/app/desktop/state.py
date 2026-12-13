"""Bridge between the HTTP API and the running desktop shell (if any)."""

from __future__ import annotations

from typing import Protocol


class DesktopShell(Protocol):
    def show_window(self) -> None: ...

    def quit(self) -> None: ...


shell: DesktopShell | None = None

CLOSE_ACTION_KEY = "app.close_action"
CLOSE_ACTIONS = ("ask", "tray", "quit")
