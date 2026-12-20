"""Everything the user interface can ask for. Each public method is one call, see server.py."""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tempest_themes import ConfigWatcher

from tempesthome import APP_NAME, __version__
from tempesthome.core.catalog import BY_ID as APPS_BY_ID
from tempesthome.core.errors import AppError
from tempesthome.core.paths import programs_dir
from tempesthome.services.apps import Apps
from tempesthome.services.installer import Installer, newer
from tempesthome.services.modules import Modules
from tempesthome.services.settings import Settings
from tempesthome.services.themes import Themes
from tempesthome.storage.database import Database
from tempesthome.system import autostart

log = logging.getLogger(__name__)


class Api:
    def __init__(self, folder: Path,
                 choose_file: Callable[[str], str | None] | None = None,
                 save_file: Callable[[str], str | None] | None = None,
                 themes: Themes | None = None,
                 installer: Installer | None = None) -> None:
        self._folder = folder
        self._db = Database(folder / "home.db")
        self._settings = Settings(self._db)
        self._modules = Modules(self._db)
        self._apps = Apps(self._db)
        self._themes = themes or Themes()
        self._installer = installer or Installer(folder, self._installed)
        self._choose_file = choose_file
        self._save_file = save_file
        self._theme_stamp = 0
        self._watcher: ConfigWatcher | None = None

    def _installed(self, app_id: str, exe: Path, version: str) -> None:
        self._apps.record(app_id, exe, version, "installed")

    def _start(self, on_theme: Callable[[], None] | None = None) -> None:
        """Watch the shared theme config, so changes made in any Tempest app show up here at once."""
        def changed(_resolved) -> None:
            self._theme_stamp += 1
            if on_theme:
                on_theme()
        self._watcher = ConfigWatcher(self._themes.store, changed)
        self._watcher.start()

    def _close(self) -> None:
        if self._watcher:
            self._watcher.stop()
        self._db.close()

    # start ------------------------------------------------------------------------------------
    def boot(self) -> dict[str, Any]:
        """Everything the interface needs to draw its frame."""
        return {
            "version": __version__, "name": APP_NAME,
            "settings": self._settings.all(),
            "modules": self._modules.list(),
            "theme": self._themes.current(), "themeStamp": self._theme_stamp,
            "autostart": {"possible": autostart.possible(), "on": autostart.is_on() if autostart.possible() else False},
            "folders": {"data": str(self._folder), "programs": str(programs_dir()), "themes": str(self._themes.store.root)},
        }

    def theme_current(self) -> dict[str, Any]:
        return {**self._themes.current(), "themeStamp": self._theme_stamp}

    # setup and settings --------------------------------------------------------------------------
    def finish_setup(self, modules: list, theme: str, date_format: str, time_format: str) -> dict[str, Any]:
        self._modules.apply_choice(modules)
        self._settings.set("date_format", date_format)
        self._settings.set("time_format", time_format)
        if theme:
            self._themes.set_global(theme)
        self._settings.set("setup_done", True)
        return self.boot()

    def set_setting(self, key: str, value: Any) -> dict[str, Any]:
        return self._settings.set(key, value)

    def set_autostart(self, on: bool) -> bool:
        if not autostart.possible():
            raise AppError("Starting with Windows works in the installed program, not when run from source.")
        autostart.switch(bool(on))
        return autostart.is_on()

    def open_folder(self, which: str) -> None:
        folders = {"data": self._folder, "programs": programs_dir(), "themes": self._themes.store.root}
        folder = folders.get(which)
        if folder is None:
            raise AppError("Unknown folder")
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)  # noqa: S606 - a folder of our own
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    # modules ------------------------------------------------------------------------------------
    def modules(self) -> list[dict]:
        return self._modules.list()

    def module_enable(self, module: str, on: bool) -> list[dict]:
        return self._modules.set_enabled(module, bool(on))

    def module_move(self, module: str, step: int) -> list[dict]:
        return self._modules.move(module, step)

    def modules_reset(self) -> list[dict]:
        return self._modules.reset()

    # Tempest apps ----------------------------------------------------------------------------------
    def apps(self) -> list[dict]:
        jobs = {j["app"]: j for j in self._installer.jobs()}
        out = self._apps.status()
        for app in out:
            app["job"] = jobs.get(app["id"])
        return out

    def apps_check(self) -> list[dict]:
        """Ask GitHub for the newest releases. Only called when the user presses the button."""
        out = self.apps()
        problems = []
        for app in out:
            try:
                rel = self._installer.latest(app["id"], fresh=True)
            except AppError as problem:
                problems.append(str(problem))
                rel = None
                if "could not be reached" in str(problem) or "limiting" in str(problem):
                    break
            app["release"] = rel.describe() if rel else None
            app["update"] = bool(rel and app["installed"] and app["version"] and newer(rel.version, app["version"]))
        if problems and all(a.get("release") is None for a in out):
            raise AppError(problems[0])
        return out

    def app_launch(self, app: str) -> None:
        self._apps.launch(app)

    def app_install(self, app: str) -> dict:
        return self._installer.start(app)

    def app_jobs(self) -> list[dict]:
        return self._installer.jobs()

    def app_locate(self, app: str) -> list[dict]:
        if APPS_BY_ID.get(app) is None:
            raise AppError("Unknown Tempest app")
        if self._choose_file is None:
            raise AppError("Choosing files is not possible here")
        chosen = self._choose_file(APPS_BY_ID[app].exe)
        if not chosen:
            return self.apps()
        self._apps.locate(app, chosen)
        return self.apps()

    def app_forget(self, app: str) -> list[dict]:
        return self._apps.forget(app)

    def app_uninstall(self, app: str) -> list[dict]:
        status = next((a for a in self._apps.status() if a["id"] == app), None)
        if status is None or not status["managed"]:
            raise AppError("Only apps installed by TempestHome can be removed here.")
        self._installer.uninstall(app, Path(status["path"]))
        self._apps.forget(app)
        return self.apps()

    # themes ----------------------------------------------------------------------------------------
    def themes(self) -> dict:
        installed = {a["id"]: a["installed"] for a in self._apps.status()}
        return self._themes.state(installed)

    def theme_details(self, theme: str) -> dict:
        return self._themes.details(theme)

    def theme_mode(self, mode: str) -> dict:
        self._themes.set_mode(mode)
        return self.themes()

    def theme_global(self, theme: str) -> dict:
        self._themes.set_global(theme)
        return self.themes()

    def theme_app(self, app: str, theme: str | None) -> dict:
        self._themes.set_app(app, theme)
        return self.themes()

    def theme_favorite(self, theme: str, on: bool) -> dict:
        self._themes.favorite(theme, bool(on))
        return self.themes()

    def theme_import(self) -> dict:
        if self._choose_file is None:
            raise AppError("Choosing files is not possible here")
        chosen = self._choose_file("theme")
        if not chosen:
            return {"imported": None, **self.themes()}
        imported = self._themes.import_file(chosen)
        return {"imported": imported, **self.themes()}

    def theme_export(self, theme: str) -> str | None:
        if self._save_file is None:
            raise AppError("Saving files is not possible here")
        target = self._save_file(f"{theme}.tempest-theme")
        if not target:
            return None
        self._themes.export_file(theme, target)
        return target

    def theme_delete(self, theme: str) -> dict:
        self._themes.delete(theme)
        return self.themes()
