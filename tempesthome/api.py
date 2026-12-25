"""Everything the user interface can ask for. Each public method is one call, see server.py."""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import threading
from datetime import date, datetime, timedelta
from collections.abc import Callable
from pathlib import Path
from typing import Any

from tempest_themes import ConfigWatcher

from tempesthome import APP_NAME, __version__
from tempesthome.core.catalog import BY_ID as APPS_BY_ID, HOME
from tempesthome.core.errors import AppError
from tempesthome.core.paths import default_programs_dir, home_dir, programs_dir, use_programs_dir
from tempesthome.services import activity, programs_folder, stitch
from tempesthome.services.apps import Apps
from tempesthome.services.data import Data
from tempesthome.services.finance import Finance
from tempesthome.services.games import Games
from tempesthome.services.launcher import Launcher
from tempesthome.services.learning import Learning
from tempesthome.services.pictures import Pictures
from tempesthome.services.reading import Reading
from tempesthome.services.records import Records
from tempesthome.services.shortcuts import Shortcuts
from tempesthome.services.installer import Installer, Job, Release, newer
from tempesthome.services.modules import Modules
from tempesthome.services.planner import Planner
from tempesthome.services.settings import Settings
from tempesthome.services.themes import Themes
from tempesthome.services.vrchat import VRChatProjects
from tempesthome.services.vrcget import VrcGet
from tempesthome.services.widgets import Widgets
from tempesthome.storage.database import Database
from tempesthome.system import autostart, desktop, relocate
from tempesthome.system.startmenu import StartMenu

log = logging.getLogger(__name__)


def _clean_palette(d: dict, old: dict | None) -> dict:
    """A saved palette: a name and some of the theme color tokens, each a valid color."""
    from tempest_themes.colors import is_color
    from tempest_themes.validate import COLOR_KEYS

    from tempesthome.core import fields as F
    colors = d.get("colors")
    if not isinstance(colors, dict) or not colors or not set(colors) <= set(COLOR_KEYS) or not all(is_color(v) for v in colors.values()):
        raise AppError("A palette needs valid theme colors")
    return {"name": F.text(d.get("name"), "Name", 60, required=True), "colors": json.dumps(colors)}


def _palette_out(r: dict) -> dict:
    return {"id": r["id"], "name": r["name"], "colors": json.loads(r["colors"])}


class Api:
    def __init__(self, folder: Path,
                 choose_file: Callable[[str], str | None] | None = None,
                 save_file: Callable[[str], str | None] | None = None,
                 themes: Themes | None = None,
                 installer: Installer | None = None,
                 choose_folder: Callable[[], str | None] | None = None,
                 launcher: Launcher | None = None,
                 vrchat: VRChatProjects | None = None,
                 vrcget: VrcGet | None = None,
                 start_menu: StartMenu | None = None) -> None:
        self._folder = folder
        use_programs_dir(programs_folder.load(folder))
        self._programs_target: Path | None = None      # chosen in programs_folder_choose, moved to in programs_folder_move
        self._home_target: Path | None = None          # chosen in home_move_choose, moved to in home_move
        self._update_note: str | None = None           # "updated" or "failed" after a self-update (app.py), told once
        self._home_release: Release | None = None      # what GitHub has for TempestHome, once asked
        self._home_checked = False
        self._home_job: Job | None = None
        self._on_quit: Callable[[], None] | None = None   # ends TempestHome (app.py), set in _start
        self._db = Database(folder / "home.db")
        self._settings = Settings(self._db)
        self._modules = Modules(self._db)
        self._apps = Apps(self._db)
        self._planner = Planner(self._db)
        self._games = Games(self._db)
        self._reading = Reading(self._db)
        self._learning = Learning(self._db)
        self._vrchat = vrchat or VRChatProjects()
        self._finance = Finance(self._db)
        self._shortcuts = Shortcuts(self._db)
        self._widgets = Widgets(self._db)
        self._palettes = Records(self._db, "palettes", _clean_palette, _palette_out, order="name COLLATE NOCASE")
        self._data = Data(self._db, folder / "images")
        self._notice: Callable[[dict], None] | None = None
        self._pictures = Pictures(folder / "images")
        self._launcher = launcher or Launcher()
        self._choose_folder = choose_folder
        self._themes = themes or Themes()
        self._installer = installer or Installer(folder, self._installed)
        self._vrcget = vrcget or VrcGet(self._installer)
        self._choose_file = choose_file
        self._save_file = save_file
        self._theme_stamp = 0
        self._watcher: ConfigWatcher | None = None
        self._stop = threading.Event()
        self._start_menu = start_menu                  # None: the Start menu is left alone (tests, copies with other data)

    def _installed(self, app_id: str, exe: Path, version: str) -> None:
        for name in APPS_BY_ID[app_id].former:
            old = programs_dir() / name / f"{name}.exe"
            if not old.exists():
                programs_folder.update_program(self._db, old, exe)
        self._apps.record(app_id, exe, version, "installed")
        self._sync_start_menu()

    def _sync_start_menu(self) -> bool:
        """Start menu entries for what TempestHome installed, and for itself. False when that failed, which
        never stops anything else: it is tried again at the next start."""
        if self._start_menu is None:
            return True
        try:
            wanted, keep = {}, ()
            if self._settings.get("start_menu"):
                for app in self._apps.installed():
                    exe = Path(app["path"])
                    if app["managed"] or any(programs_folder.same(exe.parent, programs_dir() / name)
                                             for name in APPS_BY_ID[app["id"]].names):
                        wanted[app["name"]] = (exe, app["description"])
                home = home_dir()
                if home is not None:
                    wanted[HOME.name] = (home / HOME.exe, HOME.description)
                else:
                    keep = (HOME.name,)      # run from source: the entry belongs to the installed program
            self._start_menu.sync(wanted, keep)
            return True
        except Exception:  # noqa: BLE001
            log.exception("The Start menu entries could not be updated")
            return False

    def _start(self, on_theme: Callable[[], None] | None = None,
               on_notice: Callable[[dict], None] | None = None,
               on_desktop: Callable[[], None] | None = None,
               on_quit: Callable[[], None] | None = None) -> None:
        """Watch the shared theme config, so changes made in any Tempest app show up here at once,
        and announce due reminders, tasks and appointments."""
        def changed(_resolved) -> None:
            self._theme_stamp += 1
            if on_theme:
                on_theme()
        self._watcher = ConfigWatcher(self._themes.store, changed)
        self._watcher.start()
        self._notice = on_notice
        self._on_desktop = on_desktop
        self._on_quit = on_quit
        threading.Thread(target=self._sync_start_menu, daemon=True, name="start menu").start()
        if on_notice:
            threading.Thread(target=self._announce, args=(on_notice,), daemon=True, name="notices").start()

    def _notices(self) -> list[dict]:
        """Due things not announced before, as the settings and the enabled modules allow."""
        s = self._settings.all()
        if "tasks" not in self._modules.enabled_ids():
            return []
        return self._planner.due_notices(datetime.now(), tasks=s["notify_tasks"], events=s["notify_events"],
                                         reminders=s["notify_reminders"], lead_minutes=s["event_lead"])

    def _announce(self, on_notice: Callable[[dict], None]) -> None:
        """Looks shortly after the start (things that came due while TempestHome was closed), then every 30 s."""
        pause = 2
        while not self._stop.wait(pause):
            pause = 30
            try:
                for notice in self._notices():
                    on_notice(notice)
            except Exception:  # noqa: BLE001 - a broken notice must never stop the program
                log.exception("Announcing failed")

    def _close(self) -> None:
        self._stop.set()
        if self._watcher:
            self._watcher.stop()
        self._db.close()

    # start ------------------------------------------------------------------------------------
    def boot(self) -> dict[str, Any]:
        """Everything the interface needs to draw its frame."""
        if not getattr(self, "_loaded", False):
            self._loaded = True
            log.info("Interface loaded")  # tools/check_build.py waits for this line
        return {
            "version": __version__, "name": APP_NAME,
            "settings": self._settings.all(),
            "modules": self._modules.list(),
            "theme": self._themes.current(), "themeStamp": self._theme_stamp,
            "autostart": {"possible": autostart.possible(), "on": autostart.is_on() if autostart.possible() else False},
            "folders": self._folders(),
            "updateNote": self._take_update_note(),
        }

    def _take_update_note(self) -> str | None:
        note, self._update_note = self._update_note, None
        return note

    def _folders(self) -> dict[str, Any]:
        return {"data": str(self._folder), "programs": str(programs_dir()), "themes": str(self._themes.store.root),
                "programsDefault": str(default_programs_dir()),
                "programsChosen": not programs_folder.same(programs_dir(), default_programs_dir()),
                "home": str(home_dir()) if home_dir() else None,
                "homeWithApps": bool(home_dir() and programs_folder.same(home_dir(), programs_dir() / APP_NAME))}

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
        values = self._settings.set(key, value)
        if key.startswith("desktop_") and getattr(self, "_on_desktop", None):
            self._on_desktop()
        if key == "start_menu" and not self._sync_start_menu():
            self._settings.set(key, not value)
            raise AppError("The Start menu could not be changed. The log file in the data folder has the details.")
        return values

    # desktop mode --------------------------------------------------------------------------------------
    def desktop_screens(self) -> list[dict[str, Any]]:
        return desktop.screen_names(desktop.monitors())

    def set_autostart(self, on: bool) -> bool:
        if not autostart.possible():
            raise AppError("Starting with Windows works in the installed program, not when run from source.")
        autostart.switch(bool(on))
        return autostart.is_on()

    def open_folder(self, which: str) -> None:
        folders = {"data": self._folder, "programs": programs_dir(), "themes": self._themes.store.root, "home": home_dir()}
        folder = folders.get(which)
        if folder is None:
            raise AppError("Unknown folder")
        folder.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(folder)  # noqa: S606 - a folder of our own
        else:
            subprocess.Popen(["xdg-open", str(folder)])

    # where Tempest apps are installed -------------------------------------------------------------------
    def programs_folder_choose(self, default: bool = False) -> dict[str, Any] | None:
        """Step one of changing the apps folder: the user picks a folder (or the default), which is checked,
        and learns what would be moved. Nothing changes until programs_folder_move."""
        if default:
            target = default_programs_dir()
        else:
            if self._choose_folder is None:
                raise AppError("Choosing folders is not possible here")
            chosen = self._choose_folder()
            if not chosen:
                return None
            target = Path(chosen)
        current = programs_dir()
        programs_folder.recover(current)
        programs_folder.check(target, current, self._folder, home_dir(), default=default)
        self._programs_target = target
        return {"path": str(target), "moves": programs_folder.present(current)}

    def programs_folder_move(self) -> dict[str, Any]:
        """Step two: moves what TempestHome installed into the chosen folder and installs there from now on."""
        target, self._programs_target = self._programs_target, None
        if target is None:
            raise AppError("Choose the folder first")
        current = programs_dir()
        default = programs_folder.same(target, default_programs_dir())
        programs_folder.check(target, current, self._folder, home_dir(), default=default)
        with self._installer.hold(), self._vrcget.hold():
            names = programs_folder.present(current)
            programs_folder.move(current, target, names)
            try:
                programs_folder.save(self._folder, None if default else target)
            except OSError as problem:
                programs_folder.move(target, current, names)
                raise AppError("The new folder could not be remembered, so the apps were moved back.") from problem
            use_programs_dir(None if default else target)
            programs_folder.update_paths(self._db, current, target, names)
        self._sync_start_menu()
        log.info("Tempest apps moved from %s to %s (%s)", current, target, ", ".join(names) or "nothing installed")
        return {"folders": self._folders(), "moved": names}

    # where TempestHome itself is ---------------------------------------------------------------------------
    def home_move_choose(self, apps: bool = False) -> dict[str, Any] | None:
        """Step one of moving TempestHome: a folder (or the Tempest apps folder) is chosen and checked."""
        home = home_dir()
        if home is None:
            raise AppError("Moving TempestHome works in the finished program, not when run from source.")
        if apps:
            folder = programs_dir()
            try:
                folder.mkdir(parents=True, exist_ok=True)
            except OSError as problem:
                raise AppError(f"The folder {folder} could not be created.") from problem
        else:
            if self._choose_folder is None:
                raise AppError("Choosing folders is not possible here")
            chosen = self._choose_folder()
            if not chosen:
                return None
            folder = Path(chosen)
        self._home_target = relocate.check(folder, home, self._folder, programs_dir())
        return {"path": str(self._home_target)}

    def home_move(self) -> dict[str, Any]:
        """Step two: copies TempestHome there and starts the copy, which removes this one once it has ended."""
        target, self._home_target = self._home_target, None
        home = home_dir()
        if target is None or home is None:
            raise AppError("Choose the folder first")
        relocate.check(target.parent, home, self._folder, programs_dir())
        relocate.copy(home, target)
        try:
            relocate.start(target, home)
        except OSError as problem:
            shutil.rmtree(target, ignore_errors=True)
            raise AppError("The moved TempestHome could not be started, so it stays where it is.") from problem
        log.info("Moving to %s; the new copy takes over", target)
        if self._on_quit:
            threading.Timer(0.8, self._on_quit).start()     # after this answer has reached the window
        return {"path": str(target)}

    # updating TempestHome itself -------------------------------------------------------------------------
    def _update_folder(self) -> Path:
        return self._folder / "update"

    def home_update_status(self, fresh: bool = False) -> dict[str, Any]:
        """Whether GitHub has a newer TempestHome. Without fresh it asks once per start, and only when the
        setting allows it and this is the finished program; fresh (the user pressed a button) always asks."""
        possible = home_dir() is not None
        if fresh or (not self._home_checked and possible and self._settings.get("update_check")):
            self._home_checked = True
            try:
                self._home_release = self._installer.latest(HOME.id, fresh=fresh)
            except AppError:
                if fresh:
                    raise
                log.info("TempestHome's update check could not reach GitHub")
        release = self._home_release
        return {"current": __version__, "possible": possible,
                "latest": release.describe() if release else None,
                "update": bool(release and newer(release.version, __version__)),
                "job": self._home_job.describe() if self._home_job else None}

    def home_update(self) -> dict[str, Any]:
        """Downloads the new version, checks it, unpacks it and hands over to it (system/relocate.py)."""
        home = home_dir()
        if home is None:
            raise AppError("Updating itself works in the finished program. When run from source, update the checkout.")
        release = self._home_release
        if release is None or not newer(release.version, __version__):
            raise AppError("TempestHome is up to date.")
        if self._home_job and self._home_job.state not in ("done", "failed"):
            raise AppError("TempestHome is being updated already.")
        job = Job(HOME.id, version=release.version)
        self._home_job = job
        threading.Thread(target=self._home_update_work, args=(job, release, home), daemon=True, name="update home").start()
        return job.describe()

    def _home_update_work(self, job: Job, release: Release, home: Path) -> None:
        try:
            file = self._installer.download(release, job)
            job.state = "installing"
            new = relocate.unpack(file, self._update_folder())
            file.unlink(missing_ok=True)
            relocate.start_update(new, home)
            log.info("Updating to %s; the new version takes over", release.version)
            job.state = "done"
            if self._on_quit:
                threading.Timer(1.5, self._on_quit).start()   # time for the window to show "Restarting"
        except AppError as problem:
            job.state, job.error = "failed", str(problem)
        except Exception:
            log.exception("Updating TempestHome failed")
            job.state, job.error = "failed", "The update failed. The log file in the data folder has the details."

    def home_update_job(self) -> dict[str, Any] | None:
        return self._home_job.describe() if self._home_job else None

    # data: backup, restore, export, import ----------------------------------------------------------
    def data_backup(self) -> dict[str, Any] | None:
        target = self._save_as(f"TempestHome backup {datetime.now():%Y-%m-%d}.zip")
        return self._data.backup(target) if target else None

    def data_restore(self) -> dict[str, Any] | None:
        """Replaces all data with a backup. A safety copy of the current data is made first."""
        chosen = self._pick("backup")
        if not chosen:
            return None
        result = self._data.restore(chosen)
        self._modules = Modules(self._db)   # modules a newer version knows are added again
        self._sync_start_menu()
        return {**result, "boot": self.boot()}

    def data_export(self) -> dict[str, Any] | None:
        target = self._save_as(f"TempestHome export {datetime.now():%Y-%m-%d}.json")
        return self._data.export(target) if target else None

    def data_import(self) -> dict[str, Any] | None:
        chosen = self._pick("export")
        if not chosen:
            return None
        result = self._data.import_(chosen)
        self._modules = Modules(self._db)
        self._sync_start_menu()
        return {**result, "boot": self.boot()}

    def data_copies(self) -> list[dict]:
        return self._data.backups()

    def notification_test(self) -> bool:
        """Shows a test notification. False when notifications cannot be shown (no taskbar icon)."""
        if self._notice is None:
            return False
        self._notice({"kind": "test", "key": f"test:{datetime.now().isoformat()}", "title": "TempestHome",
                      "text": "Notifications work. Reminders, tasks and appointments are announced like this."})
        return True

    def about(self) -> dict[str, Any]:
        from importlib import metadata

        def version(package: str) -> str | None:
            try:
                return metadata.version(package)
            except metadata.PackageNotFoundError:
                return None
        return {"version": __version__, "python": sys.version.split()[0], "pywebview": version("pywebview"),
                "tempest_themes": version("tempest-themes"), "schema": self._db.value("PRAGMA user_version"),
                "frozen": bool(getattr(sys, "frozen", False))}

    # planner: tasks, calendar, reminders -----------------------------------------------------------
    def planner(self) -> dict[str, Any]:
        return self._planner.state()

    def task_save(self, task: dict) -> dict[str, Any]:
        saved = self._planner.task_save(task)
        return {"saved": saved, **self._planner.state()}

    def task_done(self, task: str, done: bool) -> dict[str, Any]:
        self._planner.task_done(task, bool(done))
        return self._planner.state()

    def task_delete(self, task: str) -> dict[str, Any]:
        self._planner.task_delete(task)
        return self._planner.state()

    def event_save(self, event: dict) -> dict[str, Any]:
        saved = self._planner.event_save(event)
        return {"saved": saved, **self._planner.state()}

    def event_delete(self, event: str) -> dict[str, Any]:
        self._planner.event_delete(event)
        return self._planner.state()

    def event_skip(self, event: str, day: str) -> dict[str, Any]:
        self._planner.event_skip(event, day)
        return self._planner.state()

    def calendar(self, first: str, last: str) -> list[dict]:
        return self._planner.occurrences(first, last)

    def reminder_save(self, reminder: dict) -> dict[str, Any]:
        saved = self._planner.reminder_save(reminder)
        return {"saved": saved, **self._planner.state()}

    def reminder_done(self, reminder: str) -> dict[str, Any]:
        self._planner.reminder_done(reminder)
        return self._planner.state()

    def reminder_reopen(self, reminder: str) -> dict[str, Any]:
        self._planner.reminder_reopen(reminder)
        return self._planner.state()

    def reminder_snooze(self, reminder: str, minutes: int) -> dict[str, Any]:
        self._planner.reminder_snooze(reminder, minutes)
        return self._planner.state()

    def reminder_delete(self, reminder: str) -> dict[str, Any]:
        self._planner.reminder_delete(reminder)
        return self._planner.state()

    # files the user picks -------------------------------------------------------------------------
    def _pick(self, what: str) -> str | None:
        if self._choose_file is None:
            raise AppError("Choosing files is not possible here")
        return self._choose_file(what)

    def _save_as(self, name: str) -> str | None:
        if self._save_file is None:
            raise AppError("Saving files is not possible here")
        return self._save_file(name)

    def _cover(self, records, item_id: str, remove: bool) -> dict | None:
        old = records.raw(item_id)
        if remove:
            records.update(item_id, cover=None)
        else:
            chosen = self._pick("image")
            if not chosen:
                return None
            records.update(item_id, cover=self._pictures.add(chosen))
        self._pictures.remove(old["cover"])
        return records.get(item_id)

    # dashboard -----------------------------------------------------------------------------------------
    def dashboard(self) -> dict[str, Any]:
        """The placed widgets of switched-on modules with what each one shows, and the saved layouts.
        Hidden widgets get no data."""
        on = self._modules.enabled_ids()
        layout = self._widgets.layout(on)
        data = {}
        for widget in layout["widgets"]:
            if widget["hidden"]:
                continue
            try:
                data[widget["id"]] = self._widget_data(widget["kind"], widget["config"])
            except Exception:  # noqa: BLE001 - one broken widget must not break the dashboard
                log.exception("Widget %s failed", widget["kind"])
                data[widget["id"]] = {"error": "This widget could not be loaded."}
        return {**layout, "data": data, "layouts": self._widgets.layouts()}

    def _widget_data(self, kind: str, config: dict) -> Any:
        today = date.today()
        iso = today.isoformat()
        count = config.get("count", 5)
        if kind in ("welcome", "clock"):
            return {}
        if kind == "theme":
            t = self.themes()
            current = next((x for x in t["themes"] if x["id"] == t["global"]), None)
            return {"name": current["name"] if current else t["global"], "mode": t["mode"],
                    "own": sum(1 for a in t["apps"] if not a["follows"] and a["reason"] != "app-default")}
        if kind == "tempest-apps":
            return self.apps()
        if kind == "shortcuts":
            items = self._shortcuts.list("applications")
            return [s for s in items if s["pinned"]] if config["only"] == "pinned" else items
        if kind == "activity":
            merged = []
            for app, shared in self.activity().items():
                merged += [{**item, "app": app} for item in shared["items"]] if shared.get("shared") else []
            return sorted(merged, key=lambda i: i["at"], reverse=True)[:count]
        if kind in ("today", "priorities", "reminders", "week"):
            state = self._planner.state()
            open_tasks = [t for t in state["tasks"] if not t["done"] and not t["parent_id"]]
            if kind == "today":
                due = [t for t in open_tasks if t["due_date"] == iso or (config["overdue"] and t["due_date"] and t["due_date"] < iso)]
                done = sum(1 for t in state["tasks"] if t["done"] and (t["done_at"] or "")[:10] == iso and not t["parent_id"])
                return {"tasks": due, "done_today": done}
            if kind == "priorities":
                return [t for t in open_tasks if t["priority"] >= config["level"]][:count]
            if kind == "reminders":
                return [r for r in state["reminders"] if not r["done"]][:count]
            start = today - timedelta(days=(today.weekday() + (1 if self._settings.get("week_start") == "sunday" else 0)) % 7)
            last = start + timedelta(days=6)
            events = self._planner.occurrences(start.isoformat(), last.isoformat())
            return {"start": start.isoformat(), "days": [
                {"day": (start + timedelta(days=i)).isoformat(),
                 "events": [e for e in events if e["start"][:10] <= (start + timedelta(days=i)).isoformat() <= e["end"][:10]],
                 "tasks": [t for t in open_tasks if t["due_date"] == (start + timedelta(days=i)).isoformat()]} for i in range(7)]}
        if kind == "agenda":
            return self._planner.occurrences(iso, (today + timedelta(days=config["days"] - 1)).isoformat())[:count]
        if kind == "finance":
            f = self._finance.state(None)
            return {k: f[k] for k in ("month", "income", "expense", "net", "budgets", "budget_total", "goals")}
        if kind == "learning":
            state = self._learning.state()
            return {"totals": state["totals"], "subjects": [{"id": s["id"], "name": s["name"], "progress": s["progress"], "minutes_week": s["minutes_week"]}
                                                            for s in state["subjects"] if s["status"] == "active"][:4]}
        if kind == "reading":
            state = self.reading()
            return {"goal": state["goal"], "stats": state["stats"], "year": state["year"],
                    "books": [b for b in state["books"] if b["status"] == "reading"][:3]}
        if kind == "continue-reading":
            shared = self._shared("tempestread")
            return {"items": shared["items"][:count], "enabled": shared["enabled"], "installed": shared["installed"],
                    "shared": shared.get("shared", False)}
        if kind == "games":
            state = self._games.state()
            playing = [g for g in state["games"] if g["status"] == "playing"]
            return {"stats": state["stats"], "playing": sorted(playing, key=lambda g: g["updated_at"], reverse=True)[:3]}
        if kind == "media":
            apps = ["tempestplayer", "tempestwatch", "tempestdl"] if config["source"] == "all" else [config["source"]]
            shared = self.activity(apps)
            items = sorted(({**i, "app": a} for a, s in shared.items() if s.get("shared") for i in s["items"]), key=lambda i: i["at"], reverse=True)
            return {"items": items[:count], "apps": {a: {k: s[k] for k in ("enabled", "installed", "shared")} for a, s in shared.items()},
                    "shortcuts": len(self._shortcuts.list("media"))}
        if kind == "vrchat-projects":
            state = self._vrchat.state()
            return {"vcc": state["vcc"], "requirement": state["requirement"], "total": len(state["projects"]),
                    "projects": [{k: p[k] for k in ("path", "name", "kind", "unity", "unity_ok", "editor", "last_opened", "open")}
                                 for p in state["projects"] if p["exists"]][:count]}
        if kind == "editing":
            shared = self.activity(["tempestedit"])["tempestedit"]
            return {"items": shared["items"][:count], "enabled": shared["enabled"], "installed": shared["installed"],
                    "shared": shared.get("shared", False), "shortcuts": len(self._shortcuts.list("editing"))}
        raise AppError("Unknown widget")

    def widget_add(self, kind: str) -> dict[str, Any]:
        self._widgets.layout(self._modules.enabled_ids())   # default widgets first, then the new one after them
        self._widgets.add(kind)
        return self.dashboard()

    def widget_remove(self, widget: str) -> dict[str, Any]:
        self._widgets.remove(widget)
        return self.dashboard()

    def widget_update(self, widget: str, size: str | None = None, hidden: bool | None = None, config: dict | None = None) -> dict[str, Any]:
        self._widgets.update(widget, size, hidden, config)
        return self.dashboard()

    def widget_order(self, widgets: list) -> dict[str, Any]:
        self._widgets.order(widgets)
        return self.dashboard()

    def layout_save(self, name: str) -> dict[str, Any]:
        self._widgets.save_layout(name)
        return self.dashboard()

    def layout_apply(self, layout: str) -> dict[str, Any]:
        self._widgets.apply_layout(layout)
        return self.dashboard()

    def layout_delete(self, layout: str) -> dict[str, Any]:
        self._widgets.delete_layout(layout)
        return self.dashboard()

    # games ---------------------------------------------------------------------------------------------
    def games(self) -> dict[str, Any]:
        return self._games.state()

    def game_save(self, game: dict) -> dict[str, Any]:
        saved = self._games.records.save(game)
        return {"saved": saved, **self._games.state()}

    def game_delete(self, game: str) -> dict[str, Any]:
        self._pictures.remove(self._games.records.delete(game)["cover"])
        return self._games.state()

    def game_cover(self, game: str, remove: bool = False) -> dict[str, Any]:
        self._cover(self._games.records, game, bool(remove))
        return self._games.state()

    def game_time(self, game: str, minutes: int) -> dict[str, Any]:
        self._games.add_time(game, minutes)
        return self._games.state()

    def game_program(self, game: str, remove: bool = False) -> dict[str, Any]:
        chosen = None if remove else self._pick("program")
        if chosen or remove:
            self._games.set_program(game, chosen)
        return self._games.state()

    def games_find(self) -> dict[str, Any]:
        """Searches Steam, Epic Games, Riot Games, HoYoPlay and GOG on this computer."""
        return {**self._games.find_installed(self._pictures), **self._games.state()}

    def games_add_found(self, keys: list) -> dict[str, Any]:
        added = self._games.add_found(keys, self._pictures)
        return {"added": added, **self._games.state()}

    def game_launch(self, game: str, trust: bool = False) -> dict[str, Any]:
        answer = self._games.launch(game, bool(trust), self._launcher)
        return {**answer, **self._games.state()}

    # reading -------------------------------------------------------------------------------------------
    def reading(self) -> dict[str, Any]:
        state = self._reading.state(self._settings.get("reading_goal"))
        state["tempestread"] = self._shared("tempestread")
        return state

    def book_save(self, book: dict) -> dict[str, Any]:
        saved = self._reading.records.save(book)
        return {"saved": saved, **self.reading()}

    def book_delete(self, book: str) -> dict[str, Any]:
        self._pictures.remove(self._reading.records.delete(book)["cover"])
        return self.reading()

    def book_cover(self, book: str, remove: bool = False) -> dict[str, Any]:
        self._cover(self._reading.records, book, bool(remove))
        return self.reading()

    def book_progress(self, book: str, page: int) -> dict[str, Any]:
        self._reading.progress(book, page)
        return self.reading()

    # learning -----------------------------------------------------------------------------------------
    def learning(self) -> dict[str, Any]:
        return self._learning.state()

    def subject_save(self, subject: dict) -> dict[str, Any]:
        saved = self._learning.subjects.save(subject)
        return {"saved": saved, **self._learning.state()}

    def subject_delete(self, subject: str) -> dict[str, Any]:
        self._learning.delete_subject(subject)
        return self._learning.state()

    def course_save(self, course: dict) -> dict[str, Any]:
        self._learning.courses.save(course)
        return self._learning.state()

    def course_delete(self, course: str) -> dict[str, Any]:
        self._learning.courses.delete(course)
        return self._learning.state()

    def course_step(self, course: str, by: int) -> dict[str, Any]:
        self._learning.step(course, by)
        return self._learning.state()

    def study_save(self, entry: dict) -> dict[str, Any]:
        self._learning.entries.save(entry)
        return self._learning.state()

    def study_delete(self, entry: str) -> dict[str, Any]:
        self._learning.entries.delete(entry)
        return self._learning.state()

    def milestone_done(self, entry: str, done: bool) -> dict[str, Any]:
        self._learning.milestone(entry, bool(done))
        return self._learning.state()

    # finance ----------------------------------------------------------------------------------------
    def finance(self, month: str | None = None) -> dict[str, Any]:
        return self._finance.state(month)

    def money_save(self, entry: dict, month: str | None = None) -> dict[str, Any]:
        self._finance.transactions.save(entry)
        return self._finance.state(month)

    def money_delete(self, entry: str, month: str | None = None) -> dict[str, Any]:
        self._finance.transactions.delete(entry)
        return self._finance.state(month)

    def repeating_save(self, entry: dict, month: str | None = None) -> dict[str, Any]:
        self._finance.recurring.save(entry)
        return self._finance.state(month)

    def repeating_delete(self, entry: str, month: str | None = None) -> dict[str, Any]:
        """Stops a repeating payment. What it already entered stays."""
        self._finance.recurring.delete(entry)
        return self._finance.state(month)

    def budget_save(self, budget: dict, month: str | None = None) -> dict[str, Any]:
        self._finance.budgets.save(budget)
        return self._finance.state(month)

    def budget_delete(self, budget: str, month: str | None = None) -> dict[str, Any]:
        self._finance.budgets.delete(budget)
        return self._finance.state(month)

    def goal_save(self, goal: dict, month: str | None = None) -> dict[str, Any]:
        self._finance.goals.save(goal)
        return self._finance.state(month)

    def goal_delete(self, goal: str, month: str | None = None) -> dict[str, Any]:
        self._finance.goals.delete(goal)
        return self._finance.state(month)

    def goal_add(self, goal: str, amount: Any, take: bool = False, month: str | None = None) -> dict[str, Any]:
        self._finance.goal_add(goal, amount, bool(take))
        return self._finance.state(month)

    def finance_import(self, month: str | None = None) -> dict[str, Any]:
        chosen = self._pick("csv")
        result = self._finance.import_csv(chosen) if chosen else None
        return {"imported": result, **self._finance.state(month)}

    def finance_export(self) -> dict[str, Any] | None:
        target = self._save_as("tempesthome-finance.csv")
        if not target:
            return None
        return {"file": target, "count": self._finance.export_csv(target)}

    # shortcuts (applications, media, editing) -----------------------------------------------------------
    def shortcuts(self, module: str) -> list[dict]:
        return self._shortcuts.list(module)

    def shortcut_add(self, module: str, kind: str, target: str | None = None, title: str = "", category: str = "") -> list[dict]:
        if kind in ("program", "file", "folder"):
            target = (self._choose_folder() if self._choose_folder else None) if kind == "folder" else \
                self._pick("media" if module == "media" and kind == "file" else kind)
            if not target:
                return self._shortcuts.list(module)
        self._shortcuts.add({"module": module, "kind": kind, "target": target, "title": title, "category": category})
        return self._shortcuts.list(module)

    def shortcut_save(self, shortcut: dict) -> list[dict]:
        saved = self._shortcuts.records.save(shortcut)
        return self._shortcuts.list(saved["module"])

    def shortcut_move(self, shortcut: str, step: int) -> list[dict]:
        self._shortcuts.move(shortcut, step)
        return self._shortcuts.list(self._shortcuts.records.raw(shortcut)["module"])

    def shortcut_delete(self, shortcut: str) -> list[dict]:
        return self._shortcuts.list(self._shortcuts.records.delete(shortcut)["module"])

    def shortcut_open(self, shortcut: str, trust: bool = False) -> dict[str, Any]:
        item = self._shortcuts.records.raw(shortcut)
        helper = {"media": "tempestplayer", "editing": "tempestedit"}.get(item["module"])
        program = None
        if helper and item["kind"] == "file":
            found = next((a for a in self._apps.status() if a["id"] == helper and a["installed"]), None)
            program = Path(found["path"]) if found else None
        answer = self._shortcuts.open(shortcut, bool(trust), self._launcher, program)
        return {**answer, "list": self._shortcuts.list(item["module"])}

    def open_link(self, url: str) -> None:
        """Opens a saved web address (course, resource) in the user's browser."""
        self._launcher.open("link", url)

    # VRChat projects --------------------------------------------------------------------------------
    def vrchat(self) -> dict[str, Any]:
        return {**self._vrchat.state(), "tool": self._vrcget.status()}

    def vrchat_open(self, path: str) -> dict[str, Any]:
        """Opens a project of the Creator Companion's list in its own Unity version."""
        self._launcher.run(self._vrchat.open_command(path), None)
        return self.vrchat()

    def vrchat_folder(self, path: str) -> None:
        self._launcher.open("folder", self._vrchat.find(path)["path"])

    def vrchat_packages(self, path: str) -> dict[str, Any]:
        """A project's packages, read from its files. `updates` only after vrchat_outdated."""
        return {**self._vrchat.packages(path), "tool": self._vrcget.status()}

    def vrchat_outdated(self, path: str) -> dict[str, Any]:
        """Asks vrc-get which packages have newer versions. vrc-get first refreshes the package lists online."""
        project = self._vrchat.find(path)
        out = self._vrcget.call(["outdated", "--json-format", "1", "-p", project["path"]], change=False)
        try:
            items = json.loads(out)
        except ValueError as problem:
            raise AppError("vrc-get gave an answer TempestHome does not understand. Is it up to date?") from problem
        updates = {i["package_name"]: i["newer_version"] for i in items if isinstance(i, dict)
                   and isinstance(i.get("package_name"), str) and isinstance(i.get("newer_version"), str)} if isinstance(items, list) else {}
        return {**self.vrchat_packages(path), "updates": updates}

    def vrchat_catalog(self) -> list[dict]:
        return self._vrchat.catalog()

    def vrchat_install(self, path: str, package: str) -> dict[str, Any]:
        """Adds a package in its newest version that fits the project; vrc-get adds what it needs too."""
        project = self._vrchat.change_target(path)
        self._vrcget.call(["install", "-y", "-p", project["path"], self._vrchat.package_name(package)])
        return self.vrchat_packages(path)

    def vrchat_upgrade(self, path: str, package: str | None = None) -> dict[str, Any]:
        """Updates one package, or all of them when none is named."""
        project = self._vrchat.change_target(path)
        named = [self._vrchat.package_name(package)] if package else []
        self._vrcget.call(["upgrade", "-y", "-p", project["path"], *named])
        return self.vrchat_packages(path)

    def vrchat_remove(self, path: str, package: str) -> dict[str, Any]:
        """Removes a package the project asks for. vrc-get would also remove one others need, so Home checks first."""
        project = self._vrchat.change_target(path)
        name = self._vrchat.package_name(package)
        current = next((p for p in self._vrchat.packages(path)["packages"] if p["name"] == name), None)
        if current is None:
            raise AppError("This package is not in the project")
        if current["needed_by"]:
            names = {p["name"]: p["display"] for p in self._vrchat.packages(path)["packages"]}
            raise AppError(f"{current['display']} is needed by {', '.join(names.get(n, n) for n in current['needed_by'])}. Remove those first.")
        if not current["direct"]:
            raise AppError(f"{current['display']} was added because another package needed it, and goes away with it.")
        self._vrcget.call(["remove", "-y", "-p", project["path"], name])
        return self.vrchat_packages(path)

    def vrchat_repos(self) -> list[dict]:
        return [{k: r[k] for k in ("id", "name", "url", "kind")} | {"packages": len(r["packages"])} for r in self._vrchat.repos()]

    def vrchat_repo_add(self, url: str) -> list[dict]:
        url = url.strip() if isinstance(url, str) else ""
        if not url.lower().startswith("https://") or any(c.isspace() for c in url) or len(url) > 2000:
            raise AppError("A package list's address starts with https://")
        if any(r["url"].rstrip("/").lower() == url.rstrip("/").lower() for r in self._vrchat.repos()):
            raise AppError("This package list is already added")
        self._vrcget.call(["repo", "add", url])
        return self.vrchat_repos()

    def vrchat_repo_remove(self, repo: str) -> list[dict]:
        found = next((r for r in self._vrchat.repos() if r["kind"] == "user" and r["id"] == repo), None)
        if found is None:
            raise AppError("Only package lists you added can be removed")
        self._vrcget.call(["repo", "remove", "--url", found["url"]])
        return self.vrchat_repos()

    def vrcget_check(self) -> dict[str, Any]:
        """Looks on GitHub for the newest vrc-get."""
        return self._vrcget.check()

    def vrcget_download(self) -> dict[str, Any]:
        return self._vrcget.download()

    def vrcget_remove(self) -> dict[str, Any]:
        return self._vrcget.remove()

    # what other Tempest apps share ---------------------------------------------------------------------
    def _shared(self, app: str) -> dict[str, Any]:
        installed = next((a["installed"] for a in self._apps.status() if a["id"] == app), False)
        if not self._settings.get(f"share_{app}"):
            return {"app": app, "enabled": False, "installed": installed, "shared": False, "items": [], "releases": []}
        return {"app": app, "enabled": True, "installed": installed,
                **activity.read(self._themes.store.root / "activity", app)}

    def activity(self, apps: list | None = None) -> dict[str, Any]:
        wanted = apps if isinstance(apps, list) else list(activity.APPS)
        return {app: self._shared(app) for app in wanted if app in activity.APPS}

    def calendar_releases(self, first: str, last: str) -> dict[str, Any]:
        """Releases other Tempest apps shared (TempestTrack), between two days. Read only when both the
        integration and the calendar switch are on."""
        watch = self._shared("tempestwatch") if self._settings.get("calendar_releases") else {"enabled": False, "shared": False, "releases": []}
        items = [r for r in watch["releases"] if str(first) <= r["day"] <= str(last)]
        items.sort(key=lambda r: (r["day"], r["time"] or "", r["title"]))
        return {"integration": bool(self._settings.get("share_tempestwatch")), "shared": watch["shared"], "items": items}

    def activity_open(self, app: str, path: str) -> None:
        """Opens a file another Tempest app listed, with that app. Only paths from its own list are accepted."""
        shared = self._shared(app)
        if not shared["shared"] or not any(i["path"] == path for i in shared["items"] if i["path"]):
            raise AppError("This entry is not in the app's list any more")
        found = next((a for a in self._apps.status() if a["id"] == app and a["installed"]), None)
        kind = "folder" if Path(path).is_dir() else "file"
        self._launcher.open(kind, path, with_program=Path(found["path"]) if found and kind == "file" else None)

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
        chosen = self._choose_file("app")
        if not chosen:
            return self.apps()
        self._apps.locate(app, chosen)
        self._sync_start_menu()
        return self.apps()

    def app_forget(self, app: str) -> list[dict]:
        out = self._apps.forget(app)
        self._sync_start_menu()
        return out

    def app_uninstall(self, app: str) -> list[dict]:
        status = next((a for a in self._apps.status() if a["id"] == app), None)
        if status is None or not status["managed"]:
            raise AppError("Only apps installed by TempestHome can be removed here.")
        self._installer.uninstall(app, Path(status["path"]))
        self._apps.forget(app)
        self._sync_start_menu()
        return self.apps()

    # themes ----------------------------------------------------------------------------------------
    def themes(self) -> dict:
        installed = {a["id"]: a["installed"] for a in self._apps.status()}
        return self._themes.state(installed, self._settings.get("imported_themes"))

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

    def theme_apply(self, theme: str, target: str, app: str | None = None) -> dict:
        self._themes.apply(theme, target, app)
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
        known = [t for t in self._settings.get("imported_themes") if t != imported["id"]]
        self._settings.set("imported_themes", [imported["id"], *known][:500])
        return {"imported": imported, **self.themes()}

    def theme_export(self, theme: str) -> str | None:
        if self._save_file is None:
            raise AppError("Saving files is not possible here")
        target = self._save_file(f"{theme}.tempest-theme")
        if not target:
            return None
        self._themes.export_file(theme, target)
        return target

    # Theme Creator ----------------------------------------------------------------------------------
    def theme_creator(self) -> dict[str, Any]:
        return {**self._themes.creator(), "palettes": self._palettes.list()}

    def theme_from_stitch(self) -> dict[str, Any] | None:
        """A theme to start from, read from a design exported from Google Stitch. Saves nothing."""
        if self._choose_file is None:
            raise AppError("Choosing files is not possible here")
        chosen = self._choose_file("stitch")
        if not chosen:
            return None
        return stitch.read(chosen, self._themes.creator()["fonts"])

    def theme_check(self, theme: dict) -> dict[str, Any]:
        return self._themes.check(theme)

    def theme_save(self, theme: dict, motif_from: str | None = None, motif_svg: str | None = None, copy: bool = False) -> dict[str, Any]:
        saved = self._themes.save(theme, motif_from, motif_svg, bool(copy))
        self._theme_stamp += 1
        return {"saved": saved, **self.theme_details(saved["id"])}

    def theme_history(self, theme: str) -> list[dict]:
        return self._themes.history(theme)

    def theme_version(self, theme: str, version: str) -> dict[str, Any]:
        return self._themes.version(theme, version)

    def palette_save(self, palette: dict) -> list[dict]:
        self._palettes.save(palette)
        return self._palettes.list()

    def palette_delete(self, palette: str) -> list[dict]:
        self._palettes.delete(palette)
        return self._palettes.list()

    def theme_delete(self, theme: str) -> dict:
        self._themes.delete(theme)
        self._settings.set("imported_themes", [t for t in self._settings.get("imported_themes") if t != theme])
        return self.themes()
