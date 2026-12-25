"""Start menu entries (system/startmenu.py). The Start menu here is a temporary folder."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_backend
from tempesthome import api as api_module
from tempesthome.api import Api
from tempesthome.core import paths
from tempesthome.core.errors import AppError
from tempesthome.services import programs_folder
from tempesthome.system import startmenu
from tempesthome.system.startmenu import StartMenu


@unittest.skipUnless(sys.platform == "win32", "Windows shortcuts")
class StartMenuTest(test_backend.Base):
    def setUp(self):
        super().setUp()
        self.menu = Path(tempfile.mkdtemp(dir=test_backend.TMP))
        self.links = self.menu / startmenu.FOLDER
        self.programs = test_backend.TMP / "programs"

    def api(self):
        api = Api(self.dir, themes=self.themes, start_menu=StartMenu(self.dir, self.menu))
        self.addCleanup(api._close)
        return api

    def program(self, name="TempestTrack", root=None):
        exe = (root or self.programs) / name / f"{name}.exe"
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"MZ")
        return exe

    def names(self):
        return sorted(p.name for p in self.links.iterdir()) if self.links.exists() else []

    def target(self, name="TempestTrack"):
        return startmenu.read_link(self.links / f"{name}.lnk")

    def assertPoints(self, exe, name="TempestTrack"):
        self.assertTrue(self.target(name).samefile(exe))

    def test_comes_and_goes_with_the_app(self):
        api = self.api()
        exe = self.program()
        api._installed("tempestwatch", exe, "1.0.0")
        self.assertEqual(self.names(), ["TempestTrack.lnk"])
        self.assertPoints(exe)
        api.app_uninstall("tempestwatch")
        self.assertFalse(self.links.exists())

    def test_a_renamed_app(self):
        former = self.program("TempestWatch")
        StartMenu(self.dir, self.menu).sync({"TempestWatch": (former, "")})
        api = self.api()
        api._sync_start_menu()
        self.assertEqual(self.names(), ["TempestTrack.lnk"])
        self.assertPoints(former)
        exe = self.program()
        api._installed("tempestwatch", exe, "1.9.0")
        self.assertEqual(self.names(), ["TempestTrack.lnk"])
        self.assertPoints(exe)

    def test_located_apps_get_none(self):
        api = self.api()
        exe = self.program(root=self.dir / "Elsewhere")
        api._apps.locate("tempestwatch", str(exe))
        self.assertTrue(api._sync_start_menu())
        self.assertEqual(self.names(), [])

    def test_the_switch(self):
        api = self.api()
        self.program()                                     # installed before, not recorded any more
        api._sync_start_menu()
        self.assertEqual(self.names(), ["TempestTrack.lnk"])
        api.set_setting("start_menu", False)
        self.assertEqual(self.names(), [])
        api.set_setting("start_menu", True)
        self.assertEqual(self.names(), ["TempestTrack.lnk"])

    def test_the_switch_stays_when_it_fails(self):
        api = self.api()
        with mock.patch.object(api._start_menu, "sync", side_effect=OSError), self.assertRaises(AppError), \
                self.assertLogs("tempesthome.api", "ERROR"):
            api.set_setting("start_menu", False)
        self.assertTrue(api._settings.get("start_menu"))

    def test_follows_a_move(self):
        new = Path(tempfile.mkdtemp(dir=test_backend.TMP))
        self.addCleanup(paths.use_programs_dir, None)
        api = self.api()
        api._installed("tempestwatch", self.program(), "1.0.0")
        api._choose_folder = lambda: str(new)
        with mock.patch.object(programs_folder, "installed_programs", lambda: []):
            api.programs_folder_choose()
            api.programs_folder_move()
        self.assertPoints(new / "TempestTrack" / "TempestTrack.exe")

    def test_home_itself(self):
        api = self.api()
        home = self.program("TempestHome", self.dir)
        with mock.patch.object(api_module, "home_dir", lambda: home.parent):
            api._sync_start_menu()
        self.assertPoints(home, "TempestHome")
        api._sync_start_menu()                             # run from source: the installed program's entry stays
        self.assertEqual(self.names(), ["TempestHome.lnk"])
        home.unlink()
        api._sync_start_menu()                             # ... until that program is gone
        self.assertEqual(self.names(), [])

    def test_a_deleted_entry_stays_away(self):
        menu = StartMenu(self.dir, self.menu)
        menu.sync({"TempestTrack": (self.program(), "")})
        (self.links / "TempestTrack.lnk").unlink()
        menu.sync({"TempestTrack": (self.program(), "")})
        menu.sync({"TempestTrack": (self.program(root=self.dir), "")})
        self.assertEqual(self.names(), [])

    def test_other_entries_are_left_alone(self):
        menu = StartMenu(self.dir, self.menu)
        self.links.mkdir()
        other = self.program(root=self.dir)
        startmenu.write_link(self.links / "TempestTrack.lnk", other, "mine")
        startmenu.write_link(self.links / "Notes.lnk", other, "mine")
        menu.sync({"TempestTrack": (self.program(), "")})
        self.assertPoints(other)
        menu.sync({})
        self.assertEqual(self.names(), ["Notes.lnk", "TempestTrack.lnk"])
        other.unlink()                                     # a dead entry is taken over
        menu.sync({"TempestTrack": (self.program(), "")})
        self.assertPoints(self.programs / "TempestTrack" / "TempestTrack.exe")

    def test_any_characters_in_the_path(self):
        exe = self.program(root=self.dir / "Spiele & Töne 音楽 Ω")
        StartMenu(self.dir, self.menu).sync({"TempestTrack": (exe, "Tracks anime")})
        self.assertPoints(exe)

    def test_a_damaged_record(self):
        for text in ("[]", "{", '{"..\\\\..\\\\x": "C:\\\\y"}'):
            with self.subTest(text):
                (self.dir / startmenu.FILE).write_text(text)
                StartMenu(self.dir, self.menu).sync({})


if __name__ == "__main__":
    unittest.main()
