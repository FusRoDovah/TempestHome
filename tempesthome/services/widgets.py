"""The dashboard's widgets (spec section 5): which are placed, in which order, size and settings,
and saved layouts.

Every widget kind belongs to a module (core/modules.py). A widget only shows while its module is on.
The first time a module is seen on, its default widgets are placed; after that the user decides.
Rows are soft-deleted, so a removed widget is not placed again by itself.
"""

from __future__ import annotations

import json
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core.errors import AppError
from tempesthome.core.modules import MODULES, WIDGETS
from tempesthome.services.settings import now
from tempesthome.storage.database import Database

# Built-in layouts besides the user's own. Kinds of switched-off modules are kept but not shown.
PRESETS: dict[str, tuple[str, list[tuple[str, str]]]] = {
    "default": ("Default", []),   # every module's default widgets, see _defaults()
    "focus": ("Focus on today", [("welcome", "l"), ("today", "m"), ("agenda", "m"), ("priorities", "m"),
                                 ("reminders", "s"), ("clock", "s")]),
    "overview": ("Everything at a glance", [("welcome", "l"), ("week", "l"), ("today", "m"), ("finance", "m"), ("reading", "s"),
                                            ("learning", "s"), ("games", "s"), ("editing", "s"), ("media", "m"), ("activity", "m"),
                                            ("tempest-apps", "l")]),
}
MAX_LAYOUTS = 20


def _options(kind: str, config: Any) -> dict:
    """The widget's settings, every value one of its choices; unknown keys are dropped."""
    _, widget = WIDGETS[kind]
    given = config if isinstance(config, dict) else {}
    out = {}
    for option in widget.options:
        allowed = [value for value, _ in option.choices]
        value = given.get(option.key, option.default)
        if value not in allowed or isinstance(value, bool) != isinstance(option.default, bool):
            raise AppError(f"“{option.label}” has no such choice")
        out[option.key] = value
    return out


def _describe(kind: str) -> dict:
    module, widget = WIDGETS[kind]
    return {"kind": kind, "module": module.id, "name": widget.name, "sizes": list(widget.sizes),
            "options": [{"key": o.key, "label": o.label, "choices": [[v, n] for v, n in o.choices]} for o in widget.options]}


class Widgets:
    def __init__(self, db: Database) -> None:
        self._db = db

    # the current layout ----------------------------------------------------------------------------
    def _rows(self) -> list[dict]:
        return self._db.rows("SELECT * FROM widgets WHERE deleted_at IS NULL ORDER BY position")

    def _place(self, modules: list[str]) -> None:
        """Default widgets of modules that never had a widget (also not a removed one)."""
        seen = {r["module_id"] for r in self._db.rows("SELECT DISTINCT module_id FROM widgets")}
        new = [m for m in MODULES if m.id in modules and m.id not in seen]
        if not new:
            return
        with self._db.transaction():
            last = self._db.value("SELECT COALESCE(MAX(position), -1) FROM widgets WHERE deleted_at IS NULL")
            for module in new:
                for widget in module.widgets:
                    if widget.default:
                        last += 1
                        self._insert(widget.id, widget.size, last, False, _options(widget.id, {}))

    def _insert(self, kind: str, size: str, position: int, hidden: bool, config: dict) -> str:
        module, _ = WIDGETS[kind]
        wid = F.new_id()
        stamp = now()
        self._db.run("INSERT INTO widgets (id, module_id, kind, position, size, hidden, config, created_at, updated_at) "
                     "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", wid, module.id, kind, position, size, int(hidden), json.dumps(config), stamp, stamp)
        return wid

    def layout(self, modules: list[str]) -> dict:
        """Placed widgets of switched-on modules, and the kinds that can still be added."""
        self._place(modules)
        placed = []
        for r in self._rows():
            if r["kind"] not in WIDGETS or WIDGETS[r["kind"]][0].id not in modules:
                continue
            try:
                config = _options(r["kind"], json.loads(r["config"]))
            except (AppError, ValueError):
                config = _options(r["kind"], {})
            placed.append({**_describe(r["kind"]), "id": r["id"], "size": r["size"], "hidden": bool(r["hidden"]), "config": config})
        kinds = {w["kind"] for w in placed}
        addable = [_describe(k) for k, (m, _) in WIDGETS.items() if m.id in modules and k not in kinds]
        return {"widgets": placed, "addable": addable}

    def _get(self, widget_id: Any) -> dict:
        row = self._db.row("SELECT * FROM widgets WHERE id = ? AND deleted_at IS NULL", widget_id)
        if not row or row["kind"] not in WIDGETS:
            raise AppError("This widget no longer exists")
        return row

    def add(self, kind: Any) -> None:
        if kind not in WIDGETS:
            raise AppError("Unknown widget")
        if self._db.value("SELECT COUNT(*) FROM widgets WHERE kind = ? AND deleted_at IS NULL", kind):
            raise AppError("This widget is already on the dashboard")
        _, widget = WIDGETS[kind]
        last = self._db.value("SELECT COALESCE(MAX(position), -1) FROM widgets WHERE deleted_at IS NULL")
        self._insert(kind, widget.size, last + 1, False, _options(kind, {}))

    def remove(self, widget_id: Any) -> None:
        self._get(widget_id)
        self._db.run("UPDATE widgets SET deleted_at = ?, updated_at = ? WHERE id = ?", now(), now(), widget_id)

    def update(self, widget_id: Any, size: Any = None, hidden: Any = None, config: Any = None) -> None:
        row = self._get(widget_id)
        _, widget = WIDGETS[row["kind"]]
        changes: dict[str, Any] = {}
        if size is not None:
            if size not in widget.sizes:
                raise AppError("This widget cannot have that size")
            changes["size"] = size
        if hidden is not None:
            changes["hidden"] = 1 if hidden is True else 0
        if config is not None:
            changes["config"] = json.dumps(_options(row["kind"], config))
        if changes:
            cols = ", ".join(f"{k} = ?" for k in changes)
            self._db.run(f"UPDATE widgets SET {cols}, updated_at = ? WHERE id = ?", *changes.values(), now(), widget_id)

    def order(self, ids: Any) -> None:
        """The new order of the placed widgets. Widgets not named (of switched-off modules) keep their place after them."""
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or len(set(ids)) != len(ids):
            raise AppError("Wrong order")
        rows = self._rows()
        known = {r["id"] for r in rows}
        if not set(ids) <= known:
            raise AppError("This widget no longer exists")
        rest = [r["id"] for r in rows if r["id"] not in set(ids)]
        with self._db.transaction():
            for position, wid in enumerate(ids + rest):
                self._db.run("UPDATE widgets SET position = ? WHERE id = ?", position, wid)

    def _replace(self, items: list[tuple[str, str, bool, dict]]) -> None:
        stamp = now()
        with self._db.transaction():
            self._db.run("UPDATE widgets SET deleted_at = ?, updated_at = ? WHERE deleted_at IS NULL", stamp, stamp)
            for position, (kind, size, hidden, config) in enumerate(items):
                self._insert(kind, size, position, hidden, config)

    def _defaults(self) -> list[tuple[str, str, bool, dict]]:
        return [(w.id, w.size, False, _options(w.id, {})) for m in MODULES for w in m.widgets if w.default]

    # layouts ------------------------------------------------------------------------------------
    def layouts(self) -> list[dict]:
        own = [{"id": r["id"], "name": r["name"], "builtin": False}
               for r in self._db.rows("SELECT id, name FROM layouts WHERE deleted_at IS NULL ORDER BY name COLLATE NOCASE")]
        return [{"id": key, "name": name, "builtin": True} for key, (name, _) in PRESETS.items()] + own

    def save_layout(self, name: Any) -> None:
        """Saves the current arrangement, all modules' widgets included. The same name replaces the older one."""
        title = F.text(name, "Name", 60, required=True)
        data = json.dumps([{"kind": r["kind"], "size": r["size"], "hidden": bool(r["hidden"]), "config": json.loads(r["config"])}
                           for r in self._rows() if r["kind"] in WIDGETS])
        old = self._db.row("SELECT id FROM layouts WHERE name = ? COLLATE NOCASE AND deleted_at IS NULL", title)
        stamp = now()
        if old:
            self._db.run("UPDATE layouts SET data = ?, name = ?, updated_at = ? WHERE id = ?", data, title, stamp, old["id"])
            return
        if self._db.value("SELECT COUNT(*) FROM layouts WHERE deleted_at IS NULL") >= MAX_LAYOUTS:
            raise AppError(f"At most {MAX_LAYOUTS} layouts can be saved. Delete one first.")
        self._db.run("INSERT INTO layouts (id, name, data, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                     F.new_id(), title, data, stamp, stamp)

    def apply_layout(self, layout_id: Any) -> None:
        if layout_id == "default":
            self._replace(self._defaults())
            return
        if layout_id in PRESETS:
            items = [(kind, size, False, _options(kind, {})) for kind, size in PRESETS[layout_id][1]]
        else:
            row = self._db.row("SELECT data FROM layouts WHERE id = ? AND deleted_at IS NULL", layout_id)
            if not row:
                raise AppError("This layout no longer exists")
            items = []
            for item in json.loads(row["data"]):
                kind = item.get("kind") if isinstance(item, dict) else None
                if kind not in WIDGETS or any(i[0] == kind for i in items):
                    continue   # a widget of a removed module, or a doubled one
                _, widget = WIDGETS[kind]
                size = item.get("size") if item.get("size") in widget.sizes else widget.size
                try:
                    config = _options(kind, item.get("config"))
                except AppError:
                    config = _options(kind, {})
                items.append((kind, size, item.get("hidden") is True, config))
        self._replace(items)

    def delete_layout(self, layout_id: Any) -> None:
        if layout_id in PRESETS:
            raise AppError("Built-in layouts cannot be deleted")
        if not self._db.run("UPDATE layouts SET deleted_at = ?, updated_at = ? WHERE id = ? AND deleted_at IS NULL", now(), now(), layout_id):
            raise AppError("This layout no longer exists")
