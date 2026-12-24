"""Moving the TempestHome program itself (system/relocate.py). Every test uses temporary folders."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tempesthome.core.errors import AppError
from tempesthome.system import relocate


def release(folder: Path) -> Path:
    """A folder that looks like an unpacked release."""
    (folder / "_internal" / "tempesthome").mkdir(parents=True)
    (folder / relocate.EXE).write_bytes(b"MZ home")
    (folder / "_internal" / "tempesthome" / "lib.pyd").write_bytes(b"lib")
    (folder / "licenses").mkdir()
    (folder / "licenses" / "Python.txt").write_text("PSF")
    (folder / "LICENSE").write_text("GPL")
    (folder / "README.md").write_text("readme")
    return folder


class RelocateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tempesthome-relocate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = release(self.tmp / "Downloads")          # unpacked straight into a folder with other files
        (self.home / "holiday.jpg").write_bytes(b"photo")
        self.data = self.tmp / "data"
        self.data.mkdir()
        self.programs = self.tmp / "programs"
        (self.programs / "TempestRead").mkdir(parents=True)
        self.new = self.tmp / "Apps"
        self.new.mkdir()

    def check(self, folder):
        return relocate.check(folder, self.home, self.data, self.programs, registered=lambda: [])

    def test_copy_takes_only_the_release(self):
        target = self.check(self.new)
        self.assertEqual(target, self.new / "TempestHome")
        relocate.copy(self.home, target)
        self.assertEqual((target / relocate.EXE).read_bytes(), b"MZ home")
        self.assertTrue((target / "_internal" / "tempesthome" / "lib.pyd").is_file())
        self.assertTrue((target / "licenses" / "Python.txt").is_file())
        self.assertFalse((target / "holiday.jpg").exists())
        self.assertFalse((self.new / ".staging-TempestHome").exists())

    def test_removing_the_old_copy_keeps_other_files(self):
        target = self.new / "TempestHome"
        relocate.copy(self.home, target)
        self.assertTrue(relocate.remove_old(self.home, target))
        self.assertEqual([p.name for p in self.home.iterdir()], ["holiday.jpg"])

    def test_an_emptied_old_folder_goes(self):
        old = release(self.tmp / "Old" / "TempestHome")
        self.assertTrue(relocate.remove_old(old, self.new / "TempestHome"))
        self.assertFalse(old.exists())

    def test_never_removes_itself_or_a_folder_without_the_program(self):
        self.assertFalse(relocate.remove_old(self.home, self.home))
        stranger = self.tmp / "Stranger"
        (stranger / "_internal").mkdir(parents=True)
        self.assertFalse(relocate.remove_old(stranger, self.home))
        self.assertTrue((stranger / "_internal").is_dir())

    def test_refused_folders(self):
        program = self.tmp / "Game"
        program.mkdir()
        (program / "game.exe").write_bytes(b"MZ")
        taken = self.tmp / "Taken"
        (taken / "TempestHome").mkdir(parents=True)
        cases = {"inside itself": self.home / "_internal", "the data folder": self.data,
                 "inside an app": self.programs / "TempestRead", "another program's files": program,
                 "taken": taken, "missing": self.tmp / "nothing"}
        for name, folder in cases.items():
            with self.subTest(name), self.assertRaises(AppError):
                self.check(folder)
        with self.assertRaises(AppError):
            relocate.check(self.new, self.home, self.data, self.programs, registered=lambda: [("Other", self.new)])

    def test_command_line(self):
        args = ["--background", relocate.MOVED_FROM, "C:\\Old Place", relocate.AFTER, "42"]
        self.assertEqual(relocate.option(args, relocate.MOVED_FROM), "C:\\Old Place")
        self.assertEqual(relocate.option(args, relocate.AFTER), "42")
        self.assertIsNone(relocate.option(["--after"], relocate.AFTER))
        relocate.wait_for(2 ** 30)                            # no such process: returns at once

    @unittest.skipUnless(sys.platform == "win32", "Windows shortcuts")
    def test_shortcuts_follow(self):
        links = self.tmp / "Desktop"
        links.mkdir()
        long_folder = release(self.tmp / "A folder with a long name")
        old_exe, new_exe = long_folder / relocate.EXE, self.new / "TempestHome" / relocate.EXE
        relocate.copy(long_folder, new_exe.parent)
        import ctypes
        buffer = ctypes.create_unicode_buffer(32768)
        if ctypes.windll.kernel32.GetShortPathNameW(str(old_exe), buffer, len(buffer)):
            short_exe = Path(buffer.value)             # as tempfile may give it on some computers (RUNNER~1)
        else:
            short_exe = old_exe

        def make(name, target):
            env = {**os.environ, "LINK": str(links / name), "TARGET": str(target)}
            subprocess.run(["powershell.exe", "-NoProfile", "-Command",
                            "$l = (New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK); $l.TargetPath = $env:TARGET; $l.Save()"],
                           env=env, check=True, capture_output=True)

        def target_of(name):
            env = {**os.environ, "LINK": str(links / name)}
            return subprocess.run(["powershell.exe", "-NoProfile", "-Command", "(New-Object -ComObject WScript.Shell).CreateShortcut($env:LINK).TargetPath"],
                                  env=env, check=True, capture_output=True, text=True).stdout.strip()
        make("TempestHome.lnk", old_exe)
        make("Other.lnk", self.home / "holiday.jpg")
        self.assertEqual(relocate.update_shortcuts(short_exe, new_exe, [links, self.tmp / "missing"]), 1)
        same_file = relocate.long_path                       # the temporary folder itself may be a short name
        self.assertEqual(same_file(Path(target_of("TempestHome.lnk"))), same_file(new_exe))
        self.assertEqual(same_file(Path(target_of("Other.lnk"))), same_file(self.home / "holiday.jpg"))


if __name__ == "__main__":
    unittest.main()
