"""Where TempestHome keeps its files."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from tempesthome import APP_NAME


def data_dir() -> Path:
    """TempestHome's own data. TEMPESTHOME_HOME points a test copy elsewhere."""
    override = os.environ.get("TEMPESTHOME_HOME")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME


_chosen_programs: Path | None = None


def default_programs_dir() -> Path:
    """Where Tempest apps go unless the user chose another folder: %LOCALAPPDATA%\\Programs\\Tempest,
    for this user only. TEMPESTHOME_PROGRAMS points a test copy elsewhere."""
    override = os.environ.get("TEMPESTHOME_PROGRAMS")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Programs" / "Tempest"


def programs_dir() -> Path:
    """Where TempestHome installs Tempest apps and tools (vrc-get): the folder the user chose, or the default."""
    return _chosen_programs or default_programs_dir()


def use_programs_dir(folder: Path | None) -> None:
    """Set by services/programs_folder.py from the user's choice; None is the default folder."""
    global _chosen_programs
    _chosen_programs = folder


def home_dir() -> Path | None:
    """The folder of the installed TempestHome program, which its updates replace; None when run from source."""
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else None


def resource(*parts: str) -> Path:
    """Path of a file shipped with the application."""
    base = Path(getattr(sys, "_MEIPASS", "")) / "tempesthome" if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)
