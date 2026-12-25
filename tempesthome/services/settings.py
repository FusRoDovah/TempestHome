"""User preferences, stored as JSON values. Unknown keys and wrong types are refused."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from tempesthome.core.errors import AppError
from tempesthome.storage.database import Database

DEFAULTS: dict[str, Any] = {
    "setup_done": False,
    "date_format": "weekday-day-month",   # Friday, 18 December
    "time_format": "24h",
    "week_start": "monday",
    "start_page": "dashboard",
    "keep_in_tray": True,                 # closing the window keeps the taskbar icon
    "motion": True,                       # animated theme backgrounds
    "notify_reminders": True,             # Windows notifications for due reminders
    "notify_tasks": True,                 # ... for tasks with a due time
    "notify_events": True,                # ... before appointments
    "event_lead": 10,                     # minutes before an appointment
    "reading_goal": 12,                   # books per year, 0 = no goal
    "currency": "EUR",
    "hide_amounts": False,                # finance amounts hidden on the dashboard
    "share_tempestplayer": True,          # read what the Tempest apps share (services/activity.py)
    "share_tempestdl": True,
    "share_tempestread": True,
    "share_tempestedit": True,
    "share_tempestwatch": True,
    "calendar_releases": True,            # releases shared by TempestTrack in the calendar
    "imported_themes": [],                # ids of themes imported here, for the "Imported" list
    "desktop_mode": False,                # the whole window as the Windows desktop (system/desktop.py)
    "desktop_screen": 0,                  # 0 = the main screen
    "update_check": True,                 # ask GitHub at the start whether TempestHome has a new version
    "start_menu": True,                   # Start menu entries, for Windows search (system/startmenu.py)
}
CHOICES: dict[str, tuple[Any, ...]] = {
    "date_format": ("weekday-day-month", "weekday-month-day", "iso"),
    "time_format": ("24h", "12h"),
    "week_start": ("monday", "sunday"),
    "start_page": ("dashboard", "tasks", "calendar", "reminders", "apps", "themes",
                   "finance", "learning", "media", "reading", "games", "editing"),
    "event_lead": (0, 5, 10, 15, 30, 60),
    "currency": ("EUR", "USD", "GBP", "CHF", "JPY", "CAD", "AUD", "SEK", "NOK", "DKK", "PLN", "CZK"),
}
RANGES: dict[str, tuple[int, int]] = {"reading_goal": (0, 1000), "desktop_screen": (0, 15)}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Settings:
    def __init__(self, db: Database) -> None:
        self._db = db

    def all(self) -> dict[str, Any]:
        values = dict(DEFAULTS)
        for row in self._db.rows("SELECT key, value FROM settings"):
            if row["key"] in DEFAULTS:
                try:
                    values[row["key"]] = json.loads(row["value"])
                except ValueError:
                    pass
        return values

    def get(self, key: str) -> Any:
        return self.all()[key]

    def set(self, key: str, value: Any) -> dict[str, Any]:
        if key not in DEFAULTS:
            raise AppError(f"Unknown setting: {key}")
        if type(value) is not type(DEFAULTS[key]):
            raise AppError(f"Wrong value for {key}")
        if isinstance(value, list) and (len(value) > 500 or not all(isinstance(v, str) and 0 < len(v) <= 64 for v in value)):
            raise AppError(f"Wrong value for {key}")
        if key in CHOICES and value not in CHOICES[key]:
            raise AppError(f"Wrong value for {key}")
        if key in RANGES and not RANGES[key][0] <= value <= RANGES[key][1]:
            raise AppError(f"{key.replace('_', ' ').capitalize()} must be between {RANGES[key][0]} and {RANGES[key][1]}")
        self._db.run("INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?) "
                     "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
                     key, json.dumps(value), now())
        return self.all()
