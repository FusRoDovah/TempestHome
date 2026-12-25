"""Builds the parts of TempestHome, connects them and opens the window."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from tempesthome import APP_NAME, __version__
from tempesthome.core import paths
from tempesthome.core.errors import AppError
from tempesthome.system import autostart, relocate, single_instance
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
    args = sys.argv[1:]
    hidden = autostart.OPTION in args
    moved_from = relocate.option(args, relocate.MOVED_FROM)       # started by the copy that moved here
    after = relocate.option(args, relocate.AFTER)
    if after and after.isdigit():
        relocate.wait_for(int(after))
    update_into = relocate.option(args, relocate.UPDATE_INTO)
    if update_into:                                                # the unpacked new version: no window
        _setup_logging()
        relocate.run_update(Path(update_into))
        return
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
    from tempesthome.system.startmenu import StartMenu

    window: Any = None

    kinds = {
        "theme": ("Tempest themes (*.tempest-theme;*.json)",),
        "stitch": ("Stitch designs (*.html;*.htm;*.zip)",),
        "image": ("Pictures (*.png;*.jpg;*.jpeg;*.gif;*.webp)",),
        "program": ("Programs (*.exe;*.lnk)",),
        "app": ("Programs (*.exe)",),
        "csv": ("CSV files (*.csv;*.txt)",),
        "media": ("Music and videos (*.mp3;*.flac;*.wav;*.ogg;*.opus;*.m4a;*.aac;*.wma;*.mp4;*.mkv;*.webm;*.avi;*.mov;*.m3u;*.m3u8)", "All files (*.*)"),
        "file": ("All files (*.*)",),
        "backup": ("TempestHome backups (*.zip)",),
        "export": ("TempestHome exports (*.json)",),
    }

    def choose_file(what: str) -> str | None:
        types = kinds[what]
        chosen = window.create_file_dialog(webview.FileDialog.OPEN, file_types=types)
        return chosen[0] if chosen else None

    def choose_folder() -> str | None:
        chosen = window.create_file_dialog(webview.FileDialog.FOLDER)
        return chosen[0] if chosen else None

    def save_file(name: str) -> str | None:
        chosen = window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name)
        return (chosen if isinstance(chosen, str) else chosen[0]) if chosen else None

    test_copy = bool(os.environ.get("TEMPESTHOME_HOME"))      # a copy with other data leaves Windows' settings alone
    try:
        api = Api(paths.data_dir(), choose_file=choose_file, save_file=save_file, choose_folder=choose_folder,
                  start_menu=None if test_copy else StartMenu(paths.data_dir()))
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

    desk = Desktop(lambda: window.native if window is not None else None, api._settings.all)
    tray = Tray(keep_running=lambda: api._settings.get("keep_in_tray"), open_page=open_page,
                installed=api._apps.installed, launch=api._apps.launch, desktop=desk)
    server.start()

    def theme_changed() -> None:
        if window is not None:
            try:
                window.evaluate_js("window.tempestThemeChanged && window.tempestThemeChanged()")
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

    def quit_app() -> None:
        if not tray.quit() and window is not None:
            window.destroy()

    api._start(on_theme=theme_changed, on_notice=notice, on_desktop=desk.apply, on_quit=quit_app)
    home = paths.home_dir()
    if moved_from and home is not None:
        threading.Thread(target=relocate.finish, args=(Path(moved_from), home), daemon=True, name="finish move").start()
    updated_from = relocate.option(args, relocate.UPDATED_FROM)
    if updated_from:
        api._update_note = "updated"
        threading.Thread(target=relocate.remove_update, args=(Path(updated_from), api._update_folder()), daemon=True,
                         name="remove update").start()
    elif relocate.UPDATE_FAILED in args:
        api._update_note = "failed"
    window = webview.create_window(APP_NAME, server.url, width=1400, height=920, min_size=(980, 640),
                                   background_color="#080F11", text_select=True, hidden=hidden and not desk.wanted())

    def shown() -> None:
        tray.attach(window.native)
        window.native.Activated += lambda *_: desk.activated()
        desk.apply()                       # desktop mode: the window becomes the desktop
    window.events.shown += shown
    window.events.closed += desk.close
    single_instance.on_call(tray.show)
    if not test_copy:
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
