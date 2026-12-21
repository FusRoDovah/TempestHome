"""Rows of one table: list, save (new or changed), delete. Each module says how its values are checked.

Deleting only marks a row as deleted, so a later synchronisation between devices can follow it.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from tempesthome.core.errors import AppError
from tempesthome.core.fields import new_id
from tempesthome.services.settings import now
from tempesthome.storage.database import Database

Clean = Callable[[dict, dict | None], dict]   # (values from the interface, the old row or None) -> columns
Out = Callable[[dict], dict]                  # a row -> what the interface gets


class Records:
    def __init__(self, db: Database, table: str, clean: Clean, out: Out = dict, order: str = "created_at") -> None:
        self._db, self.table, self._clean, self._out, self._order = db, table, clean, out, order

    def rows(self, where: str = "", *values: Any) -> list[dict]:
        sql = f"SELECT * FROM {self.table} WHERE deleted_at IS NULL {('AND ' + where) if where else ''} ORDER BY {self._order}"  # noqa: S608 - fixed names
        return self._db.rows(sql, *values)

    def list(self, where: str = "", *values: Any) -> list[dict]:
        return [self._out(r) for r in self.rows(where, *values)]

    def raw(self, item_id: Any) -> dict:
        row = self._db.row(f"SELECT * FROM {self.table} WHERE id = ? AND deleted_at IS NULL", item_id)  # noqa: S608
        if row is None:
            raise AppError("This entry does not exist any more")
        return row

    def get(self, item_id: Any) -> dict:
        return self._out(self.raw(item_id))

    def save(self, data: Any) -> dict:
        if not isinstance(data, dict):
            raise AppError("Wrong entry")
        item_id = data.get("id")
        old = self.raw(item_id) if item_id else None
        cols = self._clean(data, old)
        stamp = now()
        if old:
            sets = ", ".join(f"{k} = ?" for k in cols)
            self._db.run(f"UPDATE {self.table} SET {sets}, updated_at = ? WHERE id = ?", *cols.values(), stamp, item_id)  # noqa: S608
        else:
            item_id = new_id()
            names = ", ".join(cols)
            marks = ", ".join("?" for _ in cols)
            self._db.run(f"INSERT INTO {self.table} ({names}, id, created_at, updated_at) VALUES ({marks}, ?, ?, ?)",  # noqa: S608
                         *cols.values(), item_id, stamp, stamp)
        return self.get(item_id)

    def update(self, item_id: Any, **cols: Any) -> dict:
        self.raw(item_id)
        sets = ", ".join(f"{k} = ?" for k in cols)
        self._db.run(f"UPDATE {self.table} SET {sets}, updated_at = ? WHERE id = ?", *cols.values(), now(), item_id)  # noqa: S608
        return self.get(item_id)

    def delete(self, item_id: Any) -> dict:
        row = self.raw(item_id)
        stamp = now()
        self._db.run(f"UPDATE {self.table} SET deleted_at = ?, updated_at = ? WHERE id = ?", stamp, stamp, item_id)  # noqa: S608
        return row
