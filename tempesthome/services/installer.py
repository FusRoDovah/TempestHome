"""Installing and updating Tempest apps from their GitHub releases.

Only releases of the catalog's repositories on github.com are used. A download is installed only if:
  * its SHA-256 digest equals the one GitHub publishes for the file,
  * its size equals the published size,
  * every entry of the zip lies inside the app's own folder (no absolute paths, no "..").
Nothing is run during installation: the zip is unpacked, then swapped in place of the old folder.
TempestHome contacts GitHub only when the user asks it to (checking or installing).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Callable

from tempesthome import __version__
from tempesthome.core.catalog import BY_ID, GITHUB_OWNER, HOME, TempestApp
from tempesthome.core.errors import AppError, OfflineError
from tempesthome.core.paths import programs_dir

log = logging.getLogger(__name__)
API = "https://api.github.com"
USER_AGENT = f"TempestHome/{__version__}"
CACHE_SECONDS = 600
MAX_UNPACKED = 4 * 1024 ** 3
CHUNK = 256 * 1024


@dataclass
class Release:
    app_id: str
    version: str
    tag: str
    prerelease: bool
    published: str
    asset_name: str
    asset_url: str
    size: int
    sha256: str
    page: str

    def describe(self) -> dict:
        return {"version": self.version, "tag": self.tag, "prerelease": self.prerelease, "published": self.published,
                "file": self.asset_name, "size": self.size, "page": self.page}


@dataclass
class Job:
    app_id: str
    state: str = "waiting"        # waiting, downloading, checking, installing, done, failed
    done: int = 0
    total: int = 0
    error: str | None = None
    version: str | None = None
    started: float = field(default_factory=time.time)

    def describe(self) -> dict:
        return {"app": self.app_id, "state": self.state, "done": self.done, "total": self.total,
                "error": self.error, "version": self.version}


def _version_of(tag: str) -> str:
    return tag[1:] if tag[:1] in ("v", "V") else tag


def _key(version: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in re.split(r"[.\-+]", version)[:4])


def newer(candidate: str | None, current: str | None) -> bool:
    if not candidate:
        return False
    if not current:
        return True
    return _key(candidate) > _key(current)


def pick_asset(app: TempestApp, version: str, assets: list[dict]) -> dict | None:
    """The Windows zip of a release, e.g. TempestTrack-1.5.0-windows-x64.zip or TempestDL-1.1.1-windows.zip."""
    names = "|".join(re.escape(name) for name in app.names)
    exact = re.compile(rf"^({names})-{re.escape(version)}-windows(-x64)?\.zip$", re.I)
    for asset in assets:
        if exact.match(asset.get("name", "")):
            return asset
    loose = re.compile(rf"^({names})-.*windows.*\.zip$", re.I)
    return next((a for a in assets if loose.match(a.get("name", ""))), None)


def check_zip(archive: zipfile.ZipFile, app: TempestApp) -> str:
    """Every entry must be inside <App>/, and the program must be there. Returns that folder's name: the app's
    name, or an earlier one in older releases."""
    total = 0
    names = set()
    top = None
    for info in archive.infolist():
        name = info.filename
        path = PurePosixPath(name)
        if name.startswith(("/", "\\")) or ":" in name or "\\" in name or ".." in path.parts:
            raise AppError(f"The download of {app.name} contains an unsafe file name and was not installed.")
        top = top or (path.parts[0] if path.parts else None)
        if not path.parts or path.parts[0] != top or top not in app.names:
            raise AppError(f"The download of {app.name} has an unexpected layout and was not installed.")
        total += info.file_size
        names.add(name.lower())
    if total > MAX_UNPACKED:
        raise AppError(f"The download of {app.name} is too large to unpack.")
    if top is None or f"{top}/{top}.exe".lower() not in names:
        raise AppError(f"The download of {app.name} does not contain {top or app.name}.exe.")
    return top


class Installer:
    def __init__(self, folder: Path, on_installed: Callable[[str, Path, str], None],
                 opener: Callable[..., object] = urllib.request.urlopen) -> None:
        self._downloads = folder / "downloads"
        self._on_installed = on_installed
        self._open = opener
        self._cache: dict[str, tuple[float, Release | None]] = {}
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        self._held = False             # the apps folder is being moved (services/programs_folder.py)

    # GitHub ---------------------------------------------------------------------------------
    def _get_json(self, url: str) -> object:
        request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT,
                                                       "X-GitHub-Api-Version": "2022-11-28"})
        try:
            with self._open(request, timeout=20) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as problem:
            if problem.code == 404:
                return None
            if problem.code in (403, 429):
                raise AppError("GitHub is limiting requests right now. Please try again in a few minutes.") from problem
            raise OfflineError("GitHub could not be reached. Check the internet connection.") from problem
        except (urllib.error.URLError, TimeoutError, OSError) as problem:
            raise OfflineError("GitHub could not be reached. Check the internet connection.") from problem

    def fetch_json(self, url: str) -> object:
        """A GitHub API answer, for other tools Home downloads from GitHub (vrc-get)."""
        return self._get_json(url)

    def download(self, release: Release, job: Job | None = None) -> Path:
        """Downloads a release file into the downloads folder, checked against GitHub's size and SHA-256."""
        return self._download(release, job or Job(release.app_id))

    def latest(self, app_id: str, fresh: bool = False) -> Release | None:
        """The newest stable release with a Windows zip; a pre-release only if there is no stable one.
        Also for TempestHome itself (HOME), which start() never installs."""
        app = HOME if app_id == HOME.id else self._app(app_id)
        cached = self._cache.get(app.id)
        if cached and not fresh and time.time() - cached[0] < CACHE_SECONDS:
            return cached[1]
        data = self._get_json(f"{API}/repos/{GITHUB_OWNER}/{app.repo}/releases?per_page=15")
        release = None
        if isinstance(data, list):
            usable = []
            for rel in data:
                if not isinstance(rel, dict) or rel.get("draft"):
                    continue
                version = _version_of(str(rel.get("tag_name", "")))
                asset = pick_asset(app, version, rel.get("assets") or [])
                digest = str((asset or {}).get("digest") or "")
                if asset and digest.startswith("sha256:") and asset.get("browser_download_url", "").startswith("https://github.com/"):
                    usable.append(Release(app.id, version, str(rel["tag_name"]), bool(rel.get("prerelease")),
                                          str(rel.get("published_at") or ""), asset["name"], asset["browser_download_url"],
                                          int(asset.get("size") or 0), digest.split(":", 1)[1].lower(),
                                          str(rel.get("html_url") or "")))
            stable = [r for r in usable if not r.prerelease]
            pool = stable or usable
            release = max(pool, key=lambda r: _key(r.version)) if pool else None
        self._cache[app.id] = (time.time(), release)
        return release

    # installing -----------------------------------------------------------------------------
    def job(self, app_id: str) -> dict | None:
        job = self._jobs.get(app_id)
        return job.describe() if job else None

    def jobs(self) -> list[dict]:
        return [j.describe() for j in self._jobs.values()]

    def start(self, app_id: str) -> dict:
        app = self._app(app_id)
        with self._lock:
            if self._held:
                raise AppError("The Tempest apps are being moved to another folder. Try again in a moment.")
            running = self._jobs.get(app.id)
            if running and running.state not in ("done", "failed"):
                raise AppError(f"{app.name} is already being installed.")
            job = Job(app.id)
            self._jobs[app.id] = job
        threading.Thread(target=self._work, args=(app, job), daemon=True, name=f"install {app.name}").start()
        return job.describe()

    def _work(self, app: TempestApp, job: Job) -> None:
        try:
            release = self.latest(app.id, fresh=True)
            if release is None:
                raise AppError(f"{app.name} has no release for Windows on GitHub yet.")
            job.version = release.version
            file = self._download(release, job)
            job.state = "installing"
            exe = self.install_zip(app, file)
            file.unlink(missing_ok=True)
            self._on_installed(app.id, exe, release.version)
            job.state = "done"
        except AppError as problem:
            job.state, job.error = "failed", str(problem)
        except Exception:
            log.exception("Installing %s failed", app.name)
            job.state, job.error = "failed", f"Installing {app.name} failed. The log file in the data folder has the details."

    def _download(self, release: Release, job: Job) -> Path:
        self._downloads.mkdir(parents=True, exist_ok=True)
        target = self._downloads / release.asset_name
        partial = target.with_suffix(".part")
        job.state, job.total, job.done = "downloading", release.size, 0
        digest = hashlib.sha256()
        request = urllib.request.Request(release.asset_url, headers={"User-Agent": USER_AGENT})
        try:
            with self._open(request, timeout=60) as response, open(partial, "wb") as out:
                while True:
                    chunk = response.read(CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    digest.update(chunk)
                    job.done += len(chunk)
        except (urllib.error.URLError, TimeoutError, OSError) as problem:
            partial.unlink(missing_ok=True)
            raise OfflineError("The download stopped. Check the internet connection and try again.") from problem
        job.state = "checking"
        if job.done != release.size or digest.hexdigest() != release.sha256:
            partial.unlink(missing_ok=True)
            raise AppError("The download does not match the file published on GitHub and was not installed.")
        os.replace(partial, target)
        return target

    def install_zip(self, app: TempestApp, file: Path) -> Path:
        """Unpack next to the final folder, then swap. The old version stays until the new one is in place,
        also when it has an earlier name of the app."""
        root = programs_dir()
        root.mkdir(parents=True, exist_ok=True)
        staging = root / f".staging-{app.name}"
        shutil.rmtree(staging, ignore_errors=True)
        for name in app.names:
            shutil.rmtree(root / f".old-{name}", ignore_errors=True)
        try:
            with zipfile.ZipFile(file) as archive:
                top = check_zip(archive, app)
                staging.mkdir()
                archive.extractall(staging)
        except zipfile.BadZipFile as problem:
            shutil.rmtree(staging, ignore_errors=True)
            raise AppError(f"The download of {app.name} is damaged and was not installed.") from problem
        except BaseException:
            shutil.rmtree(staging, ignore_errors=True)
            raise
        final = root / top
        aside: list[str] = []
        try:
            for name in app.names:
                if (root / name).exists():
                    try:
                        os.replace(root / name, root / f".old-{name}")
                    except PermissionError as problem:
                        raise AppError(f"Please close {name} first, then try again.") from problem
                    aside.append(name)
            os.replace(staging / top, final)
        except BaseException:
            for name in aside:
                os.replace(root / f".old-{name}", root / name)
            shutil.rmtree(staging, ignore_errors=True)
            raise
        shutil.rmtree(staging, ignore_errors=True)
        for name in aside:
            shutil.rmtree(root / f".old-{name}", ignore_errors=True)
        return final / f"{top}.exe"

    def uninstall(self, app_id: str, exe: Path) -> None:
        """Remove a folder TempestHome installed. The app's own data (settings, libraries) stays."""
        app = self._app(app_id)
        if self._held:
            raise AppError("The Tempest apps are being moved to another folder. Try again in a moment.")
        folder = next((f for f in (programs_dir() / name for name in app.names)
                       if f.is_dir() and exe.parent.resolve() == f.resolve()), None)
        if folder is None:
            raise AppError(f"{app.name} was not installed by TempestHome, so TempestHome does not remove it.")
        old = programs_dir() / f".old-{folder.name}"
        shutil.rmtree(old, ignore_errors=True)
        try:
            os.replace(folder, old)
        except PermissionError as problem:
            raise AppError(f"Please close {folder.name} first, then try again.") from problem
        shutil.rmtree(old, ignore_errors=True)

    @contextmanager
    def hold(self) -> Iterator[None]:
        """No installing or removing while the apps folder is being moved."""
        with self._lock:
            busy = next((j for j in self._jobs.values() if j.state not in ("done", "failed")), None)
            if busy is not None:
                raise AppError(f"{self._app(busy.app_id).name} is being installed. Try again when it is done.")
            if self._held:
                raise AppError("The Tempest apps are being moved already.")
            self._held = True
        try:
            yield
        finally:
            with self._lock:
                self._held = False

    @staticmethod
    def _app(app_id: str) -> TempestApp:
        app = BY_ID.get(app_id) if isinstance(app_id, str) else None
        if app is None:
            raise AppError("Unknown Tempest app")
        return app
