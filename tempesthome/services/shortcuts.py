"""Shortcuts the user adds (spec sections 10, 14, 15): programs, files, folders and web addresses,
shown in Applications, Music & Media and Editing. Opening goes through launcher.py."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core.errors import AppError
from tempesthome.services import launcher
from tempesthome.services.records import Records
from tempesthome.services.settings import now
from tempesthome.storage.database import Database

MODULES = ("applications", "media", "editing")
KINDS = ("program", "file", "folder", "link")


def _out(r: dict) -> dict:
    return {"id": r["id"], "module": r["module"], "kind": r["kind"], "title": r["title"], "target": r["target"],
            "category": r["category"], "pinned": bool(r["pinned"]), "trusted": bool(r["trusted"]),
            "position": r["position"], "used_at": r["used_at"],
            "missing": r["kind"] != "link" and not Path(r["target"]).exists()}


class Shortcuts:
    def __init__(self, db: Database) -> None:
        self._db = db
        self.records = Records(db, "shortcuts", self._clean, _out, order="pinned DESC, position, title COLLATE NOCASE")

    @staticmethod
    def _clean(d: dict, old: dict | None) -> dict:
        if old:   # the target never changes: a new target is a new shortcut (and needs a new confirmation)
            return {"title": F.text(d.get("title"), "Name", 120, required=True), "category": F.text(d.get("category"), "Category", 40),
                    "pinned": int(bool(d.get("pinned")))}
        module = F.choice(d.get("module"), "Module", MODULES)
        kind = F.choice(d.get("kind"), "Kind", KINDS)
        target = launcher.check(kind, d.get("target"))
        title = F.text(d.get("title"), "Name", 120) or (Path(target).stem if kind != "link" else target.split("//", 1)[-1].split("/")[0])
        return {"module": module, "kind": kind, "target": target, "title": title[:120],
                "category": F.text(d.get("category"), "Category", 40), "pinned": int(bool(d.get("pinned")))}

    def list(self, module: str) -> list[dict]:
        F.choice(module, "Module", MODULES)
        return self.records.list("module = ?", module)

    def add(self, data: dict) -> dict:
        last = self._db.value("SELECT COALESCE(MAX(position), -1) FROM shortcuts WHERE module = ?", data.get("module"))
        saved = self.records.save({k: v for k, v in data.items() if k != "id"})
        self.records.update(saved["id"], position=(last or 0) + 1)
        return saved

    def move(self, shortcut_id: Any, step: Any) -> None:
        item = self.records.raw(shortcut_id)
        if step not in (-1, 1):
            raise AppError("Wrong move")
        order = [r["id"] for r in self.records.rows("module = ?", item["module"])]
        i = order.index(shortcut_id)
        j = i + step
        if 0 <= j < len(order):
            order[i], order[j] = order[j], order[i]
            with self._db.transaction():
                for pos, sid in enumerate(order):
                    self._db.run("UPDATE shortcuts SET position = ? WHERE id = ?", pos, sid)

    def open(self, shortcut_id: Any, trust: bool, opener: launcher.Launcher, with_program: Path | None = None) -> dict:
        """Opens a shortcut. A program not confirmed yet returns {"confirm": True} and is not started."""
        item = self.records.raw(shortcut_id)
        if item["kind"] == "program" and not item["trusted"] and not trust:
            return {"confirm": True, "program": item["target"]}
        opener.open(item["kind"], item["target"], trusted=True, with_program=with_program if item["kind"] == "file" else None)
        self._db.run("UPDATE shortcuts SET used_at = ?, trusted = ? WHERE id = ?", now(),
                     1 if item["kind"] == "program" else item["trusted"], shortcut_id)
        return {"confirm": False}

    def recent(self, module: str, limit: int = 8) -> list[dict]:
        return [s for s in sorted(self.list(module), key=lambda s: s["used_at"] or "", reverse=True) if s["used_at"]][:limit]
