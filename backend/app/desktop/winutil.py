"""Small Win32 helpers via ctypes (no-ops on other systems)."""

from __future__ import annotations

import contextlib
import ctypes
import os
import sys
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"


def set_app_user_model_id(app_id: str) -> None:
    """Own taskbar identity, so Windows shows our icon instead of Python's."""
    if IS_WINDOWS:
        with contextlib.suppress(AttributeError, OSError):
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(app_id)


def message_box(text: str, title: str = "YTCreator", error: bool = False) -> None:
    if IS_WINDOWS:
        flags = 0x10 if error else 0x40  # MB_ICONERROR / MB_ICONINFORMATION
        ctypes.windll.user32.MessageBoxW(None, text, title, flags)


def set_window_icon_for_process(icon_path: Path) -> bool:
    """Set big/small icon on every top-level window of this process. Safe from any thread."""
    if not IS_WINDOWS or not icon_path.exists():
        return False
    user32 = ctypes.windll.user32
    image_icon, lr_loadfromfile, wm_seticon = 1, 0x10, 0x80
    big = user32.LoadImageW(None, str(icon_path), image_icon, 256, 256, lr_loadfromfile)
    small = user32.LoadImageW(None, str(icon_path), image_icon, 32, 32, lr_loadfromfile)
    pid = os.getpid()
    found: list[int] = []

    enum_proc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def callback(hwnd: int, _lparam: int) -> bool:
        owner = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if owner.value == pid and user32.IsWindowVisible(ctypes.c_void_p(hwnd)):
            found.append(hwnd)
        return True

    user32.EnumWindows(enum_proc(callback), 0)
    for hwnd in found:
        user32.SendMessageW(ctypes.c_void_p(hwnd), wm_seticon, 1, big)
        user32.SendMessageW(ctypes.c_void_p(hwnd), wm_seticon, 0, small)
    return bool(found)
