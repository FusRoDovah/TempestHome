"""Backend tests. Every test uses temporary folders; GitHub is replaced by a fake, so nothing goes online."""

from __future__ import annotations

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

TMP = Path(tempfile.mkdtemp(prefix="tempesthome-test-"))
os.environ["TEMPESTHOME_PROGRAMS"] = str(TMP / "programs")
os.environ["TEMPEST_DIR"] = str(TMP / "shared")

from tempest_themes import ThemeStore  # noqa: E402

from tempesthome.api import Api  # noqa: E402
from tempesthome.core.catalog import BY_ID  # noqa: E402
from tempesthome.core.errors import AppError  # noqa: E402
from tempesthome.server import call  # noqa: E402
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
    def good_zip(self, app="TempestWatch") -> bytes:
        return make_zip({f"{app}/{app}.exe": b"MZ program", f"{app}/_internal/lib.dll": b"lib"})

    def wait(self, api, app_id):
        for _ in range(200):
            job = api._installer.job(app_id)
            if job and job["state"] in ("done", "failed"):
                return job
            time.sleep(0.02)
        self.fail("installation did not finish")

    def test_install_update_uninstall(self):
        v1, v2 = self.good_zip(), make_zip({"TempestWatch/TempestWatch.exe": b"MZ v2"})
        r1, r2 = release("TempestWatch", "1.4.0", v1), release("TempestWatch", "1.5.0", v2)
        gh = FakeGitHub({"TempestWatch": [r1]}, {r1["assets"][0]["browser_download_url"]: v1,
                                                 r2["assets"][0]["browser_download_url"]: v2})
        api = self.api(gh)
        api.app_install("tempestwatch")
        self.assertEqual(self.wait(api, "tempestwatch")["state"], "done")
        app = next(a for a in api.apps() if a["id"] == "tempestwatch")
        self.assertTrue(app["installed"] and app["managed"])
        self.assertEqual(app["version"], "1.4.0")

        gh.releases["TempestWatch"] = [r2, r1]
        checked = next(a for a in api.apps_check() if a["id"] == "tempestwatch")
        self.assertTrue(checked["update"])
        api.app_install("tempestwatch")
        self.assertEqual(self.wait(api, "tempestwatch")["state"], "done")
        exe = TMP / "programs" / "TempestWatch" / "TempestWatch.exe"
        self.assertEqual(exe.read_bytes(), b"MZ v2")
        self.assertFalse((TMP / "programs" / "TempestWatch" / "_internal").exists())  # old files gone

        api.app_uninstall("tempestwatch")
        self.assertFalse(exe.exists())

    def test_wrong_digest_is_not_installed(self):
        data = self.good_zip()
        r = release("TempestWatch", "1.5.0", data, digest="sha256:" + "0" * 64)
        api = self.api(FakeGitHub({"TempestWatch": [r]}, {r["assets"][0]["browser_download_url"]: data}))
        api.app_install("tempestwatch")
        job = self.wait(api, "tempestwatch")
        self.assertEqual(job["state"], "failed")
        self.assertIn("does not match", job["error"])
        self.assertFalse((TMP / "programs" / "TempestWatch").exists())

    def test_unsafe_zips_are_refused(self):
        app = BY_ID["tempestwatch"]
        cases = {
            "parent": {"TempestWatch/TempestWatch.exe": b"x", "TempestWatch/../../evil.dll": b"x"},
            "absolute": {"TempestWatch/TempestWatch.exe": b"x", "/evil.dll": b"x"},
            "drive": {"TempestWatch/TempestWatch.exe": b"x", "C:/evil.dll": b"x"},
            "other folder": {"TempestWatch/TempestWatch.exe": b"x", "Other/evil.dll": b"x"},
            "no program": {"TempestWatch/readme.txt": b"x"},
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
        r = release("TempestWatch", "1.5.0", data)
        r["assets"][0]["digest"] = None
        api = self.api(FakeGitHub({"TempestWatch": [r]}, {}))
        self.assertIsNone(api._installer.latest("tempestwatch", fresh=True))
        r = release("TempestWatch", "1.5.0", data)
        r["assets"][0]["browser_download_url"] = "https://example.com/TempestWatch.zip"
        api._installer._open = FakeGitHub({"TempestWatch": [r]}, {})
        self.assertIsNone(api._installer.latest("tempestwatch", fresh=True))

    def test_asset_names_and_versions(self):
        app = BY_ID["tempestdl"]
        assets = [{"name": "TempestDL-1.1.1-setup.exe"}, {"name": "TempestDL-1.1.1-windows.zip"}]
        self.assertEqual(pick_asset(app, "1.1.1", assets)["name"], "TempestDL-1.1.1-windows.zip")
        self.assertTrue(newer("1.10.0", "1.9.2"))
        self.assertFalse(newer("1.2.0", "1.2.0"))
        self.assertTrue(newer("1.0.0", None))


class ThemesTest(Base):
    def test_theme_manager_state_and_overrides(self):
        api = self.api()
        state = api.theme_global("ultrakill")
        self.assertEqual(state["global"], "ultrakill")
        self.assertEqual(len(state["themes"]), 12)
        home = next(a for a in state["apps"] if a["id"] == "tempesthome")
        self.assertEqual((home["theme"], home["compat"]["status"]), ("ultrakill", "full"))
        dl = next(a for a in state["apps"] if a["id"] == "tempestdl")
        self.assertEqual(dl["compat"]["status"], "partial")  # colours and fonts, not the background art
        player = next(a for a in state["apps"] if a["id"] == "tempestplayer")
        self.assertEqual(player["compat"]["status"], "partial")  # colours and fonts
        read = next(a for a in state["apps"] if a["id"] == "tempestread")
        self.assertEqual(read["compat"]["status"], "none")  # honest: TempestRead does not read themes yet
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
