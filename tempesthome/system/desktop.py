"""Desktop mode: the dashboard's widgets as a panel on the Windows desktop.

The panel is a borderless window along one edge of a screen. It has no taskbar button, never takes
the focus away from other windows, stays behind them, and belongs to the desktop, so "show desktop"
(Win+D) does not hide it. Every few seconds it is put back in place, which also follows changed
screens and a restarted Explorer.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from collections.abc import Callable
from ctypes import wintypes as W
from typing import Any

log = logging.getLogger(__name__)

WIDTHS = {"narrow": 360, "wide": 480}        # logical pixels at 100 % scaling
SIDES = ("right", "left")
GWL_EXSTYLE, GWLP_HWNDPARENT = -20, -8
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW, WS_EX_NOACTIVATE = 0x80, 0x40000, 0x08000000
HWND_BOTTOM = 1
SWP_NOACTIVATE, SWP_NOOWNERZORDER = 0x10, 0x200
MONITORINFOF_PRIMARY = 1


class MONITORINFOEXW(ctypes.Structure):
    _fields_ = [("cbSize", W.DWORD), ("rcMonitor", W.RECT), ("rcWork", W.RECT), ("dwFlags", W.DWORD),
                ("szDevice", W.WCHAR * 32)]


def monitors() -> list[dict[str, Any]]:
    """The screens, the main one first, then from left to right. `work` leaves out the taskbar."""
    if sys.platform != "win32":
        return []
    user32 = ctypes.windll.user32
    found: list[dict[str, Any]] = []
    callback_type = ctypes.WINFUNCTYPE(W.BOOL, W.HMONITOR, W.HDC, ctypes.POINTER(W.RECT), W.LPARAM)

    def each(handle, _dc, _rect, _data) -> bool:
        info = MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        if user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            r, m = info.rcWork, info.rcMonitor
            found.append({"primary": bool(info.dwFlags & MONITORINFOF_PRIMARY), "device": info.szDevice,
                          "work": (r.left, r.top, r.right - r.left, r.bottom - r.top),
                          "size": (m.right - m.left, m.bottom - m.top), "left": m.left})
        return True

    user32.EnumDisplayMonitors.argtypes = [W.HDC, ctypes.c_void_p, callback_type, W.LPARAM]
    user32.GetMonitorInfoW.argtypes = [W.HMONITOR, ctypes.c_void_p]
    user32.EnumDisplayMonitors(None, None, callback_type(each), 0)
    found.sort(key=lambda s: (not s["primary"], s["left"]))
    return found


def screen_names(screens: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """For the settings page."""
    return [{"index": i, "name": f"Screen {i + 1}{' (main)' if s['primary'] else ''} · {s['size'][0]} × {s['size'][1]}"}
            for i, s in enumerate(screens)]


def place(screens: list[dict[str, Any]], screen: int, side: str, width: str, scale: float) -> tuple[int, int, int, int] | None:
    """Where the panel goes: (x, y, width, height) in screen pixels. A screen that is gone means the main one."""
    if not screens:
        return None
    x, y, w, h = screens[screen if 0 <= screen < len(screens) else 0]["work"]
    panel = min(w, round(WIDTHS.get(width, WIDTHS["narrow"]) * scale))
    return (x + w - panel if side != "left" else x, y, panel, h)


class Desktop:
    """Opens, moves and closes the panel window. `create` makes the pywebview window."""

    def __init__(self, create: Callable[[], Any], settings: Callable[[], dict[str, Any]]) -> None:
        self._create = create
        self._settings = settings
        self._window: Any = None
        self._hwnd: int | None = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._closing = False

    @property
    def window(self) -> Any:
        return self._window

    def apply(self) -> None:
        """Follows the settings: opens or closes the panel, or moves it."""
        if sys.platform != "win32" or self._closing:
            return
        on = bool(self._settings().get("desktop_mode"))
        with self._lock:
            if on and self._window is None:
                self._window = self._create()
                self._window.events.shown += self._shown
                self._window.events.closed += self._closed
                return
            window = self._window if not on else None
        if window is not None:
            window.destroy()
        elif on:
            self._fit()

    def close(self) -> None:
        """When TempestHome quits: the panel goes too, so the program can end."""
        self._closing = True
        self._stop.set()
        with self._lock:
            window = self._window
        if window is not None:
            try:
                window.destroy()
            except Exception:  # noqa: BLE001 - it may be gone already
                log.debug("The desktop panel was closed already", exc_info=True)

    def _closed(self) -> None:
        with self._lock:
            self._window, self._hwnd = None, None

    def _shown(self) -> None:
        try:
            self._hwnd = int(self._window.native.Handle.ToInt64())
        except Exception:  # noqa: BLE001
            log.exception("The desktop panel has no window handle")
            return
        self._fit()
        self._stop.clear()
        threading.Thread(target=self._keep_in_place, daemon=True, name="desktop panel").start()

    def _keep_in_place(self) -> None:
        while not self._stop.wait(3):
            if self._hwnd is None:
                return
            try:
                self._fit()
            except Exception:  # noqa: BLE001 - tried again in a moment
                log.debug("Placing the desktop panel failed", exc_info=True)

    def _fit(self) -> None:
        hwnd = self._hwnd
        if hwnd is None:
            return
        user32 = ctypes.windll.user32
        user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.GetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int]
        user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
        user32.SetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int, ctypes.c_ssize_t]
        user32.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
        user32.FindWindowW.restype = W.HWND
        if not user32.IsWindow(W.HWND(hwnd)):
            return
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        wanted = (style | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE) & ~WS_EX_APPWINDOW
        if wanted != style:
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, wanted)
        desktop = user32.FindWindowW("Progman", None)   # owned by the desktop: Win+D leaves it alone
        if desktop and user32.GetWindowLongPtrW(hwnd, GWLP_HWNDPARENT) != (desktop or 0):
            user32.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, desktop)
        s = self._settings()
        dpi = user32.GetDpiForSystem() if hasattr(user32, "GetDpiForSystem") else 96
        spot = place(monitors(), int(s.get("desktop_screen", 0)), s.get("desktop_side", "right"),
                     s.get("desktop_width", "narrow"), dpi / 96)
        if spot is None:
            return
        rect = W.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        here = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        flags = SWP_NOACTIVATE | SWP_NOOWNERZORDER | (0x1 | 0x2 if here == spot else 0)   # SWP_NOSIZE | SWP_NOMOVE
        user32.SetWindowPos(hwnd, HWND_BOTTOM, *spot, flags)
