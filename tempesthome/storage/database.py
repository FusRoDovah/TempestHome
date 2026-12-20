"""The SQLite file: one shared connection, transactions, migrations and safety copies."""

from __future__ import annotations

import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from tempesthome.core.errors import AppError
from tempesthome.storage.migrations import STEPS

log = logging.getLogger(__name__)
KEEP_COPIES = 12


class Database:
    def __init__(self, file: Path) -> None:
        self.file = file
        file.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._depth = 0
        self._connection = sqlite3.connect(file, check_same_thread=False, isolation_level=None)
        self._connection.row_factory = sqlite3.Row
        self._connection.execute("PRAGMA journal_mode = WAL")
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def _migrate(self) -> None:
        version = self.value("PRAGMA user_version")
        if version > len(STEPS):
            raise AppError("This data was saved by a newer version of TempestHome. Please update the program.")
        if 0 < version < len(STEPS):
            self.snapshot(f"before-update-{version}")
        for number, step in enumerate(STEPS[version:], version + 1):
            # executescript would commit first, so the transaction is part of the script
            try:
                self._connection.executescript(f"BEGIN IMMEDIATE;{step}; PRAGMA user_version = {number}; COMMIT;")
            except BaseException:
                if self._connection.in_transaction:
                    self._connection.execute("ROLLBACK")
                raise
            log.info("Database is now at version %d", number)

    @contextmanager
    def transaction(self) -> Iterator[None]:
        """All or nothing. Inner transactions belong to the outer one."""
        with self._lock:
            if self._depth == 0:
                self._connection.execute("BEGIN IMMEDIATE")
            self._depth += 1
            try:
                yield
            except BaseException:
                self._depth -= 1
                if self._depth == 0:
                    self._connection.execute("ROLLBACK")
                raise
            self._depth -= 1
            if self._depth == 0:
                self._connection.execute("COMMIT")

    def run(self, sql: str, *values: Any) -> int:
        with self._lock:
            return self._connection.execute(sql, values).rowcount

    def rows(self, sql: str, *values: Any) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(row) for row in self._connection.execute(sql, values)]

    def row(self, sql: str, *values: Any) -> dict[str, Any] | None:
        with self._lock:
            found = self._connection.execute(sql, values).fetchone()
            return dict(found) if found else None

    def value(self, sql: str, *values: Any) -> Any:
        with self._lock:
            found = self._connection.execute(sql, values).fetchone()
            return found[0] if found else None

    def snapshot(self, reason: str) -> Path:
        """A consistent copy of the file in backups/. The oldest copies beyond KEEP_COPIES are removed."""
        folder = self.file.parent / "backups"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{self.file.stem}-{datetime.now():%Y%m%d-%H%M%S}-{reason}.db"
        with self._lock:
            copy = sqlite3.connect(target)
            try:
                self._connection.backup(copy)
            finally:
                copy.close()
        for old in sorted(folder.glob(f"{self.file.stem}-*.db"))[:-KEEP_COPIES]:
            old.unlink(missing_ok=True)
        return target

    def close(self) -> None:
        with self._lock:
            self._connection.close()
