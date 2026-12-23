"""VRChat projects (IDEAS.md): the Unity projects the VRChat Creator Companion (VCC) knows, read only.

Everything comes from plain files on this computer, and nothing the VCC or the Unity Hub writes is
changed, so both keep working next to TempestHome:

- the VCC's `settings.json`: the project list (`userProjects`), its preferred Unity editors;
- the VCC's cached official package list (`Repos/vrc-official.json`): which Unity version the newest
  VRChat SDK needs, so that requirement is never written into Home;
- in each project: `Packages/vpm-manifest.json` (VRChat packages, avatar or world) and
  `ProjectSettings/ProjectVersion.txt` (its Unity version);
- the Unity Hub's `projects-v1.json` (last opened, favourite, size) and `editors-v2.json` (installed
  Unity versions).

A project opens in the Unity version it was made with, like the VCC does it: that version's
`Unity.exe -projectPath "<project>"`. Only projects from the VCC's list can be opened.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tempesthome.core.errors import AppError

LARGEST_FILE = 8 * 1024 * 1024
VERSION = re.compile(r"^\s*m_EditorVersion:\s*(\S+)\s*$", re.M)
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.\-]+))?(?:\+.*)?$")
SDK_KINDS = {"com.vrchat.avatars": "avatar", "com.vrchat.worlds": "world"}


def vcc_dir() -> Path:
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "VRChatCreatorCompanion"


def hub_dir() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / "UnityHub"


def _json(path: Path) -> Any:
    """A JSON file, or None when it is missing, too large or not JSON. The VCC writes a BOM."""
    try:
        if not path.is_file() or path.stat().st_size > LARGEST_FILE:
            return None
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None


def _semver(text: str) -> tuple | None:
    """A sortable key; a prerelease sorts before its release. None for what is no version."""
    match = SEMVER.match(text or "")
    if not match:
        return None
    return (int(match[1]), int(match[2]), int(match[3]), 0 if match[4] else 1, match[4] or "")


def unity_matches(version: str | None, needed: str | None) -> bool:
    """Whether a Unity version ("2022.3.22f1") is in the line VRChat needs ("2022.3")."""
    if not version or not needed:
        return True
    return version == needed or version.startswith(needed + ".")


def _moment(seconds: float | None) -> str | None:
    if not seconds:
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):
        return None


def _key(path: str) -> str:
    """Windows paths compare without case and with either slash."""
    return os.path.normcase(os.path.normpath(path))


def _locked(path: Path) -> bool:
    """Unity keeps Temp/UnityLockfile open and locked while the project is open. A leftover file of a
    crashed Unity can be opened again, so it does not count."""
    lock = path / "Temp" / "UnityLockfile"
    if not lock.is_file():
        return False
    try:
        with open(lock, "a"):
            return False
    except OSError:
        return True


class VRChatProjects:
    def __init__(self, vcc: Path | None = None, hub: Path | None = None, program_files: Path | None = None) -> None:
        self._vcc = vcc or vcc_dir()
        self._hub = hub or hub_dir()
        self._program_files = program_files or Path(os.environ.get("ProgramFiles") or r"C:\Program Files")

    # what the VCC and the Hub know ---------------------------------------------------------------------
    def _settings(self) -> dict | None:
        data = _json(self._vcc / "settings.json")
        return data if isinstance(data, dict) else None

    def requirement(self) -> dict | None:
        """The newest released VRChat SDK in the VCC's cached official list, and the Unity line it needs."""
        repo = _json(self._vcc / "Repos" / "vrc-official.json")
        if isinstance(repo, dict) and isinstance(repo.get("repo"), dict):
            repo = repo["repo"]            # the VCC's cache wraps the list in "headers" and "repo"
        packages = repo.get("packages") if isinstance(repo, dict) else None
        if not isinstance(packages, dict):
            return None
        best: tuple | None = None
        for name in ("com.vrchat.base", "com.vrchat.avatars", "com.vrchat.worlds"):
            versions = (packages.get(name) or {}).get("versions") if isinstance(packages.get(name), dict) else None
            if not isinstance(versions, dict):
                continue
            for version, info in versions.items():
                key = _semver(version)
                if key is None or key[3] == 0 or not isinstance(info, dict) or not isinstance(info.get("unity"), str):
                    continue           # prereleases (the Unity 6 beta) are not what VRChat asks creators to use
                if best is None or key > best[0]:
                    best = (key, version, info["unity"])
            if best:
                break
        return {"sdk": best[1], "unity": best[2]} if best else None

    def _hub_projects(self) -> dict[str, dict]:
        data = _json(self._hub / "projects-v1.json")
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, dict):
            return {}
        return {_key(v["path"]): v for v in items.values() if isinstance(v, dict) and isinstance(v.get("path"), str)}

    def editors(self) -> dict[str, str]:
        """Installed Unity versions and their Unity.exe: the Hub's list, the VCC's choice, the Hub's folders."""
        found: dict[str, str] = {}
        data = _json(self._hub / "editors-v2.json")
        for entry in (data.get("data") if isinstance(data, dict) else None) or []:
            if not isinstance(entry, dict) or not isinstance(entry.get("version"), str):
                continue
            places = entry.get("location")
            places = places if isinstance(places, list) else [places]
            exe = next((p for p in places if isinstance(p, str) and Path(p).is_file()), None)
            if exe:
                found.setdefault(entry["version"], str(Path(exe)))
        settings = self._settings() or {}
        preferred = settings.get("preferredUnityEditors")
        for exe in (preferred.values() if isinstance(preferred, dict) else []):
            version = self._exe_version(exe) if isinstance(exe, str) else None
            if version:
                found.setdefault(version, str(Path(exe)))
        roots = [self._program_files / "Unity" / "Hub" / "Editor"]
        secondary = _json(self._hub / "secondaryInstallPath.json")
        if isinstance(secondary, str) and secondary.strip():
            roots.append(Path(secondary.strip()))
        for root in roots:
            try:
                for folder in root.iterdir():
                    exe = folder / "Editor" / "Unity.exe"
                    if exe.is_file():
                        found.setdefault(folder.name, str(exe))
            except OSError:
                continue
        return found

    @staticmethod
    def _exe_version(exe: str) -> str | None:
        """The version of a Unity.exe from its folder: ...\\<version>\\Editor\\Unity.exe or ...\\Unity <version>\\Editor."""
        path = Path(exe)
        if not path.is_file() or path.parent.name.lower() != "editor":
            return None
        match = re.search(r"(\d{4}\.\d+\.\d+[abfp]\d+|\d+\.\d+\.\d+[abfp]\d+)$", path.parent.parent.name)
        return match[1] if match else None

    # one project ---------------------------------------------------------------------------------------
    @staticmethod
    def _project(path: Path, hub: dict | None, editors: dict[str, str], needed: dict | None) -> dict[str, Any]:
        exists = path.is_dir()
        manifest = _json(path / "Packages" / "vpm-manifest.json") if exists else None
        deps = manifest.get("dependencies") if isinstance(manifest, dict) else None
        packages = sorted(({"name": name, "version": str(info.get("version", ""))} for name, info in deps.items()
                           if isinstance(info, dict)), key=lambda p: p["name"]) if isinstance(deps, dict) else []
        names = {p["name"] for p in packages}
        kind = next((k for n, k in SDK_KINDS.items() if n in names), None) if packages else None
        sdk = next((p["version"] for p in packages if p["name"] in ("com.vrchat.base", "com.vrchat.avatars", "com.vrchat.worlds")), None)
        unity = None
        if exists:
            try:
                match = VERSION.search((path / "ProjectSettings" / "ProjectVersion.txt").read_text(encoding="utf-8", errors="replace")[:4096])
                unity = match[1] if match else None
            except OSError:
                pass
        unity = unity or (hub or {}).get("version") or None
        # The Hub only knows projects opened through it; Unity rewrites this file whenever the project closes.
        times = []
        if hub and isinstance(hub.get("lastModified"), (int, float)):
            times.append(hub["lastModified"] / 1000)
        try:
            times.append((path / "Library" / "LastSceneManagerSetup.txt").stat().st_mtime)
        except OSError:
            pass
        size = (hub or {}).get("sizeInBytes")
        return {
            "path": str(path), "name": path.name, "exists": exists,
            "kind": kind if packages else ("unknown" if exists else None),
            "unity": unity, "sdk": sdk, "packages": packages,
            "editor": bool(unity and unity in editors),
            "unity_ok": unity_matches(unity, needed["unity"] if needed else None),
            "sdk_old": bool(sdk and needed and _semver(sdk) and _semver(sdk) < _semver(needed["sdk"])),
            "last_opened": _moment(max(times)) if times else None,
            "favorite": bool((hub or {}).get("isFavorite")),
            "size": size if isinstance(size, int) and size > 0 else None,
            "open": exists and _locked(path),
        }

    # what the page asks for ------------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        settings = self._settings()
        if settings is None:
            return {"vcc": False, "projects": [], "requirement": None, "editors": [], "default_path": None}
        paths, seen = [], set()
        for item in settings.get("userProjects") or []:
            if isinstance(item, str) and item.strip() and Path(item).is_absolute() and _key(item) not in seen:
                seen.add(_key(item))
                paths.append(Path(item))
        hub = self._hub_projects()
        editors = self.editors()
        needed = self.requirement()
        projects = [self._project(p, hub.get(_key(str(p))), editors, needed) for p in paths]
        projects.sort(key=lambda p: (not p["exists"], -(datetime.fromisoformat(p["last_opened"]).timestamp() if p["last_opened"] else 0),
                                     p["name"].lower()))
        default = settings.get("defaultProjectPath")
        return {"vcc": True, "projects": projects, "requirement": needed,
                "editors": sorted(editors, key=lambda v: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", v)], reverse=True),
                "default_path": default if isinstance(default, str) and default else None}

    def find(self, path: str) -> dict[str, Any]:
        """A project from the VCC's list, as the page showed it. Anything else is refused."""
        if not isinstance(path, str) or not path:
            raise AppError("No project was chosen")
        settings = self._settings()
        listed = [p for p in (settings or {}).get("userProjects") or [] if isinstance(p, str)]
        match = next((p for p in listed if _key(p) == _key(path)), None)
        if match is None:
            raise AppError("This project is not in the Creator Companion's list any more")
        needed = self.requirement()
        project = self._project(Path(match), self._hub_projects().get(_key(match)), self.editors(), needed)
        if not project["exists"]:
            raise AppError(f"The folder of “{project['name']}” could not be found. It may have been moved or deleted.")
        return project

    def open_command(self, path: str) -> list[str]:
        """How to open a project in its own Unity version."""
        project = self.find(path)
        if project["open"]:
            raise AppError(f"“{project['name']}” is already open in Unity.")
        if not project["unity"]:
            raise AppError(f"The Unity version of “{project['name']}” is not known (ProjectSettings\\ProjectVersion.txt is missing).")
        exe = self.editors().get(project["unity"])
        if not exe:
            raise AppError(f"Unity {project['unity']} is not installed. Install it with the Unity Hub, then try again.")
        return [exe, "-projectPath", project["path"]]
