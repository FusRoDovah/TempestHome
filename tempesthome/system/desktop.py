"""Desktop mode: the whole TempestHome window as the Windows desktop.

The window loses its frame and its taskbar button, fills a screen up to the taskbar, belongs to the
desktop and stays behind every other window, so "show desktop" (Win+D) shows TempestHome. Every few
seconds it is put back in place, which also follows changed screens and a restarted Explorer.
Switched off, it is a normal window again.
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

GWL_EXSTYLE, GWLP_HWNDPARENT = -20, -8
WS_EX_TOOLWINDOW, WS_EX_APPWINDOW = 0x80, 0x40000
HWND_BOTTOM = 1
SWP_NOSIZE, SWP_NOMOVE, SWP_NOACTIVATE, SWP_NOOWNERZORDER, SWP_FRAMECHANGED = 0x1, 0x2, 0x10, 0x200, 0x20
MONITORINFOF_PRIMARY = 1
NORMAL_SIZE = (1400, 920)          # the window's size when desktop mode is switched off again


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


def place(screens: list[dict[str, Any]], screen: int) -> tuple[int, int, int, int] | None:
    """The chosen screen without its taskbar, (x, y, width, height). A screen that is gone means the main one."""
    if not screens:
        return None
    return screens[screen if 0 <= screen < len(screens) else 0]["work"]


def centered(screens: list[dict[str, Any]], scale: float) -> tuple[int, int, int, int] | None:
    """A normal window in the middle of the main screen."""
    if not screens:
        return None
    x, y, w, h = screens[0]["work"]
    width, height = min(w, round(NORMAL_SIZE[0] * scale)), min(h, round(NORMAL_SIZE[1] * scale))
    return (x + (w - width) // 2, y + (h - height) // 2, width, height)


def _user32() -> Any:
    user32 = ctypes.windll.user32
    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [W.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetWindowPos.argtypes = [W.HWND, W.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, W.UINT]
    user32.FindWindowW.restype = W.HWND
    return user32


def _scale(user32: Any) -> float:
    return (user32.GetDpiForSystem() if hasattr(user32, "GetDpiForSystem") else 96) / 96


class Desktop:
    """Moves TempestHome's window onto the desktop and back, following the settings.

    `form` gives the window's Windows Forms form once it exists; `settings` the current settings."""

    def __init__(self, form: Callable[[], Any], settings: Callable[[], dict[str, Any]]) -> None:
        self._form = form
        self._settings = settings
        self._on = False
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._closing = False
        self._watching = False

    @property
    def on(self) -> bool:
        return self._on

    def wanted(self) -> bool:
        return sys.platform == "win32" and bool(self._settings().get("desktop_mode"))

    def apply(self) -> None:
        """Follows the settings. Called when the window is shown and when a desktop setting changes."""
        if sys.platform != "win32" or self._closing or self._form() is None:
            return
        want = self.wanted()
        with self._lock:
            changed, self._on = want != self._on, want
        if changed:
            self._on_ui(self._enter if want else self._leave)
        elif want:
            self._fit()
        if want and not self._watching:
            self._watching = True
            threading.Thread(target=self._keep_in_place, daemon=True, name="desktop mode").start()

    def close(self) -> None:
        self._closing = True
        self._wake.set()

    def reveal(self) -> None:
        """"Open TempestHome" while it is the desktop: show the desktop, as Win+D does."""
        try:
            from System import Activator, Type  # provided by pythonnet
            from System.Reflection import BindingFlags
            shell_type = Type.GetTypeFromProgID("Shell.Application")
            shell = Activator.CreateInstance(shell_type)
            shell_type.InvokeMember("ToggleDesktop", BindingFlags.InvokeMethod, None, shell, None)
        except Exception:  # noqa: BLE001 - only a convenience
            log.warning("Showing the desktop failed", exc_info=True)

    # --- on the window's thread ----------------------------------------------------------------------
    def _on_ui(self, work: Callable[[], None]) -> None:
        form = self._form()
        if form is None or form.IsDisposed:
            return
        from System import Action  # provided by pythonnet

        def safe() -> None:
            try:
                work()
            except Exception:
                log.exception("Desktop mode failed")
        form.BeginInvoke(Action(safe))

    # Windows Forms' own ShowInTaskbar would build the window again under the web view, so the
    # taskbar button is taken away with the window's extended style, while it is hidden for a moment.
    def _enter(self) -> None:
        from System.Windows.Forms import FormBorderStyle, FormWindowState
        form = self._form()
        if form.WindowState != FormWindowState.Normal:
            form.WindowState = FormWindowState.Normal
        form.FormBorderStyle = getattr(FormBorderStyle, "None")
        self._taskbar_button(int(form.Handle.ToInt64()), False)
        self._fit()

    def _leave(self) -> None:
        from System.Windows.Forms import FormBorderStyle
        form = self._form()
        user32 = _user32()
        hwnd = int(form.Handle.ToInt64())
        user32.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, 0)
        form.FormBorderStyle = FormBorderStyle.Sizable
        self._taskbar_button(hwnd, True)
        spot = centered(monitors(), _scale(user32))
        if spot:
            user32.SetWindowPos(hwnd, None, *spot, SWP_NOOWNERZORDER | SWP_FRAMECHANGED)
        form.Activate()

    @staticmethod
    def _taskbar_button(hwnd: int, show: bool) -> None:
        user32 = _user32()
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        wanted = (style & ~WS_EX_TOOLWINDOW) | WS_EX_APPWINDOW if show else (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        if wanted == style:
            return
        visible = user32.IsWindowVisible(W.HWND(hwnd))
        if visible:
            user32.ShowWindow(W.HWND(hwnd), 0)           # SW_HIDE: the taskbar notices the change on showing again
        user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, wanted)
        if visible:
            user32.ShowWindow(W.HWND(hwnd), 8 if not show else 5)   # SW_SHOWNA / SW_SHOW

    # --- from any thread --------------------------------------------------------------------------------
    def _keep_in_place(self) -> None:
        while not self._wake.wait(3):
            if self._on:
                try:
                    self._fit()
                except Exception:  # noqa: BLE001 - tried again in a moment
                    log.debug("Placing the window on the desktop failed", exc_info=True)
        self._watching = False

    def _fit(self) -> None:
        form = self._form()
        if form is None or not self._on:
            return
        user32 = _user32()
        try:
            hwnd = int(form.Handle.ToInt64())
        except Exception:  # noqa: BLE001 - closing
            return
        if not user32.IsWindow(W.HWND(hwnd)) or not user32.IsWindowVisible(W.HWND(hwnd)):
            return
        style = user32.GetWindowLongPtrW(hwnd, GWL_EXSTYLE)
        wanted = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        if wanted != style:
            user32.SetWindowLongPtrW(hwnd, GWL_EXSTYLE, wanted)
        desktop = user32.FindWindowW("Progman", None)   # owned by the desktop: Win+D shows it
        if desktop and user32.GetWindowLongPtrW(hwnd, GWLP_HWNDPARENT) != desktop:
            user32.SetWindowLongPtrW(hwnd, GWLP_HWNDPARENT, desktop)
        spot = place(monitors(), int(self._settings().get("desktop_screen", 0)))
        if spot is None:
            return
        rect = W.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        here = (rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)
        flags = SWP_NOACTIVATE | SWP_NOOWNERZORDER | (SWP_NOSIZE | SWP_NOMOVE if here == spot else 0)
        user32.SetWindowPos(hwnd, HWND_BOTTOM, *spot, flags)

    def activated(self) -> None:
        """Clicked: it stays behind the other windows."""
        if self._on:
            threading.Thread(target=self._fit, daemon=True, name="desktop mode").start()
