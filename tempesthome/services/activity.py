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
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

LARGEST = 256 * 1024
KINDS = ("track", "video", "episode", "title", "book", "download", "file")
APPS = ("tempestplayer", "tempestdl", "tempestread", "tempestedit", "tempestwatch")


def _text(value: object, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def read(folder: Path, app: str) -> dict:
    """{"shared": bool, "updatedAt": str | None, "items": [...]}. Never raises for a broken file."""
    file = folder / f"{app}.json"
    empty = {"shared": False, "updatedAt": None, "items": []}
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
    return {"shared": True, "updatedAt": _text(data.get("updatedAt"), 40) or None, "items": items}
