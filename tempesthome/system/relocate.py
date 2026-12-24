"""Moving and updating the TempestHome program itself.

A running program cannot move its own folder, so it happens in two halves:
  1. The running copy copies its files to <chosen folder>\\TempestHome, starts that copy with
     --moved-from <old folder> --after <its process id>, and quits.
  2. The new copy waits until the old one has ended, starts as usual, and then removes the old files and
     points shortcuts (desktop, Start menu, taskbar) at itself. Start with Windows follows by itself
     (autostart.repair).
Only the files of the release are copied and removed (PARTS), never anything else in the folder: Home may
have been unpacked straight into a folder such as Downloads. If anything fails, the old copy stays.

An update works the same way, but stays in Home's folder, so shortcuts and Start with Windows keep working:
  1. The running copy unpacks the checked download into <data folder>\\update, starts the new version from
     there with --update-into <its folder> --after <its process id>, and quits.
  2. That copy (which opens no window) waits, sets the old files aside, copies its own in their place, and
     starts TempestHome from its folder again: with --updated-from <update folder>, or with --update-failed
     after putting the old files back if anything went wrong.
  3. The restarted TempestHome removes the update folder.
"""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

from tempesthome import APP_NAME
from tempesthome.core.catalog import HOME
from tempesthome.core.errors import AppError
from tempesthome.services import programs_folder
from tempesthome.services.installer import check_zip
from tempesthome.services.programs_folder import inside, same

log = logging.getLogger(__name__)
EXE = f"{APP_NAME}.exe"
PARTS = (EXE, "_internal", "licenses", "LICENSE", "README.md")     # what tools/build.py puts in the zip
MOVED_FROM = "--moved-from"
AFTER = "--after"
UPDATE_INTO = "--update-into"
UPDATED_FROM = "--updated-from"
UPDATE_FAILED = "--update-failed"
_SYNCHRONIZE = 0x00100000

# Points shortcuts whose target is the old program at the new one. The paths come in environment variables,
# so nothing of them is ever read as PowerShell code.
_SHORTCUTS = r"""
$shell = New-Object -ComObject WScript.Shell
$old = $env:TEMPESTHOME_OLD_EXE; $new = $env:TEMPESTHOME_NEW_EXE; $changed = 0
foreach ($folder in $env:TEMPESTHOME_LINK_FOLDERS.Split('|')) {
  if (-not $folder -or -not (Test-Path -LiteralPath $folder)) { continue }
  foreach ($file in Get-ChildItem -LiteralPath $folder -Filter *.lnk -Recurse -ErrorAction SilentlyContinue) {
    try {
      $link = $shell.CreateShortcut($file.FullName)
      if ($link.TargetPath -ieq $old) {
        $link.TargetPath = $new
        $link.WorkingDirectory = Split-Path -Parent $new
        if ($link.IconLocation -like "$old*") { $link.IconLocation = $new + $link.IconLocation.Substring($old.Length) }
        $link.Save(); $changed++
      }
    } catch { }
  }
}
Write-Output $changed
"""


def check(folder: Path, home: Path, data_folder: Path, programs: Path, registered=None) -> Path:
    """The folder TempestHome would move to (folder\\TempestHome), or an error saying why not."""
    target = folder / APP_NAME
    if not folder.is_absolute():
        raise AppError("Choose the folder with the folder dialog")
    if same(target, home):
        raise AppError("TempestHome is in this folder already.")
    if inside(folder, home):
        raise AppError("This folder is inside TempestHome's own folder. Choose another one.")
    if inside(folder, data_folder):
        raise AppError("TempestHome keeps its data there. Choose another folder.")
    for name in programs_folder.present(programs):
        if inside(folder, programs / name):
            raise AppError(f"This folder is inside {name}'s own folder. Choose another one.")
    if not folder.is_dir():
        raise AppError("The folder could not be found.")
    programs_folder.not_foreign(folder, registered)
    programs_folder.writable(folder)
    if target.exists():
        raise AppError(f"{target} exists already. Remove or rename it, or choose another folder.")
    return target


def copy(home: Path, target: Path) -> None:
    """Copies the release's files to target, which appears only once the copy is complete."""
    if not (home / EXE).is_file() or not (home / "_internal").is_dir():
        raise AppError("TempestHome's own files were not found, so it cannot be moved.")
    staging = target.with_name(f".staging-{target.name}")
    shutil.rmtree(staging, ignore_errors=True)
    try:
        staging.mkdir(parents=True)
        for part in PARTS:
            source = home / part
            if source.is_dir():
                shutil.copytree(source, staging / part)
            elif source.is_file():
                shutil.copy2(source, staging / part)
        os.replace(staging, target)
    except OSError as problem:
        shutil.rmtree(staging, ignore_errors=True)
        raise AppError(f"TempestHome could not be copied there ({problem.strerror or problem}). Nothing was changed.") from problem


def _launch(folder: Path, *args: str) -> None:
    """Starts TempestHome from folder, as a process of its own that outlives this one."""
    flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    subprocess.Popen([str(folder / EXE), *args, AFTER, str(os.getpid())], cwd=str(folder),  # noqa: S603 - our own program
                     close_fds=True, creationflags=flags, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


def start(target: Path, home: Path) -> None:
    """Starts the moved copy, which takes over once this one has ended."""
    _launch(target, MOVED_FROM, str(home))


# updating --------------------------------------------------------------------------------------------------
def unpack(file: Path, staging: Path) -> Path:
    """Unpacks a downloaded (and checked) release into staging. Returns the folder of the new TempestHome.exe."""
    shutil.rmtree(staging, ignore_errors=True)
    try:
        with zipfile.ZipFile(file) as archive:
            check_zip(archive, HOME)
            staging.mkdir(parents=True)
            archive.extractall(staging)
    except zipfile.BadZipFile as problem:
        shutil.rmtree(staging, ignore_errors=True)
        raise AppError("The download of TempestHome is damaged and was not installed.") from problem
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return staging / APP_NAME


def start_update(new: Path, home: Path) -> None:
    """Starts the new version from where it was unpacked; it puts itself into home once this copy has ended."""
    _launch(new, UPDATE_INTO, str(home))


def _patiently(work, tries: int) -> None:
    """Runs work, trying again for a while when a file is still in use (the old copy letting go, a virus scanner)."""
    for attempt in range(tries):
        try:
            work()
            return
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.5)


def _remove(path: Path) -> None:
    if path.is_dir():
        shutil.rmtree(path)
    elif path.exists():
        path.unlink()


def replace(new: Path, home: Path, tries: int = 20) -> None:
    """Puts the release in new into home in place of the old one, all or nothing. Only PARTS are touched."""
    for part in PARTS:                       # a replacement cut off earlier: give the old files back first
        aside = home / f".old-{part}"
        if aside.exists() and not (home / part).exists():
            os.replace(aside, home / part)
        elif aside.exists():
            _remove(aside)
    if not (home / EXE).is_file():
        raise AppError(f"TempestHome was not found in {home}.")
    if not (new / EXE).is_file() or not (new / "_internal").is_dir():
        raise AppError("The new version is incomplete.")
    aside_parts: list[str] = []
    try:
        for part in PARTS:
            if (home / part).exists():
                _patiently(lambda p=part: os.replace(home / p, home / f".old-{p}"), tries)
                aside_parts.append(part)
        for part in PARTS:
            source = new / part
            if source.is_dir():
                shutil.copytree(source, home / part)
            elif source.is_file():
                shutil.copy2(source, home / part)
    except BaseException:
        for part in PARTS:                   # whatever is there now is new: the old files were all set aside
            if part in aside_parts or (new / part).exists():
                try:
                    _remove(home / part)
                except OSError:
                    log.warning("The new %s could not be removed from %s", part, home)
        for part in aside_parts:
            os.replace(home / f".old-{part}", home / part)
        raise
    for part in aside_parts:
        try:
            _remove(home / f".old-{part}")
        except OSError:
            log.warning("The old %s could not be removed from %s", part, home)


def run_update(home: Path) -> None:
    """The unpacked new version's half: put itself into home, then start TempestHome there again."""
    new = Path(sys.executable).parent
    try:
        replace(new, home)
        log.info("Updated %s from %s", home, new)
        result = [UPDATED_FROM, str(new.parent)]
    except Exception:
        log.exception("The update could not be put in place; the old version stays")
        result = [UPDATE_FAILED]
    try:
        _launch(home, *result)
    except OSError:
        log.exception("TempestHome could not be started again after the update")


def remove_update(staging: Path, expected: Path) -> None:
    """Removes the folder the new version was unpacked into, but only the one Home itself uses for that."""
    if not same(staging, expected):
        return
    for _ in range(20):
        shutil.rmtree(staging, ignore_errors=True)
        if not staging.exists():
            return
        time.sleep(0.5)
    log.warning("The update folder %s could not be removed", staging)


def option(args: list[str], name: str) -> str | None:
    """The value after name in the command line, if any."""
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else None


def wait_for(pid: int, seconds: float = 30) -> None:
    """Waits until the process that started this one has ended (it holds the single-instance lock)."""
    if sys.platform != "win32" or pid <= 0:
        return
    kernel = ctypes.windll.kernel32
    handle = kernel.OpenProcess(_SYNCHRONIZE, False, pid)
    if not handle:
        return                                  # ended already
    try:
        kernel.WaitForSingleObject(handle, int(seconds * 1000))
    finally:
        kernel.CloseHandle(handle)


def remove_old(old: Path, home: Path, tries: int = 20) -> bool:
    """Removes the release's files from the old folder, and the folder itself when nothing else is left."""
    if same(old, home) or not (old / EXE).is_file():
        return False
    for attempt in range(tries):
        left = []
        for part in PARTS:
            path = old / part
            try:
                if path.is_dir():
                    shutil.rmtree(path)
                elif path.exists():
                    path.unlink()
            except OSError:
                left.append(part)
        if not left:
            break
        if attempt < tries - 1:
            time.sleep(0.5)                      # the old copy may still be letting go of its files
    else:
        log.warning("The old copy in %s could not be removed completely: %s", old, ", ".join(left))
        return False
    try:
        old.rmdir()
    except OSError:
        pass
    return True


def shortcut_folders() -> list[Path]:
    appdata = os.environ.get("APPDATA")
    found = [Path.home() / "Desktop"]
    if appdata:
        found += [Path(appdata) / "Microsoft" / "Windows" / "Start Menu",
                  Path(appdata) / "Microsoft" / "Internet Explorer" / "Quick Launch"]   # also the taskbar's pins
    return found


def long_path(path: Path) -> Path:
    """The path with every 8.3 short name (C:\\Users\\RUNNER~1) written out, as shortcuts store it.
    Only works while the file exists."""
    if sys.platform != "win32":
        return path
    buffer = ctypes.create_unicode_buffer(32768)
    length = ctypes.windll.kernel32.GetLongPathNameW(str(path), buffer, len(buffer))
    return Path(buffer.value) if 0 < length < len(buffer) else path


def update_shortcuts(old_exe: Path, new_exe: Path, folders: list[Path]) -> int:
    """Points the user's shortcuts to the old program at the new one. Returns how many were changed.
    Called while both programs still exist, so that their full long paths can be compared."""
    if sys.platform != "win32":
        return 0
    old_exe, new_exe = long_path(old_exe), long_path(new_exe)
    env = {**os.environ, "TEMPESTHOME_OLD_EXE": str(old_exe), "TEMPESTHOME_NEW_EXE": str(new_exe),
           "TEMPESTHOME_LINK_FOLDERS": "|".join(str(f) for f in folders)}
    try:
        done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", _SHORTCUTS],
                              env=env, capture_output=True, text=True, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW,
                              check=False)
        return int(done.stdout.strip().splitlines()[-1]) if done.returncode == 0 and done.stdout.strip() else 0
    except (OSError, subprocess.SubprocessError, ValueError):
        log.warning("The shortcuts to TempestHome could not be updated", exc_info=True)
        return 0


def finish(old: Path, home: Path) -> None:
    """The new copy's half: tidy up after the old one."""
    changed = update_shortcuts(old / EXE, home / EXE, shortcut_folders())
    removed = remove_old(old, home)
    log.info("Moved from %s to %s (old files removed: %s, shortcuts updated: %d)", old, home, removed, changed)
