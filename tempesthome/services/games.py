"""The personal game library (spec section 9). Everything is entered by hand; no game service account."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core.errors import AppError
from tempesthome.services import launcher
from tempesthome.services.records import Records
from tempesthome.storage.database import Database

STATUSES = ("playing", "completed", "on_hold", "dropped", "backlog", "wishlist")


def rating(value: Any) -> int | None:
    return F.number(value, "Rating", 1, 10, whole=True, required=False)


def _clean(d: dict, old: dict | None) -> dict:
    status = F.choice(d.get("status", old["status"] if old else "backlog"), "Status", STATUSES)
    started = F.day(d.get("started"), "Started")
    finished = F.day(d.get("finished"), "Finished")
    today = date.today().isoformat()
    if status == "playing" and not started:
        started = today
    if status == "completed" and not finished:
        finished = today
    if started and finished and finished < started:
        raise AppError("Finished is before started")
    return {"title": F.text(d.get("title"), "Title", 200, required=True), "platform": F.text(d.get("platform"), "Platform", 60),
            "status": status, "rating": rating(d.get("rating")),
            "minutes": F.number(d.get("minutes", 0) or 0, "Playtime", 0, 10_000_000, whole=True),
            "notes": F.text(d.get("notes"), "Notes", 5000), "collections": json.dumps(F.tags(d.get("collections"), "Collections")),
            "started": started, "finished": finished}


def _out(r: dict) -> dict:
    return {"id": r["id"], "title": r["title"], "platform": r["platform"], "status": r["status"], "rating": r["rating"],
            "minutes": r["minutes"], "notes": r["notes"], "collections": json.loads(r["collections"]), "cover": r["cover"],
            "program": r["program"], "trusted": bool(r["trusted"]), "started": r["started"], "finished": r["finished"],
            "updated_at": r["updated_at"], "created_at": r["created_at"]}


class Games:
    def __init__(self, db: Database) -> None:
        self.records = Records(db, "games", _clean, _out, order="title COLLATE NOCASE")

    def state(self) -> dict:
        games = self.records.list()
        played = [g for g in games if g["minutes"]]
        return {
            "games": games,
            "collections": sorted({c for g in games for c in g["collections"]}, key=str.lower),
            "platforms": sorted({g["platform"] for g in games if g["platform"]}, key=str.lower),
            "stats": {s: sum(1 for g in games if g["status"] == s) for s in STATUSES}
                     | {"minutes": sum(g["minutes"] for g in played), "total": len(games)},
        }

    def add_time(self, game_id: Any, minutes: Any) -> None:
        game = self.records.raw(game_id)
        minutes = F.number(minutes, "Minutes", -100_000, 100_000, whole=True)
        total = max(0, game["minutes"] + minutes)
        self.records.update(game_id, minutes=total)

    def set_program(self, game_id: Any, path: str | None) -> None:
        self.records.raw(game_id)
        target = launcher.check("program", path) if path else None
        self.records.update(game_id, program=target, trusted=0)

    def launch(self, game_id: Any, trust: bool, opener: launcher.Launcher) -> dict:
        """Starts the game's program. The first time the user is asked; `trust` is their answer."""
        game = self.records.raw(game_id)
        if not game["program"]:
            raise AppError("Choose the game's program first")
        if not game["trusted"] and not trust:
            return {"confirm": True, "program": game["program"]}
        opener.open("program", game["program"], trusted=True)
        changes: dict[str, Any] = {"trusted": 1}
        if game["status"] in ("backlog", "wishlist", "on_hold"):
            changes["status"] = "playing"
            changes["started"] = game["started"] or date.today().isoformat()
        self.records.update(game_id, **changes)
        return {"confirm": False}
