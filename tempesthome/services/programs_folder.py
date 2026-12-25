"""Choosing where TempestHome installs Tempest apps and tools (vrc-get), and moving what is already there.

The choice is kept in folders.json in the data folder, not in the database: it describes this computer,
so restoring a backup made on another one (or before a move) must not change it.

A move only touches the folders TempestHome itself puts there (one per Tempest app, and vrc-get), never
anything else in the old or new folder. It happens in two steps, so a failure leaves everything as it was:
first every folder is renamed where it is (Windows refuses this while the program runs, so a running app
stops the move before anything changed), then each is moved, or copied when the new folder is on another
drive. The old copies are only deleted once every folder has arrived.
"""

from __future__ import annotations

import errno
import json
import logging
import os
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from tempesthome.core.catalog import APPS
from tempesthome.core.errors import AppError
from tempesthome.services.settings import now
from tempesthome.storage.database import Database

log = logging.getLogger(__name__)
FILE = "folders.json"
TOOLS = ("vrc-get",)              # folders of tools TempestHome downloads, beside the apps
_OTHER_DRIVE = 17                 # ERROR_NOT_SAME_DEVICE
UNINSTALL_KEYS = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"


def load(data_folder: Path) -> Path | None:
    """The folder the user chose, or None for the default (also when the file is missing or damaged)."""
    try:
        value = json.loads((data_folder / FILE).read_text(encoding="utf-8")).get("programs")
    except (OSError, ValueError, AttributeError):
        return None
    return Path(value) if isinstance(value, str) and Path(value).is_absolute() else None


def save(data_folder: Path, folder: Path | None) -> None:
    file = data_folder / FILE
    if folder is None:
        file.unlink(missing_ok=True)
        return
    part = file.with_name(FILE + ".part")
    part.write_text(json.dumps({"programs": str(folder)}, indent=2), encoding="utf-8")
    part.replace(file)


def _key(path: Path | str) -> str:
    return os.path.normcase(os.path.abspath(path))


def same(a: Path, b: Path) -> bool:
    return _key(a) == _key(b)


def inside(path: Path | str, root: Path | str) -> bool:
    """True if path is root or lies in it (by name; neither has to exist)."""
    p, r = _key(path), _key(root)
    return p == r or p.startswith(r.rstrip(os.sep) + os.sep)


def _all_names() -> list[str]:
    return [name for a in APPS for name in a.names] + list(TOOLS)


def present(folder: Path) -> list[str]:
    """The folders TempestHome keeps in folder: Tempest apps, then tools."""
    return [name for name in _all_names() if (folder / name).is_dir()]


def recover(folder: Path) -> None:
    """Gives folders of a move that was cut off (the computer went off) their names back."""
    for name in _all_names():
        claimed = folder / f".moving-{name}"
        if claimed.is_dir() and not (folder / name).exists():
            try:
                os.replace(claimed, folder / name)
                log.warning("%s was renamed back after an interrupted move", name)
            except OSError:
                log.warning("%s could not be renamed back after an interrupted move", claimed)


def _containers() -> list[Path]:
    """Folders that hold many programs. Some installers record one of them as their own place; those are ignored."""
    names = ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "SystemRoot")
    found = [Path(os.environ[n]) for n in names if os.environ.get(n)]
    if os.environ.get("LOCALAPPDATA"):
        found.append(Path(os.environ["LOCALAPPDATA"]) / "Programs")
    return found


def installed_programs() -> list[tuple[str, Path]]:
    """(name, folder) of the programs Windows lists as installed, as their installers recorded them."""
    if sys.platform != "win32":
        return []
    import winreg
    containers = _containers()
    found: dict[str, tuple[str, Path]] = {}
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                root = winreg.OpenKey(hive, UNINSTALL_KEYS, 0, winreg.KEY_READ | view)
            except OSError:
                continue
            with root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as sub:
                            name = str(winreg.QueryValueEx(sub, "DisplayName")[0])
                            place = str(winreg.QueryValueEx(sub, "InstallLocation")[0]).strip().strip('"')
                    except OSError:
                        continue
                    if not place or not Path(place).is_absolute():
                        continue
                    folder = Path(place)
                    if folder.parent == folder or any(same(folder, c) for c in containers):
                        continue
                    found[_key(folder)] = (name, folder)
    return list(found.values())


def not_foreign(target: Path, registered: Callable[[], list[tuple[str, Path]]] | None = None) -> None:
    """Refuses a folder that belongs to another program, as Windows lists them, or holds a program of its own."""
    owner = next((name for name, folder in (registered or installed_programs)() if inside(target, folder)), None)
    if owner:
        raise AppError(f"This folder belongs to {owner}. Choose one that no other program uses.")
    try:
        program = next((f.name for f in target.glob("*.exe") if f.is_file()), None)
    except OSError:
        program = None
    if program:
        raise AppError(f"This folder holds a program of its own ({program}). Choose an empty folder or one meant for programs.")


def writable(target: Path) -> None:
    try:
        with tempfile.TemporaryFile(dir=target):
            pass
    except OSError as problem:
        raise AppError("TempestHome may not write to this folder. Choose one in your own user folder or on another drive.") from problem


def check(target: Path, current: Path, data_folder: Path, home_folder: Path | None, default: bool = False,
          registered: Callable[[], list[tuple[str, Path]]] | None = None) -> None:
    """Refuses a folder the apps cannot or should not go to. The default folder is created if needed."""
    if not target.is_absolute():
        raise AppError("Choose the folder with the folder dialog")
    if same(target, current):
        raise AppError("The Tempest apps are installed in this folder already.")
    for name in present(current):
        if inside(target, current / name):
            raise AppError(f"This folder is inside {name}'s own folder. Choose another one.")
    if inside(target, data_folder) or inside(data_folder, target):
        raise AppError("TempestHome keeps its data there. Choose another folder.")
    if home_folder is not None and inside(target, home_folder):
        raise AppError("This folder is inside TempestHome's own folder, which its updates replace. Choose another one.")
    if default:
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as problem:
            raise AppError(f"The folder {target} could not be created.") from problem
    elif not target.is_dir():
        raise AppError("The folder could not be found.")
    if not default:
        not_foreign(target, registered)
    writable(target)
    for name in present(current):
        if (target / name).exists():
            raise AppError(f"{target / name} exists already. Remove or rename it, or choose another folder.")


def _other_drive(problem: OSError) -> bool:
    return getattr(problem, "winerror", None) == _OTHER_DRIVE or problem.errno == errno.EXDEV


def move(current: Path, target: Path, names: list[str],
         rename: Callable[[Path, Path], None] = os.replace) -> None:
    """Moves the folders `names` from current to target, all or nothing (see the module's description)."""
    target.mkdir(parents=True, exist_ok=True)
    for name in names:
        if (target / name).exists():
            raise AppError(f"{target / name} exists already. Remove or rename it, or choose another folder.")
    claimed: list[str] = []
    try:
        for name in names:
            try:
                rename(current / name, current / f".moving-{name}")
            except PermissionError as problem:
                raise AppError(f"Please close {name} first, then try again.") from problem
            claimed.append(name)
    except BaseException:
        for name in reversed(claimed):
            rename(current / f".moving-{name}", current / name)
        raise

    done: list[tuple[str, bool]] = []      # (name, moved by renaming); the others were copied
    try:
        for name in names:
            source = current / f".moving-{name}"
            try:
                rename(source, target / name)
                done.append((name, True))
                continue
            except OSError as problem:
                if not _other_drive(problem):
                    raise
            staging = target / f".staging-{name}"
            shutil.rmtree(staging, ignore_errors=True)
            shutil.copytree(source, staging)
            rename(staging, target / name)
            done.append((name, False))
    except BaseException as problem:
        log.warning("Moving the Tempest apps to %s failed, putting them back: %s", target, problem)
        for name in names:
            shutil.rmtree(target / f".staging-{name}", ignore_errors=True)
        for name, renamed in reversed(done):
            if renamed:
                rename(target / name, current / f".moving-{name}")
            else:
                shutil.rmtree(target / name, ignore_errors=True)
        for name in names:
            rename(current / f".moving-{name}", current / name)
        if isinstance(problem, AppError):
            raise
        if isinstance(problem, OSError):
            reason = problem.strerror or str(problem)
            raise AppError(f"The apps could not be moved ({reason}). Nothing was changed.") from problem
        raise

    for name, renamed in done:
        if not renamed:
            shutil.rmtree(current / f".moving-{name}", ignore_errors=True)
            if (current / f".moving-{name}").exists():
                log.warning("The old copy of %s could not be removed completely from %s", name, current)
    try:
        current.rmdir()                      # only when nothing else is left in it
    except OSError:
        pass


def update_program(db: Database, old: Path, new: Path) -> None:
    """Points shortcuts to a program that is gone at the one that took its place (an app with a new name)."""
    for row in db.rows("SELECT id, target FROM shortcuts WHERE kind != 'link'"):
        if same(Path(row["target"]), old):
            db.run("UPDATE shortcuts SET target = ?, updated_at = ? WHERE id = ?", str(new), now(), row["id"])


def update_paths(db: Database, current: Path, target: Path, names: list[str]) -> None:
    """Points recorded installs and shortcuts into the moved folders at their new place."""
    def moved(path: str) -> str | None:
        for name in names:
            if inside(path, current / name):
                rest = os.path.relpath(path, current / name)
                return str(target / name) if rest == "." else str(target / name / rest)
        return None
    stamp = now()
    with db.transaction():
        for row in db.rows("SELECT app_id, path FROM installs"):
            new = moved(row["path"])
            if new:
                db.run("UPDATE installs SET path = ?, updated_at = ? WHERE app_id = ?", new, stamp, row["app_id"])
        for row in db.rows("SELECT id, target FROM shortcuts WHERE kind != 'link'"):
            new = moved(row["target"])
            if new:
                db.run("UPDATE shortcuts SET target = ?, updated_at = ? WHERE id = ?", new, stamp, row["id"])
