"""Checks for values that come from the interface. Anything wrong is refused with a readable message."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime
from typing import Any

from tempesthome.core.errors import AppError

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def new_id() -> str:
    return uuid.uuid4().hex


def text(value: Any, label: str, limit: int = 200, required: bool = False) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise AppError(f"{label} must be text")
    value = value.strip()
    if required and not value:
        raise AppError(f"{label} is missing")
    if len(value) > limit:
        raise AppError(f"{label} is longer than {limit} characters")
    return value


def day(value: Any, label: str, required: bool = False) -> str | None:
    """A calendar date as YYYY-MM-DD."""
    if value in (None, ""):
        if required:
            raise AppError(f"{label} is missing")
        return None
    try:
        return date.fromisoformat(str(value)).isoformat()
    except ValueError as problem:
        raise AppError(f"{label} is not a valid date") from problem


def clock(value: Any, label: str) -> str | None:
    """A time of day as HH:MM."""
    if value in (None, ""):
        return None
    if not isinstance(value, str) or not _TIME.match(value):
        raise AppError(f"{label} is not a valid time")
    return value


def moment(value: Any, label: str, required: bool = True) -> str | None:
    """A local date and time as YYYY-MM-DDTHH:MM (the time of this computer, see planner.py)."""
    if value in (None, ""):
        if required:
            raise AppError(f"{label} is missing")
        return None
    try:
        return datetime.fromisoformat(str(value)).strftime("%Y-%m-%dT%H:%M")
    except ValueError as problem:
        raise AppError(f"{label} is not a valid date and time") from problem


def number(value: Any, label: str, low: float, high: float, whole: bool = False, required: bool = True) -> float | int | None:
    if value in (None, ""):
        if required:
            raise AppError(f"{label} is missing")
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AppError(f"{label} must be a number")
    if whole and int(value) != value:
        raise AppError(f"{label} must be a whole number")
    if not low <= value <= high:
        raise AppError(f"{label} must be between {low:g} and {high:g}")
    return int(value) if whole else float(value)


def choice(value: Any, label: str, options: tuple) -> Any:
    if value not in options:
        raise AppError(f"Unknown {label.lower()}")
    return value


def tags(value: Any, label: str = "Tags") -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        raise AppError(f"{label} must be a list of words")
    out: list[str] = []
    for tag in (t.strip() for t in value):
        if tag and tag.lower() not in (o.lower() for o in out):
            if len(tag) > 32:
                raise AppError(f"A tag is longer than 32 characters: {tag[:32]}…")
            out.append(tag)
    if len(out) > 20:
        raise AppError("At most 20 tags")
    return out


def link(value: Any, label: str = "Link") -> str:
    """A web address the user saved (opened only in the user's browser, never fetched by TempestHome)."""
    value = text(value, label, 2000)
    if value and not re.match(r"^https?://[^\s]+$", value, re.I):
        raise AppError(f"{label} must start with http:// or https://")
    return value
