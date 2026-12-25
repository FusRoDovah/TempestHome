"""Backend tests. Every test uses temporary folders; GitHub is replaced by a fake, so nothing goes online."""

from __future__ import annotations

import errno
import hashlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

TMP = Path(tempfile.mkdtemp(prefix="tempesthome-test-"))
os.environ["TEMPESTHOME_PROGRAMS"] = str(TMP / "programs")
os.environ["TEMPEST_DIR"] = str(TMP / "shared")

from tempest_themes import ThemeStore  # noqa: E402

from tempesthome.api import Api  # noqa: E402
from tempesthome.core.catalog import BY_ID  # noqa: E402
from tempesthome.core import paths  # noqa: E402
from tempesthome.core.errors import AppError  # noqa: E402
from tempesthome.server import call  # noqa: E402
from tempesthome.services import programs_folder  # noqa: E402
from tempesthome.services.installer import Installer, check_zip, newer, pick_asset  # noqa: E402
from tempesthome.services.themes import Themes  # noqa: E402


def make_zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buf.getvalue()


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class FakeGitHub:
    """Stands in for urllib.request.urlopen."""

    def __init__(self, releases: dict[str, list], files: dict[str, bytes]):
        self.releases, self.files, self.calls = releases, files, []

    def __call__(self, request, timeout=None):
        url = request.full_url
        self.calls.append(url)
        if url.startswith("https://api.github.com/repos/"):
            repo = url.split("/")[5]
            return FakeResponse(json.dumps(self.releases.get(repo, [])).encode())
        return FakeResponse(self.files[url])


def release(app: str, version: str, data: bytes, pre: bool = False, digest: str | None = None, name: str | None = None) -> dict:
    name = name or f"{app}-{version}-windows-x64.zip"
    return {"tag_name": f"v{version}", "draft": False, "prerelease": pre, "published_at": "2026-12-01T00:00:00Z",
            "html_url": f"https://github.com/FusRoDovah/{app}/releases/tag/v{version}",
            "assets": [{"name": name, "size": len(data), "browser_download_url": f"https://github.com/FusRoDovah/{app}/releases/download/v{version}/{name}",
                        "digest": digest or "sha256:" + hashlib.sha256(data).hexdigest()}]}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(dir=TMP))
        shutil.rmtree(TMP / "programs", ignore_errors=True)
        shutil.rmtree(TMP / "shared", ignore_errors=True)
        self.themes = Themes(ThemeStore("tempesthome", TMP / "shared"))

    def api(self, opener=None) -> Api:
        api = Api(self.dir, themes=self.themes)
        if opener:
            api._installer = Installer(self.dir, api._installed, opener=opener)
        self.addCleanup(api._close)
        return api


class Boot(Base):
    def test_boot_and_defaults(self):
        b = self.api().boot()
        self.assertFalse(b["settings"]["setup_done"])
        self.assertEqual(b["theme"]["theme"]["id"], "default")
        on = [m["id"] for m in b["modules"] if m["enabled"]]
        self.assertEqual(on, ["dashboard"])

    def test_finish_setup(self):
        api = self.api()
        b = api.finish_setup(["applications", "finance"], "retrowave", "iso", "12h")
        self.assertTrue(b["settings"]["setup_done"])
        on = [m["id"] for m in b["modules"] if m["enabled"]]
        self.assertEqual(on, ["dashboard", "applications", "finance"])
        self.assertEqual(b["theme"]["theme"]["id"], "retrowave")

    def test_data_survives_restart(self):
        api = self.api()
        api.finish_setup(["applications"], "skyrim", "iso", "24h")
        api.module_move("applications", -1)
        api._close()
        again = Api(self.dir, themes=self.themes)
        self.addCleanup(again._close)
        b = again.boot()
        self.assertTrue(b["settings"]["setup_done"])
        self.assertEqual(b["modules"][0]["id"], "applications")


class ModulesTest(Base):
    def test_core_cannot_be_disabled_planned_cannot_be_enabled(self):
        import dataclasses

        from tempesthome.core import modules as M
        api = self.api()
        with self.assertRaises(AppError):
            api.module_enable("dashboard", False)
        with self.assertRaises(AppError):
            api.module_enable("nonsense", True)
        planned = dataclasses.replace(M.BY_ID["finance"], available=False)
        original = M.BY_ID["finance"]
        M.BY_ID["finance"] = planned
        self.addCleanup(M.BY_ID.__setitem__, "finance", original)
        with self.assertRaises(AppError):
            api.module_enable("finance", True)

    def test_disable_keeps_data(self):
        api = self.api()
        api.module_enable("applications", True)
        BY = BY_ID["tempestwatch"]
        exe = TMP / "w" / BY.exe
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_bytes(b"x")
        api._apps.locate("tempestwatch", str(exe))
        api.module_enable("applications", False)
        api.module_enable("applications", True)
        self.assertTrue(next(a for a in api.apps() if a["id"] == "tempestwatch")["installed"])

    def test_reset(self):
        api = self.api()
        api.module_move("applications", -1)
        mods = api.modules_reset()
        self.assertEqual(mods[0]["id"], "dashboard")
        self.assertTrue(next(m for m in mods if m["id"] == "applications")["enabled"])


class SettingsTest(Base):
    def test_validation(self):
        api = self.api()
        api.set_setting("time_format", "12h")
        for key, value in (("time_format", "13h"), ("nope", 1), ("keep_in_tray", "yes")):
            with self.subTest(key=key):
                with self.assertRaises(AppError):
                    api.set_setting(key, value)


class AppsTest(Base):
    def test_locate_requires_the_right_program(self):
        api = self.api()
        wrong = TMP / "evil.exe"
        wrong.write_bytes(b"x")
        with self.assertRaises(AppError):
            api._apps.locate("tempestdl", str(wrong))
        with self.assertRaises(AppError):
            api.app_launch("tempestdl")  # not installed
        with self.assertRaises(AppError):
            api.app_launch("C:\\Windows\\System32\\cmd.exe")  # only catalog ids

    def test_server_refuses_private_methods(self):
        api = self.api()
        self.assertFalse(call(api, "_close", {})["ok"])
        self.assertFalse(call(api, "boot", {"x": 1})["ok"])
        self.assertTrue(call(api, "boot", {})["ok"])


class InstallerTest(Base):
    def good_zip(self, app="TempestTrack") -> bytes:
        return make_zip({f"{app}/{app}.exe": b"MZ program", f"{app}/_internal/lib.dll": b"lib"})

    def wait(self, api, app_id):
        for _ in range(200):
            job = api._installer.job(app_id)
            if job and job["state"] in ("done", "failed"):
                return job
            time.sleep(0.02)
        self.fail("installation did not finish")

    def test_install_update_uninstall(self):
        v1, v2 = self.good_zip(), make_zip({"TempestTrack/TempestTrack.exe": b"MZ v2"})
        r1, r2 = release("TempestTrack", "1.4.0", v1), release("TempestTrack", "1.5.0", v2)
        gh = FakeGitHub({"TempestTrack": [r1]}, {r1["assets"][0]["browser_download_url"]: v1,
                                                 r2["assets"][0]["browser_download_url"]: v2})
        api = self.api(gh)
        api.app_install("tempestwatch")
        self.assertEqual(self.wait(api, "tempestwatch")["state"], "done")
        app = next(a for a in api.apps() if a["id"] == "tempestwatch")
        self.assertTrue(app["installed"] and app["managed"])
        self.assertEqual(app["version"], "1.4.0")

        gh.releases["TempestTrack"] = [r2, r1]
        checked = next(a for a in api.apps_check() if a["id"] == "tempestwatch")
        self.assertTrue(checked["update"])
        api.app_install("tempestwatch")
        self.assertEqual(self.wait(api, "tempestwatch")["state"], "done")
        exe = TMP / "programs" / "TempestTrack" / "TempestTrack.exe"
        self.assertEqual(exe.read_bytes(), b"MZ v2")
        self.assertFalse((TMP / "programs" / "TempestTrack" / "_internal").exists())  # old files gone

        api.app_uninstall("tempestwatch")
        self.assertFalse(exe.exists())

    def test_wrong_digest_is_not_installed(self):
        data = self.good_zip()
        r = release("TempestTrack", "1.5.0", data, digest="sha256:" + "0" * 64)
        api = self.api(FakeGitHub({"TempestTrack": [r]}, {r["assets"][0]["browser_download_url"]: data}))
        api.app_install("tempestwatch")
        job = self.wait(api, "tempestwatch")
        self.assertEqual(job["state"], "failed")
        self.assertIn("does not match", job["error"])
        self.assertFalse((TMP / "programs" / "TempestTrack").exists())

    def test_unsafe_zips_are_refused(self):
        app = BY_ID["tempestwatch"]
        cases = {
            "parent": {"TempestTrack/TempestTrack.exe": b"x", "TempestTrack/../../evil.dll": b"x"},
            "absolute": {"TempestTrack/TempestTrack.exe": b"x", "/evil.dll": b"x"},
            "drive": {"TempestTrack/TempestTrack.exe": b"x", "C:/evil.dll": b"x"},
            "other folder": {"TempestTrack/TempestTrack.exe": b"x", "Other/evil.dll": b"x"},
            "no program": {"TempestTrack/readme.txt": b"x"},
        }
        for name, entries in cases.items():
            with self.subTest(case=name):
                with zipfile.ZipFile(io.BytesIO(make_zip(entries))) as z:
                    with self.assertRaises(AppError):
                        check_zip(z, app)

    def test_prerelease_only_when_no_stable(self):
        data = self.good_zip("TempestPlayer")
        pre = release("TempestPlayer", "0.4.1", data, pre=True)
        api = self.api(FakeGitHub({"TempestPlayer": [pre]}, {}))
        rel = api._installer.latest("tempestplayer", fresh=True)
        self.assertEqual((rel.version, rel.prerelease), ("0.4.1", True))
        stable = release("TempestPlayer", "0.3.0", data)
        api._installer._open = FakeGitHub({"TempestPlayer": [pre, stable]}, {})
        rel = api._installer.latest("tempestplayer", fresh=True)
        self.assertEqual((rel.version, rel.prerelease), ("0.3.0", False))

    def test_assets_without_digest_or_from_elsewhere_are_ignored(self):
        data = self.good_zip()
        r = release("TempestTrack", "1.5.0", data)
        r["assets"][0]["digest"] = None
        api = self.api(FakeGitHub({"TempestTrack": [r]}, {}))
        self.assertIsNone(api._installer.latest("tempestwatch", fresh=True))
        r = release("TempestTrack", "1.5.0", data)
        r["assets"][0]["browser_download_url"] = "https://example.com/TempestTrack.zip"
        api._installer._open = FakeGitHub({"TempestTrack": [r]}, {})
        self.assertIsNone(api._installer.latest("tempestwatch", fresh=True))

    def test_asset_names_and_versions(self):
        app = BY_ID["tempestdl"]
        assets = [{"name": "TempestDL-1.1.1-setup.exe"}, {"name": "TempestDL-1.1.1-windows.zip"}]
        self.assertEqual(pick_asset(app, "1.1.1", assets)["name"], "TempestDL-1.1.1-windows.zip")
        self.assertTrue(newer("1.10.0", "1.9.2"))
        self.assertFalse(newer("1.2.0", "1.2.0"))
        self.assertTrue(newer("1.0.0", None))


class RenamedAppTest(Base):
    """TempestTrack was called TempestWatch: older copies and releases have that name."""

    def setUp(self):
        super().setUp()
        self.programs = TMP / "programs"
        self.old = self.programs / "TempestWatch" / "TempestWatch.exe"
        self.new = self.programs / "TempestTrack" / "TempestTrack.exe"

    good_zip, wait = InstallerTest.good_zip, InstallerTest.wait

    def app(self, api):
        return next(a for a in api.apps() if a["id"] == "tempestwatch")

    def install(self, api):
        api.app_install("tempestwatch")
        return self.wait(api, "tempestwatch")

    def with_both(self):
        v1, v2 = self.good_zip("TempestWatch"), self.good_zip("TempestTrack")
        r1, r2 = release("TempestWatch", "1.8.0", v1), release("TempestTrack", "1.9.0", v2)
        gh = FakeGitHub({"TempestTrack": [r1]}, {r["assets"][0]["browser_download_url"]: d for r, d in ((r1, v1), (r2, v2))})
        api = self.api(gh)
        self.assertEqual(self.install(api)["state"], "done")      # an older release keeps its name
        self.assertEqual((self.app(api)["path"], self.app(api)["managed"]), (str(self.old), True))
        gh.releases["TempestTrack"] = [r2, r1]
        return api

    def test_update_replaces_the_former_name(self):
        api = self.with_both()
        api._db.run("INSERT INTO shortcuts (id, module, kind, title, target, created_at, updated_at) "
                    "VALUES ('s', 'applications', 'program', 'Watch', ?, 'x', 'x')", str(self.old))
        self.assertTrue(next(a for a in api.apps_check() if a["id"] == "tempestwatch")["update"])
        self.assertEqual(self.install(api)["state"], "done")
        self.assertEqual((self.app(api)["path"], self.app(api)["version"]), (str(self.new), "1.9.0"))
        self.assertEqual(sorted(p.name for p in self.programs.iterdir()), ["TempestTrack"])
        self.assertEqual(api._db.row("SELECT target FROM shortcuts")["target"], str(self.new))
        api.app_uninstall("tempestwatch")
        self.assertFalse(self.new.parent.exists())

    def test_a_running_copy_stays(self):
        api = self.with_both()
        real = os.replace

        def busy(a, b):
            if Path(a) == self.old.parent:
                raise PermissionError("in use")
            real(a, b)
        with mock.patch("tempesthome.services.installer.os.replace", busy):
            job = self.install(api)
        self.assertEqual(job["state"], "failed")
        self.assertIn("close TempestWatch", job["error"])
        self.assertEqual(sorted(p.name for p in self.programs.iterdir()), ["TempestWatch"])
        self.assertEqual(self.app(api)["path"], str(self.old))

    def test_former_copy_is_found_located_and_removed(self):
        api = self.with_both()
        api._apps.forget("tempestwatch")
        self.assertEqual(self.app(api)["path"], str(self.old))     # found without a record
        api._apps.locate("tempestwatch", str(self.old))
        api._apps.record("tempestwatch", self.old, "1.8.0", "installed")
        api.app_uninstall("tempestwatch")
        self.assertFalse(self.old.parent.exists())


class ProgramsFolderTest(Base):
    """Choosing where Tempest apps are installed, and moving the installed ones there."""

    def setUp(self):
        super().setUp()
        self.old = TMP / "programs"
        self.new = Path(tempfile.mkdtemp(dir=TMP)) / "Apps"
        self.new.mkdir()
        self.registered = []
        real = programs_folder.installed_programs
        programs_folder.installed_programs = lambda: self.registered
        self.addCleanup(setattr, programs_folder, "installed_programs", real)
        self.addCleanup(paths.use_programs_dir, None)

    def installed(self, api, name="TempestTrack"):
        exe = self.old / name / f"{name}.exe"
        (exe.parent / "_internal").mkdir(parents=True)
        exe.write_bytes(b"MZ")
        (exe.parent / "_internal" / "lib.dll").write_bytes(b"lib")
        api._apps.record(next(a.id for a in BY_ID.values() if a.name == name), exe, "1.0.0", "installed")
        return exe

    def choose(self, api, folder):
        api._choose_folder = lambda: str(folder)
        return api.programs_folder_choose()

    def test_move_and_back(self):
        api = self.api()
        exe = self.installed(api)
        (self.old / "vrc-get").mkdir()
        (self.old / "vrc-get" / "vrc-get.exe").write_bytes(b"MZ")
        api._db.run("INSERT INTO shortcuts (id, module, kind, title, target, created_at, updated_at) VALUES "
                    "('s1', 'applications', 'program', 'Watch', ?, 'x', 'x')", str(exe))
        plan = self.choose(api, self.new)
        self.assertEqual(plan["moves"], ["TempestTrack", "vrc-get"])
        self.assertTrue(exe.exists())                                   # nothing changed yet
        result = api.programs_folder_move()
        self.assertEqual(result["moved"], ["TempestTrack", "vrc-get"])
        self.assertTrue(result["folders"]["programsChosen"])
        moved = self.new / "TempestTrack" / "TempestTrack.exe"
        self.assertEqual(moved.read_bytes(), b"MZ")
        self.assertTrue((self.new / "TempestTrack" / "_internal" / "lib.dll").is_file())
        self.assertFalse(self.old.exists())                             # emptied, so removed
        app = next(a for a in api.apps() if a["id"] == "tempestwatch")
        self.assertEqual(Path(app["path"]), moved)
        self.assertTrue(app["managed"])                                 # still Home's own install
        self.assertEqual(api._vrcget.own_exe(), self.new / "vrc-get" / "vrc-get.exe")
        self.assertEqual(Path(api._db.value("SELECT target FROM shortcuts WHERE id = 's1'")), moved)
        self.assertEqual(Path(self.api().boot()["folders"]["programs"]), self.new)   # remembered

        api.programs_folder_choose(default=True)
        result = api.programs_folder_move()
        self.assertFalse(result["folders"]["programsChosen"])
        self.assertTrue(exe.is_file())
        self.assertFalse((self.dir / programs_folder.FILE).exists())

    def test_nothing_installed_only_remembers(self):
        api = self.api()
        self.assertEqual(self.choose(api, self.new)["moves"], [])
        api.programs_folder_move()
        self.assertEqual(programs_folder.load(self.dir), self.new)

    def test_the_backup_does_not_carry_the_folder(self):
        api = self.api()
        self.choose(api, self.new)
        api.programs_folder_move()
        self.assertNotIn("programs", json.dumps(api._settings.all()))

    def test_refused_folders(self):
        api = self.api()
        self.installed(api)
        cases = {
            "inside an app": self.old / "TempestTrack" / "_internal",
            "the data folder": self.dir,
            "the same folder": self.old,
        }
        program = Path(tempfile.mkdtemp(dir=TMP))
        (program / "Other.exe").write_bytes(b"MZ")
        cases["another program's files"] = program
        registered = Path(tempfile.mkdtemp(dir=TMP)) / "Some App"
        (registered / "data").mkdir(parents=True)
        self.registered = [("Some App", registered)]
        cases["another app's folder"] = registered / "data"
        taken = Path(tempfile.mkdtemp(dir=TMP))
        (taken / "TempestTrack").mkdir()
        cases["a folder of that name"] = taken
        cases["missing"] = TMP / "does-not-exist"
        for name, folder in cases.items():
            with self.subTest(name), self.assertRaises(AppError):
                self.choose(api, folder)
        with self.assertRaises(AppError):
            api.programs_folder_move()                                  # nothing was chosen
        self.assertTrue((self.old / "TempestTrack" / "TempestTrack.exe").is_file())

    def test_a_running_app_stops_the_move_before_anything_changes(self):
        api = self.api()
        self.installed(api, "TempestTrack")
        self.installed(api, "TempestRead")

        def rename(a, b):
            if a.name == "TempestTrack":
                raise PermissionError("in use")
            os.replace(a, b)
        names = programs_folder.present(self.old)
        with self.assertRaises(AppError) as caught:
            programs_folder.move(self.old, self.new, names, rename=rename)
        self.assertIn("close TempestTrack", str(caught.exception))
        self.assertEqual(sorted(p.name for p in self.old.iterdir()), ["TempestRead", "TempestTrack"])
        self.assertEqual(list(self.new.iterdir()), [])

    def test_an_interrupted_move_is_recovered(self):
        api = self.api()
        self.installed(api)
        os.replace(self.old / "TempestTrack", self.old / ".moving-TempestTrack")
        self.assertEqual(self.choose(api, self.new)["moves"], ["TempestTrack"])

    def test_another_drive_is_copied(self):
        api = self.api()
        self.installed(api)

        def rename(a, b):
            if not programs_folder.inside(b, a.parent):                # leaving the old drive
                raise OSError(errno.EXDEV, "other drive")
            os.replace(a, b)
        programs_folder.move(self.old, self.new, ["TempestTrack"], rename=rename)
        self.assertTrue((self.new / "TempestTrack" / "_internal" / "lib.dll").is_file())
        self.assertFalse(self.old.exists())

    def test_a_failure_while_moving_puts_everything_back(self):
        api = self.api()
        self.installed(api, "TempestTrack")
        self.installed(api, "TempestRead")
        names = programs_folder.present(self.old)
        last = names[-1]

        def rename(a, b):
            if a.name == f".moving-{last}" and programs_folder.inside(b, self.new):
                raise OSError(errno.ENOSPC, "disk full")
            os.replace(a, b)
        with self.assertRaises(AppError) as caught:
            programs_folder.move(self.old, self.new, names, rename=rename)
        self.assertIn("Nothing was changed", str(caught.exception))
        self.assertEqual(sorted(p.name for p in self.old.iterdir()), sorted(names))
        self.assertEqual(list(self.new.iterdir()), [])

    def test_no_installing_while_moving(self):
        api = self.api()
        with api._installer.hold():
            with self.assertRaises(AppError):
                api.app_install("tempestwatch")
            with self.assertRaises(AppError):
                api._installer.uninstall("tempestwatch", TMP / "programs" / "TempestTrack" / "TempestTrack.exe")
        with api._vrcget.hold(), self.assertRaises(AppError), api._vrcget.hold():
            pass


class HomeUpdateTest(Base):
    """TempestHome updating itself: the check, and the download up to the hand-over (system/relocate.py)."""

    def setUp(self):
        super().setUp()
        import tempesthome.api as api_module
        self.module = api_module
        self.home = Path(tempfile.mkdtemp(dir=TMP)) / "TempestHome"
        self.home.mkdir()
        real_home, real_start = api_module.home_dir, api_module.relocate.start_update
        self.addCleanup(setattr, api_module, "home_dir", real_home)
        self.addCleanup(setattr, api_module.relocate, "start_update", real_start)
        self.started = []
        api_module.relocate.start_update = lambda new, home: self.started.append((new, home))

    def github(self, version):
        data = make_zip({"TempestHome/TempestHome.exe": b"MZ new", "TempestHome/_internal/base.dll": b"dll",
                         "TempestHome/LICENSE": b"GPL"})
        r = release("TempestHome", version, data)
        return FakeGitHub({"TempestHome": [r]}, {r["assets"][0]["browser_download_url"]: data})

    def test_check_asks_once_and_only_when_allowed(self):
        gh = self.github("99.0.0")
        api = self.api(gh)
        status = api.home_update_status()                      # run from source: no automatic check
        self.assertFalse(status["possible"])
        self.assertEqual(gh.calls, [])
        self.module.home_dir = lambda: self.home
        api._settings.set("update_check", False)
        api.home_update_status()
        self.assertEqual(gh.calls, [])                         # switched off
        api._settings.set("update_check", True)
        status = api.home_update_status()
        self.assertTrue(status["update"])
        self.assertEqual(status["latest"]["version"], "99.0.0")
        api.home_update_status()
        self.assertEqual(len(gh.calls), 1)                     # once per start
        api.home_update_status(fresh=True)
        self.assertEqual(len(gh.calls), 2)                     # the button always asks

    def test_older_or_same_version_is_no_update(self):
        from tempesthome import __version__
        api = self.api(self.github(__version__))
        self.assertFalse(api.home_update_status(fresh=True)["update"])
        with self.assertRaises(AppError):
            self.module.home_dir = lambda: self.home
            api.home_update()

    def test_update_downloads_unpacks_and_hands_over(self):
        self.module.home_dir = lambda: self.home
        api = self.api(self.github("99.0.0"))
        api.home_update_status(fresh=True)
        api.home_update()
        for _ in range(200):
            job = api.home_update_job()
            if job["state"] in ("done", "failed"):
                break
            time.sleep(0.02)
        self.assertEqual(job["state"], "done", job["error"])
        new = self.dir / "update" / "TempestHome"
        self.assertEqual((new / "TempestHome.exe").read_bytes(), b"MZ new")
        self.assertEqual(self.started, [(new, self.home)])
        self.assertFalse(list((self.dir / "downloads").glob("*.zip")))    # the download is not kept
        with self.assertRaises(AppError):
            api.app_install("tempesthome")                    # Home is never installed like an app

    def test_update_notes_are_told_once(self):
        api = self.api()
        api._update_note = "updated"
        self.assertEqual(api.boot()["updateNote"], "updated")
        self.assertIsNone(api.boot()["updateNote"])


class ThemesTest(Base):
    def test_theme_manager_state_and_overrides(self):
        api = self.api()
        state = api.theme_global("ultrakill")
        self.assertEqual(state["global"], "ultrakill")
        self.assertEqual(len(state["themes"]), 12)
        home = next(a for a in state["apps"] if a["id"] == "tempesthome")
        self.assertEqual((home["theme"], home["compat"]["status"]), ("ultrakill", "full"))
        # every Tempest app shows every part of a theme
        self.assertEqual({a["id"]: a["compat"]["status"] for a in state["apps"]}, {a["id"]: "full" for a in state["apps"]})
        state = api.theme_app("tempestdl", "skyrim")
        dl = next(a for a in state["apps"] if a["id"] == "tempestdl")
        self.assertEqual((dl["theme"], dl["follows"]), ("skyrim", False))
        self.assertEqual(api.theme_current()["theme"]["id"], "ultrakill")

    def test_watcher_counts_changes_from_other_apps(self):
        api = self.api()
        api._watcher = None
        seen = []
        api._start(on_theme=lambda: seen.append(1))
        api._watcher.interval = 0.05
        time.sleep(0.2)
        ThemeStore("tempestdl", TMP / "shared").set_global("retrowave")
        for _ in range(60):
            if seen:
                break
            time.sleep(0.05)
        self.assertTrue(seen)
        self.assertEqual(api.theme_current()["theme"]["id"], "retrowave")

    def test_cannot_delete_used_or_builtin(self):
        api = self.api()
        with self.assertRaises(AppError):
            api.theme_delete("default")


if __name__ == "__main__":
    unittest.main()
