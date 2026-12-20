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


def programs_dir() -> Path:
    """Where TempestHome installs Tempest apps: %LOCALAPPDATA%\\Programs\\Tempest, for this user only."""
    override = os.environ.get("TEMPESTHOME_PROGRAMS")
    if override:
        return Path(override)
    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Programs" / "Tempest"


def resource(*parts: str) -> Path:
    """Path of a file shipped with the application."""
    base = Path(getattr(sys, "_MEIPASS", "")) / "tempesthome" if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent.parent
    return base.joinpath(*parts)
