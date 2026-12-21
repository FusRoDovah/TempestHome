"""Backups, restoring them, and a readable export and import of the user's data (spec sections 19 and 20).

A backup is a zip: manifest.json, home.db (a consistent copy) and images/ (the pictures Home keeps).
An export is one JSON file with every table's rows; it is meant to be read by people and other programs.
Pictures are only in backups.

Restoring and importing replace the current data. A safety copy of the database is always made first
(Database.snapshot). Nothing from a file is ever run: the database is checked before it is used,
picture names and contents are checked, and unknown parts of a file are refused.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any

from tempesthome import __version__
from tempesthome.core.errors import AppError
from tempesthome.services.pictures import LARGEST as LARGEST_PICTURE
from tempesthome.services.pictures import NAME as PICTURE_NAME
from tempesthome.services.pictures import kind_of
from tempesthome.storage.database import Database
from tempesthome.storage.migrations import STEPS

LARGEST_DB = 512 * 1024 * 1024
LARGEST_EXPORT = 256 * 1024 * 1024
MOST_FILES = 20_000
# Rows that only make sense on this computer (installed program paths) or are bookkeeping.
NOT_EXPORTED = {"installs", "notified"}


def _tables(connection: sqlite3.Connection) -> list[str]:
    return [r[0] for r in connection.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]


def _columns(connection: sqlite3.Connection, table: str) -> list[str]:
    return [r[1] for r in connection.execute(f'PRAGMA table_info("{table}")')]


class Data:
    def __init__(self, db: Database, pictures: Path) -> None:
        self._db = db
        self._pictures = pictures

    # backup and restore -------------------------------------------------------------------------
    def backup(self, target: str | Path) -> dict[str, Any]:
        target = Path(target)
        pictures = sorted(p for p in self._pictures.glob("*") if p.is_file() and PICTURE_NAME.match(p.name)) if self._pictures.is_dir() else []
        with tempfile.TemporaryDirectory() as work:
            copy = Path(work) / "home.db"
            with self._db._lock:   # noqa: SLF001 - a consistent copy needs the connection itself
                out = sqlite3.connect(copy)
                try:
                    self._db._connection.backup(out)   # noqa: SLF001
                finally:
                    out.close()
            manifest = {"tempestHomeBackup": 1, "version": __version__, "schema": len(STEPS),
                        "created": datetime.now().astimezone().isoformat(timespec="seconds"), "pictures": len(pictures)}
            part = target.with_name(target.name + ".part")
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("manifest.json", json.dumps(manifest, indent=2))
                z.write(copy, "home.db")
                for picture in pictures:
                    z.write(picture, f"images/{picture.name}", compress_type=zipfile.ZIP_STORED)
            part.replace(target)
        return {"file": str(target), "pictures": len(pictures), "size": target.stat().st_size}

    def restore(self, source: str | Path) -> dict[str, Any]:
        source = Path(source)
        try:
            archive = zipfile.ZipFile(source)
        except (OSError, zipfile.BadZipFile) as problem:
            raise AppError("This is not a TempestHome backup") from problem
        with archive, tempfile.TemporaryDirectory() as work:
            entries = archive.infolist()
            names = [e.filename for e in entries]
            if "manifest.json" not in names or "home.db" not in names:
                raise AppError("This is not a TempestHome backup")
            if len(entries) > MOST_FILES:
                raise AppError("This backup has too many files")
            for entry in entries:
                if entry.filename in ("manifest.json", "home.db") or entry.filename == "images/":
                    continue
                if not entry.filename.startswith("images/") or not PICTURE_NAME.match(entry.filename[7:]):
                    raise AppError(f"This backup holds something unexpected: {entry.filename[:80]}")
                if entry.file_size > LARGEST_PICTURE:
                    raise AppError("A picture in this backup is too large")
            try:
                manifest = json.loads(archive.read("manifest.json")[:65536])
            except ValueError as problem:
                raise AppError("The backup's description is damaged") from problem
            if not isinstance(manifest, dict) or manifest.get("tempestHomeBackup") != 1:
                raise AppError("This is not a TempestHome backup")
            info = archive.getinfo("home.db")
            if info.file_size > LARGEST_DB:
                raise AppError("The database in this backup is too large")
            copy = Path(work) / "home.db"
            with archive.open(info) as src, open(copy, "wb") as dst:
                shutil.copyfileobj(src, dst)
            self._check(copy)

            safety = self._db.snapshot("before-restore")
            incoming = sqlite3.connect(copy)
            try:
                with self._db._lock:   # noqa: SLF001
                    incoming.backup(self._db._connection)   # noqa: SLF001 - replaces every page of the live file
            finally:
                incoming.close()
            self._db._migrate()   # noqa: SLF001 - an older backup is brought up to date

            restored = 0
            self._pictures.mkdir(parents=True, exist_ok=True)
            for entry in entries:
                name = entry.filename[7:]
                if not entry.filename.startswith("images/") or not PICTURE_NAME.match(name):
                    continue
                data = archive.read(entry)
                if kind_of(data[:16]) is None or not name.endswith(f".{kind_of(data[:16])}"):
                    continue   # not the picture its name says; left out
                (self._pictures / name).write_bytes(data)
                restored += 1
        return {"created": manifest.get("created"), "version": manifest.get("version"), "pictures": restored, "safety": str(safety)}

    @staticmethod
    def _check(file: Path) -> None:
        """The file must be a healthy TempestHome database this version can use."""
        try:
            connection = sqlite3.connect(f"file:{file.as_posix()}?mode=ro", uri=True)
        except sqlite3.Error as problem:
            raise AppError("The database in this backup cannot be read") from problem
        try:
            if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                raise AppError("The database in this backup is damaged")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version > len(STEPS):
                raise AppError("This backup was made by a newer version of TempestHome. Please update the program first.")
            if version < 1 or not {"settings", "modules", "widgets"} <= set(_tables(connection)):
                raise AppError("This is not a TempestHome database")
        except sqlite3.DatabaseError as problem:
            raise AppError("The database in this backup cannot be read") from problem
        finally:
            connection.close()

    # export and import -------------------------------------------------------------------------
    def export(self, target: str | Path) -> dict[str, Any]:
        target = Path(target)
        with self._db._lock:   # noqa: SLF001
            connection = self._db._connection   # noqa: SLF001
            tables = {}
            for table in _tables(connection):
                if table in NOT_EXPORTED:
                    continue
                columns = _columns(connection, table)
                where = " WHERE deleted_at IS NULL" if "deleted_at" in columns else ""
                tables[table] = [dict(r) for r in connection.execute(f'SELECT * FROM "{table}"{where}')]
        document = {"tempestHomeExport": 1, "version": __version__, "schema": len(STEPS),
                    "created": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "note": "All of TempestHome's data. Pictures are only in backups.", "tables": tables}
        part = target.with_name(target.name + ".part")
        part.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
        part.replace(target)
        return {"file": str(target), "rows": sum(len(rows) for rows in tables.values())}

    def import_(self, source: str | Path) -> dict[str, Any]:
        source = Path(source)
        if not source.is_file() or source.stat().st_size > LARGEST_EXPORT:
            raise AppError("This file cannot be imported")
        try:
            document = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError) as problem:
            raise AppError("This is not a TempestHome export") from problem
        if not isinstance(document, dict) or document.get("tempestHomeExport") != 1 or not isinstance(document.get("tables"), dict):
            raise AppError("This is not a TempestHome export")
        schema = document.get("schema")
        if not isinstance(schema, int) or schema > len(STEPS):
            raise AppError("This export was made by a newer version of TempestHome. Please update the program first.")
        with self._db._lock:   # noqa: SLF001
            connection = self._db._connection   # noqa: SLF001
            known = {t: _columns(connection, t) for t in _tables(connection) if t not in NOT_EXPORTED}
            plan: list[tuple[str, list[str], list[tuple]]] = []
            for table, rows in document["tables"].items():
                if table not in known or not isinstance(rows, list):
                    raise AppError(f"The export holds an unknown part: {str(table)[:40]}")
                columns = known[table]
                values = []
                for row in rows:
                    if not isinstance(row, dict) or not set(row) <= set(columns):
                        raise AppError(f"A row of “{table}” does not fit this version")
                    if any(not isinstance(v, (str, int, float, type(None))) or isinstance(v, bool) for v in row.values()):
                        raise AppError(f"A row of “{table}” holds a value of the wrong kind")
                    values.append(tuple(row.get(c) for c in columns if c in row))
                    if [c for c in columns if c in row] != [c for c in columns if c in rows[0]]:
                        raise AppError(f"The rows of “{table}” do not all have the same columns")
                used = [c for c in columns if rows and c in rows[0]]
                plan.append((table, used, values))
        safety = self._db.snapshot("before-import")
        try:
            with self._db.transaction():
                for table, used, values in plan:
                    self._db.run(f'DELETE FROM "{table}"')
                    if values:
                        marks = ", ".join("?" for _ in used)
                        cols = ", ".join(f'"{c}"' for c in used)
                        for value in values:
                            self._db.run(f'INSERT INTO "{table}" ({cols}) VALUES ({marks})', *value)
        except sqlite3.Error as problem:
            raise AppError(f"The export could not be imported, nothing was changed ({problem})") from problem
        return {"rows": sum(len(v) for _, _, v in plan), "safety": str(safety)}

    def backups(self) -> list[dict]:
        """The automatic safety copies, newest first."""
        folder = self._db.file.parent / "backups"
        if not folder.is_dir():
            return []
        files = sorted(folder.glob(f"{self._db.file.stem}-*.db"), reverse=True)
        return [{"name": f.name, "size": f.stat().st_size,
                 "at": datetime.fromtimestamp(f.stat().st_mtime).isoformat(timespec="minutes")} for f in files]
