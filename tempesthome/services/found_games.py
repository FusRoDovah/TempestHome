"""Games that launchers installed on this computer: Steam, Epic Games, Riot Games, HoYoPlay and GOG.

Only local files and the Windows registry are read: no account, nothing from the internet. A game
gets the cover its launcher keeps on this computer (Steam, Epic Games), else its icon. Each
launcher starts its own games, so a found game keeps how its launcher starts it (`launch`), and that
is checked against fixed patterns again before every start (see `command`).
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from tempesthome.core.errors import AppError

SOURCES = {"steam": "Steam", "epic": "Epic Games", "riot": "Riot Games", "hoyoplay": "HoYoPlay", "gog": "GOG"}
STEAM_ID_BASE = 76561197960265728          # a 64-bit Steam ID minus this is the account's userdata folder
STEAM_TOOLS = {"228980", "250820", "480", "1070560", "1391110", "1628350", "1493710"}  # redistributables, SteamVR, Spacewar, runtimes
STEAM_TOOL_NAMES = re.compile(r"^(Steamworks|Proton|Steam Linux Runtime|SteamVR)", re.I)
# Well-known Steam apps that are no games. They are listed, but not chosen at first.
STEAM_APPS = {"431960", "365670", "1009850", "1068820", "993090", "1905180", "388080", "4296960", "2370570", "2949370"}
EXTRAS = re.compile(r"\b(demo|playtest|test server|dedicated server|soundtrack|sdk|benchmark)\b", re.I)
LARGEST_FILE = 32 * 1024 * 1024

STEAM_URI = re.compile(r"steam://rungameid/\d{1,10}")
EPIC_URI = re.compile(r"com\.epicgames\.launcher://apps/[A-Za-z0-9%:._\-]{1,200}\?action=launch&silent=true")
RIOT_ARGS = re.compile(r"--launch-product=[a-z0-9_]{1,60}")
RIOT_LINE = re.compile(r"--launch-patchline=[a-z0-9_]{1,30}")
HOYO_ARGS = re.compile(r"--game=[a-z0-9_]{1,60}")


@dataclass
class Found:
    source: str
    source_id: str
    title: str
    launch: dict[str, Any]
    minutes: int = 0
    last_played: str | None = None   # a day, YYYY-MM-DD
    cover: Path | None = None
    extra: bool = False              # a demo, playtest or tool: not chosen at first
    icon: str | None = None          # an .ico file or "program.exe,index", when there is no cover

    @property
    def key(self) -> str:
        return f"{self.source}:{self.source_id}"


# --- Valve's text format (libraryfolders.vdf, appmanifest_*.acf, localconfig.vdf) ---------------------
_TOKEN = re.compile(r'"((?:[^"\\]|\\.)*)"|([{}])|//[^\n]*|\s+')


def read_vdf(text: str) -> dict[str, Any]:
    """Nested keys and values. Later duplicates win; keys keep their case."""
    root: dict[str, Any] = {}
    stack = [root]
    key: str | None = None
    for match in _TOKEN.finditer(text):
        word, brace = match.group(1), match.group(2)
        if brace == "{":
            child: dict[str, Any] = {}
            if key is not None:
                stack[-1][key] = child
            stack.append(child)
            key = None
        elif brace == "}":
            if len(stack) > 1:
                stack.pop()
            key = None
        elif word is not None:
            word = re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m.group(1), m.group(1)), word)
            if key is None:
                key = word
            else:
                stack[-1][key] = word
                key = None
    return root


def _get(tree: Any, *path: str) -> Any:
    """Follows keys without regard to case, as Steam writes them both ways."""
    for name in path:
        if not isinstance(tree, dict):
            return None
        tree = next((v for k, v in tree.items() if k.lower() == name.lower()), None)
    return tree


def _read(path: Path) -> str | None:
    try:
        if path.stat().st_size > LARGEST_FILE:
            return None
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def _day(seconds: Any) -> str | None:
    try:
        stamp = int(seconds)
    except (TypeError, ValueError):
        return None
    return datetime.fromtimestamp(stamp, UTC).date().isoformat() if stamp > 0 else None


# --- Steam -----------------------------------------------------------------------------------------------
def steam_root() -> Path | None:
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return Path(str(winreg.QueryValueEx(key, "SteamPath")[0]))
    except OSError:
        return None


def _steam_cover(root: Path, appid: str) -> Path | None:
    cache = root / "appcache" / "librarycache"
    for name in (f"{appid}_library_600x900.jpg",):
        if (cache / name).is_file():
            return cache / name
    folder = cache / appid
    if folder.is_dir():
        for name in ("library_capsule.jpg", "library_600x900.jpg", "header.jpg"):
            for found in sorted(folder.rglob(name)):
                return found
    header = cache / f"{appid}_header.jpg"
    return header if header.is_file() else None


def steam_games(root: Path | None) -> list[Found]:
    if root is None or not root.is_dir():
        return []
    libraries = [root]
    folders = read_vdf(_read(root / "steamapps" / "libraryfolders.vdf") or "")
    for entry in (_get(folders, "libraryfolders") or {}).values():
        path = _get(entry, "path")
        if isinstance(path, str) and path:
            libraries.append(Path(path))
    playtimes: dict[str, dict[str, Any]] = {}

    def played(owner: str | None) -> dict[str, Any]:
        """Playtime by app of one account; the most recently used one if the owner is not known."""
        try:
            account = str(int(owner) - STEAM_ID_BASE) if owner else ""
        except ValueError:
            account = ""
        if account not in playtimes:
            configs = [root / "userdata" / account / "config" / "localconfig.vdf"] if account else []
            if not configs or not configs[0].is_file():
                configs = sorted((root / "userdata").glob("*/config/localconfig.vdf"),
                                 key=lambda p: p.stat().st_mtime, reverse=True)[:1]
            tree = read_vdf(_read(configs[0]) or "") if configs else {}
            playtimes[account] = _get(tree, "UserLocalConfigStore", "Software", "Valve", "Steam", "apps") or {}
        return playtimes[account]

    found: dict[str, Found] = {}
    seen: set[Path] = set()
    for library in libraries:
        apps = library / "steamapps"
        try:
            key = apps.resolve()
        except OSError:
            continue
        if key in seen or not apps.is_dir():
            continue
        seen.add(key)
        for manifest in apps.glob("appmanifest_*.acf"):
            state = _get(read_vdf(_read(manifest) or ""), "AppState") or {}
            appid, name = _get(state, "appid"), _get(state, "name")
            if not (isinstance(appid, str) and appid.isdigit() and isinstance(name, str) and name.strip()):
                continue
            if appid in STEAM_TOOLS or STEAM_TOOL_NAMES.match(name):
                continue
            mine = _get(played(_get(state, "LastOwner")), appid) or {}
            try:
                minutes = max(0, int(_get(mine, "Playtime") or 0))
            except ValueError:
                minutes = 0
            last = _day(_get(mine, "LastPlayed")) or _day(_get(state, "LastPlayed"))
            found[appid] = Found("steam", appid, name.strip(), {"uri": f"steam://rungameid/{appid}"}, minutes, last,
                                 _steam_cover(root, appid), bool(EXTRAS.search(name)) or appid in STEAM_APPS)
    return list(found.values())


# --- Entries in Windows' list of installed programs ------------------------------------------------------
def uninstall_entries() -> list[dict[str, str]]:
    if sys.platform != "win32":
        return []
    import winreg
    out: list[dict[str, str]] = []
    path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                root = winreg.OpenKey(hive, path, 0, winreg.KEY_READ | view)
            except OSError:
                continue
            with root:
                for i in range(winreg.QueryInfoKey(root)[0]):
                    try:
                        with winreg.OpenKey(root, winreg.EnumKey(root, i)) as sub:
                            entry = {}
                            for name in ("DisplayName", "Publisher", "UninstallString", "InstallLocation", "DisplayIcon"):
                                try:
                                    entry[name] = str(winreg.QueryValueEx(sub, name)[0])
                                except OSError:
                                    entry[name] = ""
                            out.append(entry)
                    except OSError:
                        continue
    return out


EPIC = re.compile(r'com\.epicgames\.launcher://apps/([A-Za-z0-9%:._\-]{1,200})\?action=uninstall')
RIOT = re.compile(r'^"?(?P<exe>[^"]*\\RiotClientServices\.exe)"?\s+--uninstall-product=(?P<product>[a-z0-9_]{1,60})\s+'
                  r'--uninstall-patchline=(?P<line>[a-z0-9_]{1,30})', re.I)
HOYO = re.compile(r'^"?(?P<exe>[^"]*\\launcher\.exe)"?\s+--uninstall_game=(?P<game>[a-z0-9_]{1,60})', re.I)


def registry_games(entries: Iterable[dict[str, str]]) -> list[Found]:
    found: dict[str, Found] = {}
    for entry in entries:
        name = (entry.get("DisplayName") or "").strip()
        command = (entry.get("UninstallString") or "").strip()
        if not name or not command:
            continue
        if m := EPIC.search(command):
            app = m.group(1)
            f = Found("epic", app, name, {"uri": f"com.epicgames.launcher://apps/{app}?action=launch&silent=true"})
        elif (m := RIOT.match(command)) and m.group("product") != "riot_client":
            f = Found("riot", f"{m.group('product')}.{m.group('line')}", name,
                      {"program": m.group("exe"), "args": [f"--launch-product={m.group('product')}", f"--launch-patchline={m.group('line')}"]})
        elif (m := HOYO.match(command)) and re.search(r"cognosphere|mihoyo|hoyoverse", entry.get("Publisher", ""), re.I):
            f = Found("hoyoplay", m.group("game"), name, {"program": m.group("exe"), "args": [f"--game={m.group('game')}"]})
        else:
            continue
        f.extra = bool(EXTRAS.search(name))
        f.icon = (entry.get("DisplayIcon") or "").strip() or None
        found[f.key] = f
    return list(found.values())


def gog_entries() -> list[dict[str, str]]:
    if sys.platform != "win32":
        return []
    import winreg
    out: list[dict[str, str]] = []
    try:
        root = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\GOG.com\Games", 0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY)
    except OSError:
        return out
    with root:
        for i in range(winreg.QueryInfoKey(root)[0]):
            try:
                game_id = winreg.EnumKey(root, i)
                with winreg.OpenKey(root, game_id) as sub:
                    entry = {"id": game_id}
                    for name in ("gameName", "exe", "path"):
                        try:
                            entry[name] = str(winreg.QueryValueEx(sub, name)[0])
                        except OSError:
                            entry[name] = ""
                    out.append(entry)
            except OSError:
                continue
    return out


def gog_games(entries: Iterable[dict[str, str]]) -> list[Found]:
    out = []
    for entry in entries:
        name, exe, game_id = (entry.get("gameName") or "").strip(), (entry.get("exe") or "").strip(), entry.get("id", "")
        if name and game_id.isdigit() and exe.lower().endswith(".exe"):
            folder = (entry.get("path") or "").strip()
            ico = Path(folder) / f"goggame-{game_id}.ico" if folder else None
            icon = str(ico) if ico is not None and ico.is_file() else exe
            out.append(Found("gog", game_id, name, {"program": exe, "args": []}, extra=bool(EXTRAS.search(name)), icon=icon))
    return out


# --- Epic Games' covers ------------------------------------------------------------------------------------
EPIC_PICTURES = ("DieselGameBoxTall", "OfferImageTall", "Thumbnail", "DieselGameBox", "OfferImageWide")
MD5 = re.compile(r"^[0-9a-f]{32}$")


def epic_folder() -> Path | None:
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "com.epicgames.eglv2" if local else None


def epic_covers(folder: Path | None) -> dict[str, Path]:
    """Cover pictures the Epic Games Launcher keeps, by catalog item: its catalog cache names each
    item's pictures with a checksum, and the picture is stored under that checksum."""
    if folder is None or not folder.is_dir():
        return {}
    try:
        items = json.loads(_read(folder / "cache" / "prod" / "catalog-cache.json") or "{}").get("items")
    except (ValueError, AttributeError):
        return {}
    images = folder / "images"
    out: dict[str, Path] = {}
    for item_id, entry in (items or {}).items() if isinstance(items, dict) else ():
        item = entry.get("item") if isinstance(entry, dict) else None
        pictures = item.get("keyImages") if isinstance(item, dict) else None
        if not isinstance(pictures, list):
            continue
        by_type = {p.get("type"): p.get("md5") for p in pictures if isinstance(p, dict)}
        for kind in EPIC_PICTURES:
            md5 = by_type.get(kind)
            if isinstance(md5, str) and MD5.match(md5):
                found = next((images / f"{md5}{ext}" for ext in (".jpg", ".png", ".webp", "")
                              if (images / f"{md5}{ext}").is_file()), None)
                if found is not None:
                    out[str(item_id)] = found
                    break
    return out


def add_epic_covers(games: list[Found], covers: dict[str, Path]) -> None:
    """An Epic game is known as namespace:item:app; the item names its cover."""
    for game in games:
        if game.source == "epic" and game.cover is None:
            parts = game.source_id.split(":")
            if len(parts) >= 2 and parts[1] in covers:
                game.cover = covers[parts[1]]


def scan() -> list[Found]:
    """Everything found on this computer, sorted by title."""
    games = steam_games(steam_root()) + registry_games(uninstall_entries()) + gog_games(gog_entries())
    add_epic_covers(games, epic_covers(epic_folder()))
    return sorted(games, key=lambda g: g.title.casefold())


# --- Starting ---------------------------------------------------------------------------------------------
def command(source: str, launch: dict[str, Any]) -> tuple[list[str] | None, str | None]:
    """(program and arguments, or an address for the launcher). Only the forms found above pass."""
    if not isinstance(launch, dict):
        raise AppError("This game cannot be started from here")
    uri, program, args = launch.get("uri"), launch.get("program"), launch.get("args") or []
    if uri is not None:
        if (source == "steam" and isinstance(uri, str) and STEAM_URI.fullmatch(uri)) or \
           (source == "epic" and isinstance(uri, str) and EPIC_URI.fullmatch(uri)):
            return None, uri
        raise AppError("This game cannot be started from here")
    if not (isinstance(program, str) and isinstance(args, list) and all(isinstance(a, str) for a in args)):
        raise AppError("This game cannot be started from here")
    exe = Path(program)
    allowed = (
        (source == "riot" and exe.name.lower() == "riotclientservices.exe" and len(args) == 2
         and RIOT_ARGS.fullmatch(args[0]) and RIOT_LINE.fullmatch(args[1]))
        or (source == "hoyoplay" and exe.name.lower() == "launcher.exe" and len(args) == 1 and HOYO_ARGS.fullmatch(args[0]))
        or (source == "gog" and exe.suffix.lower() == ".exe" and not args)
    )
    if not allowed or not exe.is_absolute():
        raise AppError("This game cannot be started from here")
    if not exe.is_file():
        raise AppError(f"{SOURCES.get(source, 'The launcher')} could not be found. Is the game still installed?")
    return [str(exe), *args], None


def describe(source: str, launch: dict[str, Any]) -> str:
    """What starts the game, for the one-time question."""
    if launch.get("uri"):
        return f"{SOURCES.get(source, source)}: {launch['uri']}"
    return " ".join([str(launch.get("program", "")), *[str(a) for a in launch.get("args") or []]])


def status_for(found: Found, today: date | None = None) -> str:
    """A first guess: played in the last 60 days is playing, played before is on hold, never is backlog."""
    if not found.minutes and not found.last_played:
        return "backlog"
    if found.last_played:
        days = ((today or date.today()) - date.fromisoformat(found.last_played)).days
        return "playing" if days <= 60 else "on_hold"
    return "on_hold"


def simple_title(title: str) -> str:
    """For finding the same game among those entered by hand."""
    return re.sub(r"[\W_]+", " ", re.sub(r"[™®©]", "", title)).casefold().strip()
