"""Start menu entries for TempestHome and the apps it installed, so that Windows search finds them.

Releases are unpacked, not installed by a setup, so nothing else tells Windows about them. The entries are
shortcuts in a folder "Tempest" in the user's own Start menu (no administrator rights).

startmenu.json in the data folder remembers which entries TempestHome made and what they point to. So
  - only its own entries are ever changed or removed, never one the user or a setup program made,
  - an entry the user deleted stays away (switching the setting off and on brings it back).
"""

from __future__ import annotations

import ctypes
import json
import logging
import os
import sys
import threading
import uuid
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from pathlib import Path

from tempesthome import APP_NAME

log = logging.getLogger(__name__)
FILE = "startmenu.json"
FOLDER = "Tempest"

# Windows' shortcut objects, called through their tables of functions (shobjidl_core.h, objidl.h, propsys.h).
# WScript.Shell would be shorter, but cannot store paths with characters outside the system's code page.
_LINK_CLASS = "00021401-0000-0000-C000-000000000046"
_SHELL_LINK = "000214F9-0000-0000-C000-000000000046"
_PERSIST_FILE = "0000010B-0000-0000-C000-000000000046"
_PROPERTY_STORE = "886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99"
_APP_ID_KEY = "9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3"       # System.AppUserModel.ID is number 5 of this group
_QUERY, _RELEASE = 0, 2
_GET_PATH, _SET_DESCRIPTION, _SET_FOLDER, _SET_PATH = 3, 7, 9, 20
_LOAD, _SAVE = 5, 6
_SET_VALUE, _COMMIT = 6, 7
_CSIDL_PROGRAMS = 2


class _Guid(ctypes.Structure):
    _fields_ = [("data", ctypes.c_ubyte * 16)]

    def __init__(self, text: str) -> None:
        super().__init__((ctypes.c_ubyte * 16)(*uuid.UUID(text).bytes_le))


class _PropertyKey(ctypes.Structure):
    _fields_ = [("group", _Guid), ("number", ctypes.c_ulong)]


class _TextValue(ctypes.Structure):
    """A PROPVARIANT holding a text (VT_LPWSTR)."""
    _fields_ = [("kind", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3), ("text", ctypes.c_wchar_p),
                ("unused", ctypes.c_void_p)]


def _call(thing: ctypes.c_void_p, number: int, *args) -> None:
    """Calls function number of a COM object. Raises OSError when it fails."""
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    kinds = [type(a) if isinstance(a, ctypes._SimpleCData) else ctypes.c_void_p for a in args]
    ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *kinds)(table[number])(thing, *args)


def _release(thing: ctypes.c_void_p) -> None:
    table = ctypes.cast(thing, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[_RELEASE])(thing)


@contextmanager
def _as(thing: ctypes.c_void_p, interface: str) -> Iterator[ctypes.c_void_p]:
    other = ctypes.c_void_p()
    _call(thing, _QUERY, ctypes.byref(_Guid(interface)), ctypes.byref(other))
    try:
        yield other
    finally:
        _release(other)


@contextmanager
def _shell_link() -> Iterator[ctypes.c_void_p]:
    ole = ctypes.WinDLL("ole32")
    started = ole.CoInitializeEx(None, 2) >= 0       # fails harmlessly if this thread uses COM in the other mode
    try:
        link = ctypes.c_void_p()
        create = ole.CoCreateInstance
        create.restype = ctypes.HRESULT
        create.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_ulong, ctypes.c_void_p, ctypes.c_void_p]
        create(ctypes.byref(_Guid(_LINK_CLASS)), None, 1, ctypes.byref(_Guid(_SHELL_LINK)), ctypes.byref(link))
        try:
            yield link
        finally:
            _release(link)
    finally:
        if started:
            ole.CoUninitialize()


def write_link(file: Path, exe: Path, description: str, app_id: str | None = None) -> None:
    """Writes a shortcut to exe. app_id is the id the program gives its windows, if it sets one: with it, a pin
    made from this entry and the program's window share one taskbar button."""
    text = ctypes.c_wchar_p
    with _shell_link() as link:
        _call(link, _SET_PATH, text(str(exe)))
        _call(link, _SET_FOLDER, text(str(exe.parent)))
        _call(link, _SET_DESCRIPTION, text(description))
        if app_id:
            with _as(link, _PROPERTY_STORE) as store:
                value = _TextValue(kind=31, text=app_id)
                _call(store, _SET_VALUE, ctypes.byref(_PropertyKey(_Guid(_APP_ID_KEY), 5)), ctypes.byref(value))
                _call(store, _COMMIT)
        with _as(link, _PERSIST_FILE) as persist:
            _call(persist, _SAVE, text(str(file)), ctypes.c_int(1))


def read_link(file: Path) -> Path | None:
    """The program a shortcut points to; None if it cannot be read or points to something else than a file."""
    buffer = ctypes.create_unicode_buffer(32768)
    try:
        with _shell_link() as link:
            with _as(link, _PERSIST_FILE) as persist:
                _call(persist, _LOAD, ctypes.c_wchar_p(str(file)), ctypes.c_ulong(0))
            _call(link, _GET_PATH, buffer, ctypes.c_int(len(buffer)), None, ctypes.c_ulong(4))   # 4: as it was stored
    except OSError:
        return None
    return Path(buffer.value) if buffer.value else None


def programs_menu() -> Path:
    """The user's own Start menu\\Programs, wherever Windows has it."""
    buffer = ctypes.create_unicode_buffer(260)
    if ctypes.windll.shell32.SHGetFolderPathW(None, _CSIDL_PROGRAMS, None, 0, buffer) == 0 and buffer.value:
        return Path(buffer.value)
    return Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


def _same(a: Path | str, b: Path | str) -> bool:
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


class StartMenu:
    def __init__(self, data_folder: Path, menu: Path | None = None) -> None:
        self._file = data_folder / FILE
        self._menu = menu
        self._lock = threading.Lock()

    def _load(self) -> dict[str, str]:
        try:
            made = json.loads(self._file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(made, dict):
            return {}
        # a name becomes a file name below, so nothing but a plain one is accepted
        return {n: p for n, p in made.items() if isinstance(p, str) and n.isalnum()}

    def _save(self, made: dict[str, str]) -> None:
        partial = self._file.with_suffix(".part")
        partial.write_text(json.dumps(made, indent=2), encoding="utf-8")
        os.replace(partial, self._file)

    def sync(self, wanted: dict[str, tuple[Path, str]], keep: Collection[str] = ()) -> None:
        """Makes the entries match wanted: name -> (program, description). Entries in keep stay as they are
        while their program exists. Does nothing when all is right already. Raises OSError when it fails."""
        if sys.platform != "win32":
            return
        with self._lock:
            before = self._load()
            made = dict(before)
            folder = (self._menu or programs_menu()) / FOLDER
            try:
                for name in list(made):
                    if name not in wanted and not (name in keep and Path(made[name]).is_file()):
                        (folder / f"{name}.lnk").unlink(missing_ok=True)
                        del made[name]
                for name, (exe, description) in wanted.items():
                    file = folder / f"{name}.lnk"
                    if name in made:
                        if _same(made[name], exe):
                            continue
                        if not file.exists():            # the user deleted it: only remember the new place
                            made[name] = str(exe)
                            continue
                    elif file.exists():
                        target = read_link(file)
                        if target is not None and not _same(target, exe) and target.is_file():
                            continue                     # somebody else's, for another copy
                    folder.mkdir(parents=True, exist_ok=True)
                    write_link(file, exe, description, APP_NAME if name == APP_NAME else None)
                    made[name] = str(exe)
            finally:
                if made != before:
                    self._save(made)
            if not made:
                try:
                    folder.rmdir()                       # only if it is empty
                except OSError:
                    pass
            if made != before:
                log.info("Start menu entries: %s", ", ".join(sorted(made)) or "none")
