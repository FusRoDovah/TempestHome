"""Which modules are on, and in which order. Switching a module off never deletes its data."""

from __future__ import annotations

from tempesthome.core.errors import AppError
from tempesthome.core.modules import BY_ID, MODULES, OPTIONAL, describe
from tempesthome.services.settings import now
from tempesthome.storage.database import Database


class Modules:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._fill()

    def _fill(self) -> None:
        """Every known module has a row; new modules of an update are added at the end, switched off."""
        with self._db.transaction():
            known = {r["id"] for r in self._db.rows("SELECT id FROM modules")}
            last = self._db.value("SELECT COALESCE(MAX(position), -1) FROM modules")
            for module in MODULES:
                if module.id not in known:
                    last += 1
                    on = 1 if module.core else 0
                    self._db.run("INSERT INTO modules (id, enabled, position, updated_at) VALUES (?, ?, ?, ?)",
                                 module.id, on, last, now())

    def list(self) -> list[dict]:
        rows = {r["id"]: r for r in self._db.rows("SELECT * FROM modules")}
        out = []
        for module in sorted(MODULES, key=lambda m: rows[m.id]["position"]):
            item = describe(module)
            # A planned module is never shown as on, even if an older or newer version stored it so.
            item["enabled"] = bool(rows[module.id]["enabled"]) and (module.available or module.core)
            item["position"] = rows[module.id]["position"]
            out.append(item)
        return out

    def enabled_ids(self) -> list[str]:
        return [m["id"] for m in self.list() if m["enabled"]]

    def set_enabled(self, module_id: str, enabled: bool) -> list[dict]:
        module = BY_ID.get(module_id)
        if module is None:
            raise AppError("Unknown module")
        if module.core:
            raise AppError(f"{module.name} is part of TempestHome and is always on.")
        if enabled and not module.available:
            raise AppError(f"{module.name} is not built yet. It comes in a later version.")
        for dep in module.dependencies:
            if enabled and dep not in self.enabled_ids():
                raise AppError(f"{module.name} needs {BY_ID[dep].name}. Switch that on first.")
        self._db.run("UPDATE modules SET enabled = ?, updated_at = ? WHERE id = ?", int(enabled), now(), module_id)
        return self.list()

    def apply_choice(self, chosen: list[str]) -> list[dict]:
        """The first-run setup: switch on exactly the chosen optional modules that exist."""
        if not isinstance(chosen, list) or not all(isinstance(c, str) for c in chosen):
            raise AppError("Wrong module list")
        with self._db.transaction():
            for module in OPTIONAL:
                on = module.id in chosen and module.available
                self._db.run("UPDATE modules SET enabled = ?, updated_at = ? WHERE id = ?", int(on), now(), module.id)
        return self.list()

    def move(self, module_id: str, step: int) -> list[dict]:
        """Move a module one place up (-1) or down (+1)."""
        if module_id not in BY_ID or step not in (-1, 1):
            raise AppError("Wrong move")
        order = [m["id"] for m in self.list()]
        i = order.index(module_id)
        j = i + step
        if 0 <= j < len(order):
            order[i], order[j] = order[j], order[i]
            with self._db.transaction():
                for pos, mid in enumerate(order):
                    self._db.run("UPDATE modules SET position = ?, updated_at = ? WHERE id = ?", pos, now(), mid)
        return self.list()

    def reset(self) -> list[dict]:
        """Original order and suggested modules. Data of every module stays."""
        with self._db.transaction():
            for pos, module in enumerate(MODULES):
                on = module.core or (module.available and module.default_on)
                self._db.run("UPDATE modules SET enabled = ?, position = ?, updated_at = ? WHERE id = ?",
                             int(on), pos, now(), module.id)
        return self.list()
