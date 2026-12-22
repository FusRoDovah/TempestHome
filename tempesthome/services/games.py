"""The personal game library (spec section 9). Games are entered by hand or found in the launchers on this
computer (found_games); no game service account."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core.errors import AppError
from tempesthome.services import found_games, icons, launcher
from tempesthome.services.found_games import Found
from tempesthome.services.pictures import Pictures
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
            "source": r["source"], "sourceName": found_games.SOURCES.get(r["source"] or "", ""),
            "launchable": bool(r["program"] or r["launch"]),
            "updated_at": r["updated_at"], "created_at": r["created_at"]}


class Games:
    def __init__(self, db: Database) -> None:
        self.records = Records(db, "games", _clean, _out, order="title COLLATE NOCASE")
        self._found: dict[str, Found] = {}   # of the last search, by key; the interface only names keys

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
        """Starts the game: through its launcher if it was found in one, else its program. The first time
        the user is asked; `trust` is their answer. A program chosen by hand comes before the launcher."""
        game = self.records.raw(game_id)
        found = json.loads(game["launch"]) if game["launch"] and not game["program"] else None
        if not game["program"] and not found:
            raise AppError("Choose the game's program first")
        if found is not None:
            args, uri = found_games.command(game["source"], found)   # checked before asking, and again on every start
            if not game["trusted"] and not trust:
                return {"confirm": True, "program": found_games.describe(game["source"], found)}
            opener.run(args, uri)
        else:
            if not game["trusted"] and not trust:
                return {"confirm": True, "program": game["program"]}
            opener.open("program", game["program"], trusted=True)
        changes: dict[str, Any] = {"trusted": 1}
        if game["status"] in ("backlog", "wishlist", "on_hold"):
            changes["status"] = "playing"
            changes["started"] = game["started"] or date.today().isoformat()
        self.records.update(game_id, **changes)
        return {"confirm": False}

    # games found in launchers ------------------------------------------------------------------------------
    def _linked(self) -> dict[str, dict]:
        return {f"{r['source']}:{r['source_id']}": r for r in self.records.rows("source IS NOT NULL")}

    def find_installed(self, pictures: Pictures) -> dict:
        """Searches the launchers. Games added before are brought up to date (playtime, cover, how to start
        them); the others are listed for the user to choose from."""
        found = found_games.scan()
        self._found = {f.key: f for f in found}
        linked = self._linked()
        by_title = {found_games.simple_title(r["title"]): r for r in self.records.rows("source IS NULL")}
        updated, offered = 0, []
        for f in found:
            row = linked.get(f.key)
            if row is not None:
                if self._refresh(row, f, pictures):
                    updated += 1
                continue
            match = by_title.get(found_games.simple_title(f.title))
            offered.append({"key": f.key, "source": f.source, "sourceName": found_games.SOURCES[f.source], "title": f.title,
                            "minutes": f.minutes, "lastPlayed": f.last_played, "extra": f.extra,
                            "match": match["title"] if match else None})
        return {"found": offered, "updated": updated, "known": len(linked)}

    def _refresh(self, row: dict, f: Found, pictures: Pictures) -> bool:
        changes: dict[str, Any] = {}
        launch = json.dumps(f.launch, sort_keys=True)
        if row["launch"] != launch:
            changes["launch"] = launch
        if f.minutes > row["minutes"]:
            changes["minutes"] = f.minutes
        if not row["cover"] and (f.cover or f.icon):
            changes["cover"] = self._picture(f, pictures)
        changes = {k: v for k, v in changes.items() if v is not None}
        if changes:
            self.records.update(row["id"], **changes)
        return bool(changes)

    @staticmethod
    def _picture(f: Found, pictures: Pictures) -> str | None:
        """The launcher's cover, else the game's icon."""
        try:
            if f.cover:
                return pictures.add(f.cover)
        except AppError:
            pass          # a broken or unusual cache file: try the icon
        try:
            data = icons.picture(f.icon) if f.icon else None
            return pictures.add_data(data) if data else None
        except AppError:
            return None   # the game comes without a cover

    def add_found(self, keys: Any, pictures: Pictures) -> int:
        """Adds the chosen games of the last search, or links them to the same game entered by hand.
        Choosing them is the user's permission to start them through their launcher."""
        if not isinstance(keys, list) or not all(isinstance(k, str) for k in keys) or len(keys) > 5000:
            raise AppError("Choose the games to add")
        linked = self._linked()
        by_title = {found_games.simple_title(r["title"]): r for r in self.records.rows("source IS NULL")}
        added = 0
        for key in dict.fromkeys(keys):
            f = self._found.get(key)
            if f is None or key in linked:
                continue
            launch = json.dumps(f.launch, sort_keys=True)
            match = by_title.pop(found_games.simple_title(f.title), None)
            if match is not None:
                changes: dict[str, Any] = {"source": f.source, "source_id": f.source_id, "launch": launch,
                                           "minutes": max(match["minutes"], f.minutes)}
                if not match["program"]:
                    changes["trusted"] = 1
                if not match["cover"] and (cover := self._picture(f, pictures)):
                    changes["cover"] = cover
                self.records.update(match["id"], **changes)
            else:
                status = found_games.status_for(f)
                saved = self.records.save({"title": f.title[:200], "platform": found_games.SOURCES[f.source], "status": status,
                                           "minutes": min(f.minutes, 10_000_000),
                                           "started": f.last_played if status in ("playing", "on_hold") else None})
                self.records.update(saved["id"], source=f.source, source_id=f.source_id, launch=launch, trusted=1,
                                    cover=self._picture(f, pictures))
            added += 1
        return added
