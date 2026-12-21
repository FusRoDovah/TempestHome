"""Backups, restoring them, export and import. A safety copy is made before data is replaced."""

from __future__ import annotations

import json
import zipfile

from test_library import PNG, LibraryBase

from tempesthome.core.errors import AppError


class DataTest(LibraryBase):
    def setup_api(self, picks=None):
        api, _, _ = self.make(picks)
        api.finish_setup(["tasks", "games"], "default", "iso", "24h")
        return api

    def titles(self, api) -> list[str]:
        return [t["title"] for t in api.planner()["tasks"]]

    def test_backup_and_restore(self):
        cover = self.file("c.png", PNG)
        api = self.setup_api([cover])
        api.task_save({"title": "Keep me"})
        game = api._games.records.save({"title": "Game"})
        api.game_cover(game["id"])
        picture = api._games.records.raw(game["id"])["cover"]
        backup = api.data_backup()
        self.assertEqual(backup["pictures"], 1)
        with zipfile.ZipFile(backup["file"]) as z:
            self.assertEqual(sorted(z.namelist()), sorted(["manifest.json", "home.db", f"images/{picture}"]))

        api.task_save({"title": "Added later"})
        (self.dir / "images" / picture).unlink()
        api._pick = lambda what: backup["file"]
        result = api.data_restore()
        self.assertEqual(self.titles(api), ["Keep me"])
        self.assertTrue((self.dir / "images" / picture).is_file())
        self.assertIn("before-restore", result["safety"])
        self.assertTrue(result["boot"]["settings"]["setup_done"])

    def test_restore_refuses_strange_files(self):
        api = self.setup_api()
        api.task_save({"title": "Untouched"})
        good = api.data_backup()["file"]
        cases = {}
        with zipfile.ZipFile(good) as z:
            manifest, db = z.read("manifest.json"), z.read("home.db")
        def make(name, entries):
            path = self.dir / name
            with zipfile.ZipFile(path, "w") as z:
                for n, data in entries.items():
                    z.writestr(n, data)
            cases[name] = path
        make("evil.zip", {"manifest.json": manifest, "home.db": db, "../evil.txt": b"x"})
        make("nodb.zip", {"manifest.json": manifest})
        make("notdb.zip", {"manifest.json": manifest, "home.db": b"not a database" * 100})
        make("newer.zip", {"manifest.json": manifest, "home.db": db})
        (self.dir / "plain.zip").write_bytes(b"no zip")
        cases["plain.zip"] = self.dir / "plain.zip"
        for name, path in cases.items():
            if name == "newer.zip":
                import sqlite3
                import tempfile
                with tempfile.TemporaryDirectory() as work:
                    f = f"{work}/home.db"
                    open(f, "wb").write(db)
                    c = sqlite3.connect(f)
                    c.execute("PRAGMA user_version = 999")
                    c.close()
                    with zipfile.ZipFile(path, "w") as z:
                        z.writestr("manifest.json", manifest)
                        z.write(f, "home.db")
            with self.subTest(name):
                api._pick = lambda what, p=path: str(p)
                with self.assertRaises(AppError):
                    api.data_restore()
        self.assertEqual(self.titles(api), ["Untouched"])

    def test_export_and_import(self):
        api = self.setup_api()
        api.task_save({"title": "Exported"})
        api.money_save({"kind": "income", "amount": "10", "day": "2026-01-02"})
        out = api.data_export()
        document = json.loads(open(out["file"], encoding="utf-8").read())
        self.assertNotIn("installs", document["tables"])
        self.assertEqual(document["tables"]["tasks"][0]["title"], "Exported")

        api.task_save({"title": "Gone after import"})
        api._pick = lambda what: out["file"]
        result = api.data_import()
        self.assertEqual(self.titles(api), ["Exported"])
        self.assertIn("before-import", result["safety"])
        self.assertEqual(api.finance("2026-01")["income"], 1000)

        bad = self.dir / "bad.json"
        for document_ in ({"tempestHomeExport": 1, "schema": 1, "tables": {"secrets": []}},
                          {"tempestHomeExport": 1, "schema": 999, "tables": {}},
                          {"tempestHomeExport": 1, "schema": 1, "tables": {"tasks": [{"title": "x", "hack": 1}]}},
                          {"tempestHomeExport": 1, "schema": 1, "tables": {"tasks": [{"title": ["x"]}]}},
                          {"something": "else"}):
            with self.subTest(document_):
                bad.write_text(json.dumps(document_), encoding="utf-8")
                api._pick = lambda what: str(bad)
                with self.assertRaises(AppError):
                    api.data_import()
        self.assertEqual(self.titles(api), ["Exported"])
