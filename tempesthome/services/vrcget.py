"""vrc-get, the open-source command-line tool (MPL-2.0, github.com/vrc-get/vrc-get) that changes the
VRChat packages of a project. TempestHome does not build package handling again; it asks vrc-get.

The tool is not shipped with TempestHome. The user downloads it from the VRChat Projects page: the
Windows exe of vrc-get's newest stable release on GitHub, checked against the size and SHA-256 GitHub
publishes (see services/installer.py), stored as %LOCALAPPDATA%\\Programs\\Tempest\\vrc-get\\vrc-get.exe.
A vrc-get the user installed themselves (winget, PATH) is used instead and never offered for download.
GitHub is only contacted when the user asks for it.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from tempesthome.core.errors import AppError
from tempesthome.core.paths import programs_dir
from tempesthome.services.installer import API, CACHE_SECONDS, Installer, Release

REPO = "vrc-get/vrc-get"    # it moved from anatawa12/vrc-get; GitHub redirects the old name
ASSET = "x86_64-pc-windows-msvc-vrc-get.exe"
TAG = re.compile(r"^v(\d+\.\d+\.\d+)$")         # the command-line tool; ALCOM, its app, is released as gui-v...
VERSION = re.compile(r"^vrc-get (\d+\.\d+\.\d+\S*)", re.M)
TIMEOUT = 600
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Programs that change the same projects and package lists. While one is open, Home changes nothing.
BLOCKERS = {"creatorcompanion.exe": "the VRChat Creator Companion", "alcom.exe": "ALCOM"}


def _key(version: str) -> tuple[int, ...]:
    return tuple(int(x) for x in re.findall(r"\d+", version)[:3])


def _run_default(args: list[str], timeout: int) -> tuple[int, str, str]:
    done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout,  # noqa: S603
                          stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    return done.returncode, done.stdout, done.stderr


def _running_default() -> set[str]:
    """Names of the running programs, lower case. Empty when it cannot be found out."""
    if sys.platform != "win32":
        return set()
    try:
        done = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="replace",  # noqa: S607
                              timeout=15, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return set()
    return {line.split('","')[0].strip('"').lower() for line in done.stdout.splitlines() if line.startswith('"')}


def problem_of(out: str, err: str) -> str:
    """What vrc-get said went wrong: its last line that is not a warning."""
    lines = [line.strip() for line in (err + "\n" + out).splitlines() if line.strip() and not line.startswith("w:")]
    return lines[-1][:300] if lines else "vrc-get stopped without saying why."


class VrcGet:
    def __init__(self, installer: Installer, run: Callable[[list[str], int], tuple[int, str, str]] = _run_default,
                 running: Callable[[], set[str]] = _running_default, which: Callable[[str], str | None] = shutil.which) -> None:
        self._installer = installer
        self._run = run
        self._running = running
        self._which = which
        self._latest: tuple[float, Release | None] | None = None
        self._busy = threading.Lock()
        self._versions: dict[tuple[str, float], str | None] = {}

    # where it is -----------------------------------------------------------------------------------------
    @staticmethod
    def own_exe() -> Path:
        return programs_dir() / "vrc-get" / "vrc-get.exe"

    @contextmanager
    def hold(self) -> Iterator[None]:
        """No downloading, removing or changing with vrc-get while its folder is being moved."""
        if not self._busy.acquire(blocking=False):
            raise AppError("vrc-get is busy. Try again when it is done.")
        try:
            yield
        finally:
            self._busy.release()

    def exe(self) -> Path | None:
        """Home's own copy first, then one the user installed (winget puts it on the PATH)."""
        own = self.own_exe()
        if own.is_file():
            return own
        found = self._which("vrc-get")
        return Path(found) if found else None

    def _version(self, exe: Path) -> str | None:
        try:
            stamp = (str(exe), exe.stat().st_mtime)
        except OSError:
            return None
        if stamp not in self._versions:
            try:
                code, out, _ = self._run([str(exe), "--version"], 20)
                match = VERSION.search(out) if code == 0 else None
                self._versions[stamp] = match[1] if match else None
            except (OSError, subprocess.SubprocessError):
                self._versions[stamp] = None
        return self._versions[stamp]

    def status(self) -> dict:
        exe = self.exe()
        own = exe is not None and exe == self.own_exe()
        latest = self._latest[1] if self._latest else None
        version = self._version(exe) if exe else None
        return {"installed": exe is not None, "path": str(exe) if exe else None, "version": version, "own": own,
                "latest": latest.version if latest else None,
                "update": bool(own and latest and version and _key(latest.version) > _key(version))}

    # GitHub ----------------------------------------------------------------------------------------------
    def latest(self, fresh: bool = False) -> Release | None:
        if self._latest and not fresh and time.time() - self._latest[0] < CACHE_SECONDS:
            return self._latest[1]
        data = self._installer.fetch_json(f"{API}/repos/{REPO}/releases?per_page=100")
        best = None
        for rel in data if isinstance(data, list) else []:
            if not isinstance(rel, dict) or rel.get("draft") or rel.get("prerelease"):
                continue
            match = TAG.match(str(rel.get("tag_name", "")))
            asset = next((a for a in rel.get("assets") or [] if isinstance(a, dict) and a.get("name") == ASSET), None)
            digest = str((asset or {}).get("digest") or "")
            url = str((asset or {}).get("browser_download_url") or "")
            if not match or not digest.startswith("sha256:") or not url.startswith(f"https://github.com/{REPO}/releases/download/"):
                continue
            release = Release("vrc-get", match[1], rel["tag_name"], False, str(rel.get("published_at") or ""), ASSET, url,
                              int(asset.get("size") or 0), digest.split(":", 1)[1].lower(), str(rel.get("html_url") or ""))
            if best is None or _key(release.version) > _key(best.version):
                best = release
        self._latest = (time.time(), best)
        return best

    def check(self) -> dict:
        self.latest(fresh=True)
        return self.status()

    def download(self) -> dict:
        """Downloads the newest vrc-get, or replaces Home's copy with a newer one."""
        exe = self.exe()
        if exe is not None and exe != self.own_exe():
            raise AppError(f"vrc-get is already installed ({exe}). Update it the way you installed it.")
        release = self.latest(fresh=True)
        if release is None:
            raise AppError("No vrc-get release for Windows was found on GitHub.")
        with self._busy:
            file = self._installer.download(release)
            target = self.own_exe()
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.replace(file, target)
            except PermissionError as problem:
                file.unlink(missing_ok=True)
                raise AppError("vrc-get is still working. Try again when it is done.") from problem
        return self.status()

    def remove(self) -> dict:
        if not self.own_exe().is_file():
            raise AppError("TempestHome did not download vrc-get, so it does not remove it.")
        with self._busy:
            try:
                shutil.rmtree(self.own_exe().parent)
            except OSError as problem:
                raise AppError("vrc-get is still working. Try again when it is done.") from problem
        return self.status()

    # running it ------------------------------------------------------------------------------------------
    def blocker(self) -> str | None:
        running = self._running()
        return next((name for exe, name in BLOCKERS.items() if exe in running), None)

    def call(self, args: list[str], change: bool = True) -> str:
        """Runs vrc-get and returns what it printed. A change waits for no other change and is refused while
        the VCC or ALCOM is open, because both write the same files."""
        exe = self.exe()
        if exe is None:
            raise AppError("vrc-get is needed for this. Download it on the VRChat Projects page first.")
        if any(not isinstance(a, str) for a in args):
            raise AppError("Wrong values for vrc-get")
        if change:
            name = self.blocker()
            if name:
                raise AppError(f"Close {name} first. Both change the same projects, so only one may do it at a time.")
            if not self._busy.acquire(blocking=False):
                raise AppError("vrc-get is still busy with another change. Try again when it is done.")
        try:
            code, out, err = self._run([str(exe), *args], TIMEOUT)
        except subprocess.TimeoutExpired as problem:
            raise AppError("vrc-get took too long and was stopped.") from problem
        except OSError as problem:
            raise AppError("vrc-get could not be started.") from problem
        finally:
            if change:
                self._busy.release()
        if code != 0:
            raise AppError(f"vrc-get: {problem_of(out, err)}")
        return out
