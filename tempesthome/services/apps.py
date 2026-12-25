"""Finding and starting installed Tempest apps.

Only programs of the catalog are ever started, and only from a path TempestHome found or the user
chose and that has the expected file name. The interface never passes a path to start.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path

from tempesthome.core.catalog import APPS, BY_ID, TempestApp
from tempesthome.core.errors import AppError
from tempesthome.core.paths import default_programs_dir, programs_dir
from tempesthome.services.settings import now
from tempesthome.storage.database import Database

log = logging.getLogger(__name__)
UNINSTALL_KEYS = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def _registry_locations(app: TempestApp) -> list[Path]:
    """Install folders that installers (for example TempestEdit's setup) recorded in Windows."""
    if sys.platform != "win32":
        return []
    import winreg
    found: list[Path] = []
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (0, winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                root = winreg.OpenKey(hive, UNINSTALL_KEYS, 0, winreg.KEY_READ | view)
            except OSError:
                continue
            with root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as sub:
                            name = str(winreg.QueryValueEx(sub, "DisplayName")[0])
                            if not name.lower().startswith(tuple(n.lower() for n in app.names)):
                                continue
                            try:
                                found.append(Path(str(winreg.QueryValueEx(sub, "InstallLocation")[0])))
                            except OSError:
                                icon = str(winreg.QueryValueEx(sub, "DisplayIcon")[0]).split(",")[0].strip('"')
                                found.append(Path(icon).parent)
                    except OSError:
                        continue
    return found


class Apps:
    def __init__(self, db: Database) -> None:
        self._db = db

    # where --------------------------------------------------------------------------
    def _stored(self, app_id: str) -> dict | None:
        return self._db.row("SELECT * FROM installs WHERE app_id = ?", app_id)

    def find(self, app: TempestApp) -> tuple[Path | None, str | None, str | None]:
        """(program, version, how it was found). Recorded installs first, then usual places."""
        row = self._stored(app.id)
        if row and Path(row["path"]).is_file():
            return Path(row["path"]), row["version"], row["source"]
        registered = _registry_locations(app)
        roots = [programs_dir(), default_programs_dir()]
        local = os.environ.get("LOCALAPPDATA")
        if local:
            roots.append(Path(local) / "Programs")
        roots += [Path(base) for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")) if base]
        candidates = []
        for name in app.names:                 # a copy with the present name wins over one with an earlier name
            candidates += [root / name / f"{name}.exe" for root in roots[:2]]
            candidates += [folder / f"{name}.exe" for folder in registered]
            candidates += [root / name / f"{name}.exe" for root in roots[2:]]
        for exe in candidates:
            if exe.is_file():
                return exe, None, "detected"
        return None, None, None

    def status(self) -> list[dict]:
        out = []
        for app in APPS:
            exe, version, how = self.find(app)
            row = self._stored(app.id)
            out.append({"id": app.id, "name": app.name, "description": app.description, "icon": app.icon,
                        "installed": exe is not None, "path": str(exe) if exe else None,
                        "version": version, "how": how,
                        "managed": bool(row and row["source"] == "installed" and exe is not None)})
        return out

    def installed(self) -> list[dict]:
        return [a for a in self.status() if a["installed"]]

    # the user points at a program -------------------------------------------------------
    def locate(self, app_id: str, file: str) -> list[dict]:
        app = self._app(app_id)
        exe = Path(file)
        if not app.is_exe(exe.name) or not exe.is_file():
            raise AppError(f"Please choose {app.exe}.")
        self.record(app.id, exe, None, "located")
        return self.status()

    def record(self, app_id: str, exe: Path, version: str | None, source: str) -> None:
        stamp = now()
        self._db.run("INSERT INTO installs (app_id, path, version, source, installed_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT (app_id) DO UPDATE SET path = excluded.path, version = excluded.version, "
                     "source = excluded.source, updated_at = excluded.updated_at",
                     app_id, str(exe), version, source, stamp, stamp)

    def forget(self, app_id: str) -> list[dict]:
        self._db.run("DELETE FROM installs WHERE app_id = ?", self._app(app_id).id)
        return self.status()

    # start -----------------------------------------------------------------------------------
    def launch(self, app_id: str) -> None:
        app = self._app(app_id)
        exe, _, _ = self.find(app)
        if exe is None:
            raise AppError(f"{app.name} is not installed.")
        if not app.is_exe(exe.name):
            raise AppError(f"{app.name} could not be started.")
        flags = 0
        if sys.platform == "win32":
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        try:
            subprocess.Popen([str(exe)], cwd=str(exe.parent), close_fds=True, creationflags=flags,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as problem:
            log.warning("Starting %s failed: %s", app.name, problem)
            raise AppError(f"{app.name} could not be started.") from problem

    @staticmethod
    def _app(app_id: str) -> TempestApp:
        app = BY_ID.get(app_id) if isinstance(app_id, str) else None
        if app is None:
            raise AppError("Unknown Tempest app")
        return app
