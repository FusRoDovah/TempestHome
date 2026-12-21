"""Opens what the user chose: a program, a file, a folder or a web address (spec section 15).

Nothing is run that the user did not pick with the file dialog. A program must be an .exe or a
shortcut (.lnk), and the user confirms it once before it is started for the first time (the
`trusted` flag is kept by the caller). A "file" may never be something that runs by itself (.bat,
.ps1, .exe...): such files have to be added as programs, so the confirmation is not skipped.
"""

from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from collections.abc import Callable
from pathlib import Path

from tempesthome.core.errors import AppError

PROGRAMS = {".exe", ".lnk"}
RUNS_BY_ITSELF = {".exe", ".com", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".msi",
                  ".msp", ".scr", ".pif", ".lnk", ".url", ".hta", ".cpl", ".jar", ".reg", ".dll", ".sys", ".appref-ms"}


def check(kind: str, target: str) -> str:
    """The target as it is stored, or an error if it is not acceptable for its kind."""
    if not isinstance(target, str) or not target.strip():
        raise AppError("Nothing was chosen")
    target = target.strip()
    if kind == "link":
        if not target.lower().startswith(("http://", "https://")) or any(c.isspace() for c in target) or len(target) > 2000:
            raise AppError("A web address must start with http:// or https://")
        return target
    path = Path(target)
    if not path.is_absolute():
        raise AppError("Choose the file with the file dialog")
    if kind == "program":
        if path.suffix.lower() not in PROGRAMS:
            raise AppError("A program must be an .exe file or a shortcut (.lnk)")
        if not path.is_file():
            raise AppError("The program could not be found")
    elif kind == "file":
        if path.suffix.lower() in RUNS_BY_ITSELF:
            raise AppError("This file runs by itself. Add it as a program instead.")
        if not path.is_file():
            raise AppError("The file could not be found")
    elif kind == "folder":
        if not path.is_dir():
            raise AppError("The folder could not be found")
    else:
        raise AppError("Unknown kind of shortcut")
    return str(path)


def _start_default(args: list[str] | None, path: str | None) -> None:
    if args:
        subprocess.Popen(args, cwd=str(Path(args[0]).parent), close_fds=True)  # noqa: S603 - checked above
    elif sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - a path the user chose and that was checked above
    else:
        subprocess.Popen(["xdg-open", path])  # noqa: S603, S607


class Launcher:
    def __init__(self, start: Callable[[list[str] | None, str | None], None] = _start_default,
                 browse: Callable[[str], object] = webbrowser.open) -> None:
        self._start, self._browse = start, browse

    def run(self, args: list[str] | None, address: str | None) -> None:
        """Starts what found_games.command() checked: a launcher with its arguments, or a launcher's address."""
        self._start(args, address)

    def open(self, kind: str, target: str, trusted: bool = False, with_program: Path | None = None) -> None:
        target = check(kind, target)
        if kind == "link":
            self._browse(target)
        elif kind == "program":
            if not trusted:
                raise AppError("Confirm first that this program may be started.")
            if Path(target).suffix.lower() == ".exe":
                self._start([target], None)
            else:
                self._start(None, target)
        elif kind == "file" and with_program is not None:
            self._start([str(with_program), target], None)
        else:
            self._start(None, target)
