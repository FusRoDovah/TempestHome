"""What other Tempest apps share about their recent activity (spec section 17).

No database of another app is ever opened. Instead, a Tempest app may write a small file into the
shared Tempest folder, which TempestHome only reads:

    %APPDATA%\\Tempest\\activity\\<app id>.json
    {
      "activityFile": 1,
      "app": "tempestplayer",
      "updatedAt": "2026-12-18T19:30:00Z",
      "items": [
        {"kind": "track", "title": "…", "subtitle": "…", "progress": 0.5, "at": "2026-12-18T19:29:00Z", "path": "C:\\\\…"}
      ]
    }

kind: track, video, episode, title, book, download, file. progress (0..1), subtitle and path are
optional. At most 50 items and 256 KB are read; anything else in the file is ignored. Each
integration can be switched off in TempestHome's settings; the file is then not read at all.

An app may also list upcoming releases, which the calendar shows (TempestTrack does):

      "releases": [{"kind": "episode", "title": "…", "subtitle": "S2 E5 · …", "at": "2026-12-24"}]

kind: episode, chapter, film, title. "at" is a day (YYYY-MM-DD) when only the day is known, or a
moment with its time zone ("2026-12-24T15:00:00Z"). At most 200 releases are read.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

LARGEST = 256 * 1024
KINDS = ("track", "video", "episode", "title", "book", "download", "file")
RELEASE_KINDS = ("episode", "chapter", "film", "title")
APPS = ("tempestplayer", "tempestdl", "tempestread", "tempestedit", "tempestwatch")


def _text(value: object, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def read(folder: Path, app: str) -> dict:
    """{"shared": bool, "updatedAt": str | None, "items": [...]}. Never raises for a broken file."""
    file = folder / f"{app}.json"
    empty = {"shared": False, "updatedAt": None, "items": [], "releases": []}
    try:
        if app not in APPS or not file.is_file() or file.stat().st_size > LARGEST:
            return empty
        data = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return empty
    if not isinstance(data, dict) or data.get("activityFile") != 1 or data.get("app") != app or not isinstance(data.get("items"), list):
        return empty
    items = []
    for raw in data["items"][:50]:
        if not isinstance(raw, dict) or raw.get("kind") not in KINDS or not _text(raw.get("title"), 300):
            continue
        progress = raw.get("progress")
        at = _text(raw.get("at"), 40)
        try:
            datetime.fromisoformat(at.replace("Z", "+00:00"))
        except ValueError:
            at = ""
        items.append({"kind": raw["kind"], "title": _text(raw["title"], 300), "subtitle": _text(raw.get("subtitle"), 300),
                      "progress": float(progress) if isinstance(progress, (int, float)) and not isinstance(progress, bool) and 0 <= progress <= 1 else None,
                      "at": at, "path": _text(raw.get("path"), 1000)})
    items.sort(key=lambda i: i["at"], reverse=True)
    raw_releases = data.get("releases")
    releases = [r for r in map(_release, raw_releases[:200] if isinstance(raw_releases, list) else []) if r]
    return {"shared": True, "updatedAt": _text(data.get("updatedAt"), 40) or None, "items": items, "releases": releases}


def _release(raw: object) -> dict | None:
    """One release, with its local day and time (None when only the day is known)."""
    if not isinstance(raw, dict) or raw.get("kind") not in RELEASE_KINDS or not _text(raw.get("title"), 300):
        return None
    at = _text(raw.get("at"), 40)
    try:
        if len(at) == 10:
            day, time = date.fromisoformat(at).isoformat(), None
        else:
            moment = datetime.fromisoformat(at.replace("Z", "+00:00"))
            if moment.tzinfo is None:
                return None  # a time without a zone could be anywhere
            local = moment.astimezone()
            day, time = local.date().isoformat(), local.strftime("%H:%M")
    except ValueError:
        return None
    return {"kind": raw["kind"], "title": _text(raw["title"], 300), "subtitle": _text(raw.get("subtitle"), 300), "day": day, "time": time}

