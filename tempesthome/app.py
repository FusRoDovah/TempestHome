"""Builds the parts of TempestHome, connects them and opens the window."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from typing import Any

from tempesthome import APP_NAME, __version__
from tempesthome.core import paths
from tempesthome.core.errors import AppError
from tempesthome.system import autostart, single_instance
from tempesthome.system.tray import Tray

log = logging.getLogger("tempesthome")


def _setup_logging() -> None:
    folder = paths.data_dir()
    folder.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(folder / "tempesthome.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.WARNING, handlers=[handler])
    log.setLevel(logging.INFO)


def _message(text: str) -> None:
    ctypes.windll.user32.MessageBoxW(None, text, APP_NAME, 0x10)


def main() -> None:
    hidden = autostart.OPTION in sys.argv[1:]
    if not single_instance.acquire():
        if not hidden:
            single_instance.bring_to_front()
        return
    _setup_logging()
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open("NUL", "w", encoding="utf-8"))
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_NAME)

    import webview
    from tempest_themes import data_dir as themes_data_dir

    from tempesthome.api import Api
    from tempesthome.server import Server
    from tempesthome.system.desktop import Desktop

    window: Any = None

    kinds = {
        "theme": ("Tempest themes (*.tempest-theme;*.json)",),
        "stitch": ("Stitch designs (*.html;*.htm;*.zip)",),
        "image": ("Pictures (*.png;*.jpg;*.jpeg;*.gif;*.webp)",),
        "program": ("Programs (*.exe;*.lnk)",),
        "csv": ("CSV files (*.csv;*.txt)",),
        "media": ("Music and videos (*.mp3;*.flac;*.wav;*.ogg;*.opus;*.m4a;*.aac;*.wma;*.mp4;*.mkv;*.webm;*.avi;*.mov;*.m3u;*.m3u8)", "All files (*.*)"),
        "file": ("All files (*.*)",),
        "backup": ("TempestHome backups (*.zip)",),
        "export": ("TempestHome exports (*.json)",),
    }

    def choose_file(what: str) -> str | None:
        types = kinds.get(what, (f"{what} ({what})",))
        chosen = window.create_file_dialog(webview.FileDialog.OPEN, file_types=types)
        return chosen[0] if chosen else None

    def choose_folder() -> str | None:
        chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else None

    def save_file(name: str) -> str | None:
        chosen = window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name)
        return (chosen if isinstance(chosen, str) else chosen[0]) if chosen else None

    try:
        api = Api(paths.data_dir(), choose_file=choose_file, save_file=save_file, choose_folder=choose_folder)
    except AppError as problem:
        _message(str(problem))
        return
    except Exception:
        log.exception("The data could not be opened")
        _message(f"TempestHome's data could not be opened. Safety copies are in\n{paths.data_dir() / 'backups'}")
        return

    server = Server(api, paths.resource("ui"), themes_data_dir(), pictures=paths.data_dir() / "images")
    def open_page(page: str) -> None:
        """The tray menu and the desktop panel run this on the window's own thread, where waiting for
        evaluate_js would wait for itself: so it runs on another one."""
        threading.Thread(target=lambda: window.evaluate_js(f"location.hash = '#/{page}'"), daemon=True,
                         name="open page").start()

    tray = Tray(keep_running=lambda: api._settings.get("keep_in_tray"), open_page=open_page,
                installed=api._apps.installed, launch=api._apps.launch)
    server.start()

    def make_panel() -> Any:
        return webview.create_window(f"{APP_NAME} Desktop", f"{server.url}?desk#/dashboard", width=360, height=640,
                                     frameless=True, easy_drag=False, focus=False, shadow=False,
                                     background_color="#080F11", text_select=False)
    desk = Desktop(make_panel, api._settings.all)

    def theme_changed() -> None:
        for target in (window, desk.window):
            if target is not None:
                try:
                    target.evaluate_js("window.tempestThemeChanged && window.tempestThemeChanged()")
                except Exception:  # noqa: BLE001 - the window may be closing
                    log.debug("Theme change not delivered", exc_info=True)

    def notice(item: dict) -> None:
        """A due reminder, task or appointment: a Windows notification, and a message in the open window."""
        tray.notify(item["title"], item["text"])
        if window is not None:
            try:
                window.evaluate_js(f"window.tempestNotice && window.tempestNotice({json.dumps(item)})")
            except Exception:  # noqa: BLE001 - the window may be closing
                log.debug("Notice not shown in the window", exc_info=True)

    api._start(on_theme=theme_changed, on_notice=notice, on_desktop=desk.apply, open_page=tray.open)
    window = webview.create_window(APP_NAME, server.url, width=1400, height=920, min_size=(980, 640),
                                   background_color="#080F11", text_select=True, hidden=hidden)
    window.events.shown += lambda: tray.attach(window.native)
    window.events.closed += desk.close     # quitting closes the desktop panel too
    desk.apply()
    single_instance.on_call(tray.show)
    if not os.environ.get("TEMPESTHOME_HOME"):  # a copy with other data is only a test
        try:
            autostart.repair()
        except OSError:
            log.warning("The start with Windows could not be corrected")
    log.info("Started %s", __version__)
    webview.start(icon=str(paths.resource("ui", "icon.ico")), private_mode=True)
    server.close()
    api._close()
    log.info("Closed")
    single_instance.release()
