"""VRChat projects: the Creator Companion's list, the Unity Hub's files, and opening a project in its Unity version."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from test_library import FakeStart, LibraryBase

from tempesthome.api import Api
from tempesthome.core.errors import AppError
from tempesthome.services.launcher import Launcher
from tempesthome.services.vrchat import VRChatProjects, unity_matches


def write(path: Path, data, bom: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data)
    path.write_text(("\ufeff" if bom else "") + text, encoding="utf-8")


def project(root: Path, name: str, unity: str | None, packages: dict | None) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    if unity:
        write(folder / "ProjectSettings" / "ProjectVersion.txt", f"m_EditorVersion: {unity}\nm_EditorVersionWithRevision: {unity} (x)\n")
    if packages is not None:
        write(folder / "Packages" / "vpm-manifest.json", {"dependencies": {k: {"version": v} for k, v in packages.items()}, "locked": {}})
    return folder


class VRChatTest(LibraryBase):
    def setUp(self):
        super().setUp()
        root = self.dir / "vrc"
        self.vcc, self.hub, self.pf = root / "VCC", root / "Hub", root / "ProgramFiles"
        projects = root / "Projects"
        self.avatar = project(projects, "Avatar", "2022.3.22f1", {"com.vrchat.base": "3.7.1", "com.vrchat.avatars": "3.7.1", "nadena.dev.modular-avatar": "1.10.3"})
        self.world = project(projects, "World", "2022.3.6f1", {"com.vrchat.base": "3.10.6", "com.vrchat.worlds": "3.10.6"})
        self.old = project(projects, "Old", "2019.4.31f1", {"com.vrchat.avatars": "3.1.0"})
        self.plain = project(projects, "Plain", None, None)
        (self.avatar / "Library").mkdir()
        (self.avatar / "Library" / "LastSceneManagerSetup.txt").write_text("x")
        os.utime(self.avatar / "Library" / "LastSceneManagerSetup.txt", (time.time() - 3600, time.time() - 3600))
        self.exe = self.dir / "vrc" / "Unity 2022.3.22f1" / "Editor" / "Unity.exe"
        write(self.exe, "")
        hub_exe = self.pf / "Unity" / "Hub" / "Editor" / "2019.4.31f1" / "Editor" / "Unity.exe"
        write(hub_exe, "")
        write(self.vcc / "settings.json", {
            "userProjects": [str(self.avatar), str(self.world), str(self.old), str(self.plain), str(projects / "Gone"),
                             str(self.avatar).upper(), "relative\\path", 5],
            "preferredUnityEditors": {"2022": str(self.exe)}, "defaultProjectPath": str(projects)}, bom=True)
        write(self.vcc / "Repos" / "vrc-official.json", {"headers": {}, "repo": {"packages": {"com.vrchat.base": {"versions": {
            "3.10.6": {"unity": "2022.3"}, "3.9.0": {"unity": "2022.3"},
            "3.11.0-beta.1": {"unity": "6000.0"}, "3.1.0": {"unity": "2019.4"}}}}}}, bom=True)
        write(self.hub / "projects-v1.json", {"schema_version": "v1", "data": {str(self.world): {
            "path": str(self.world), "lastModified": int(time.time() * 1000), "isFavorite": True, "sizeInBytes": 123}}})
        write(self.hub / "editors-v2.json", {"data": [{"version": "2022.3.6f1", "location": [str(self.dir / "nowhere.exe")]}]})

    def service(self) -> VRChatProjects:
        return VRChatProjects(self.vcc, self.hub, self.pf)

    def test_list(self):
        state = self.service().state()
        self.assertTrue(state["vcc"])
        self.assertEqual(state["requirement"], {"sdk": "3.10.6", "unity": "2022.3"})   # the beta is not what VRChat asks for
        self.assertEqual(state["editors"], ["2022.3.22f1", "2019.4.31f1"])
        by = {p["name"]: p for p in state["projects"]}
        self.assertEqual(len(state["projects"]), 5)          # duplicates, relative paths and junk are left out
        # most recently opened first, missing folders last
        self.assertEqual([p["name"] for p in state["projects"]][:2], ["World", "Avatar"])
        self.assertEqual(state["projects"][-1]["name"], "Gone")
        a, w, o = by["Avatar"], by["World"], by["Old"]
        self.assertEqual((a["kind"], a["unity"], a["sdk"], a["editor"], a["unity_ok"], a["sdk_old"]),
                         ("avatar", "2022.3.22f1", "3.7.1", True, True, True))
        self.assertEqual([p["name"] for p in a["packages"]], ["com.vrchat.avatars", "com.vrchat.base", "nadena.dev.modular-avatar"])
        self.assertIsNotNone(a["last_opened"])
        self.assertEqual((w["kind"], w["editor"], w["favorite"], w["size"], w["sdk_old"]), ("world", False, True, 123, False))
        self.assertEqual((o["unity_ok"], o["editor"]), (False, True))
        self.assertEqual(by["Plain"]["kind"], "unknown")
        self.assertEqual((by["Gone"]["exists"], by["Gone"]["kind"]), (False, None))

    def test_without_the_vcc(self):
        state = VRChatProjects(self.dir / "none", self.dir / "none").state()
        self.assertEqual((state["vcc"], state["projects"]), (False, []))
        write(self.vcc / "settings.json", "not json")
        self.assertFalse(self.service().state()["vcc"])

    def test_open_in_its_unity(self):
        started = FakeStart()
        api = Api(self.dir, themes=self.themes, launcher=Launcher(start=started, browse=lambda u: None), vrchat=self.service())
        self.addCleanup(api._close)
        api.vrchat_open(str(self.avatar).lower())            # Windows paths compare without case
        self.assertEqual(started.calls[-1], ([str(self.exe), "-projectPath", str(self.avatar)], None))
        for path, message in ((str(self.world), "not installed"), (str(self.plain), "not known"),
                              (str(self.dir / "vrc" / "Projects" / "Gone"), "could not be found"),
                              (str(self.dir), "not in the Creator Companion"), ("", "No project")):
            with self.assertRaises(AppError) as caught:
                api.vrchat_open(path)
            self.assertIn(message, str(caught.exception))
        api.vrchat_folder(str(self.world))
        self.assertEqual(started.calls[-1], (None, str(self.world)))
        self.assertEqual(len(started.calls), 2)

    def test_widget(self):
        api = Api(self.dir, themes=self.themes, launcher=Launcher(start=FakeStart(), browse=lambda u: None), vrchat=self.service())
        self.addCleanup(api._close)
        api.finish_setup(["vrchat"], "default", "iso", "24h")
        d = api.dashboard()
        data = next(d["data"][w["id"]] for w in d["widgets"] if w["kind"] == "vrchat-projects")
        self.assertEqual((data["vcc"], data["total"]), (True, 5))
        self.assertEqual([p["name"] for p in data["projects"]], ["World", "Avatar", "Old", "Plain"])   # only existing ones

    def test_unity_matches(self):
        self.assertTrue(unity_matches("2022.3.22f1", "2022.3"))
        self.assertFalse(unity_matches("2022.30.1f1", "2022.3"))
        self.assertFalse(unity_matches("2019.4.31f1", "2022.3"))
        self.assertTrue(unity_matches(None, "2022.3"))


class FakeVrcGet:
    """Stands in for running vrc-get: records each call and answers with what the test set."""

    def __init__(self):
        self.calls: list[list[str]] = []
        self.answer = (0, "", "")

    def __call__(self, args, timeout):
        self.calls.append(args[1:])
        if args[1:] == ["--version"]:
            return 0, "vrc-get 1.9.3\n", ""
        return self.answer


class FakeInstaller:
    def __init__(self, folder: Path, releases):
        self.folder, self.releases, self.downloaded = folder, releases, []

    def fetch_json(self, url):
        self.url = url
        return self.releases

    def download(self, release, job=None):
        self.downloaded.append(release)
        file = self.folder / "download.part"
        file.write_bytes(b"MZ")
        return file


def release(tag, prerelease=False, name="x86_64-pc-windows-msvc-vrc-get.exe", host="vrc-get/vrc-get"):
    return {"tag_name": tag, "prerelease": prerelease, "draft": False, "assets": [{
        "name": name, "size": 2, "digest": "sha256:" + "a" * 64,
        "browser_download_url": f"https://github.com/{host}/releases/download/{tag}/{name}"}]}


class VrcGetTest(VRChatTest):
    def setUp(self):
        super().setUp()
        from tempesthome.services.vrcget import VrcGet
        self.run = FakeVrcGet()
        self.running: set[str] = set()
        self.installer = FakeInstaller(self.dir, [release("gui-v1.2.0"), release("v1.10.0-beta.1", True), release("v1.9.3"),
                                                  release("v1.9.9", name="other.exe"), release("v2.0.0", host="evil/vrc-get"), release("v1.9.2")])
        self.tool = VrcGet(self.installer, run=self.run, running=lambda: self.running, which=lambda name: None)
        self.api = Api(self.dir, themes=self.themes, launcher=Launcher(start=FakeStart(), browse=lambda u: None),
                       vrchat=self.service(), vrcget=self.tool)
        self.addCleanup(self.api._close)
        self.addCleanup(lambda: self.tool.own_exe().unlink(missing_ok=True))

    def install_tool(self):
        self.tool.own_exe().parent.mkdir(parents=True, exist_ok=True)
        self.tool.own_exe().write_bytes(b"MZ")

    def test_download_and_remove(self):
        self.assertFalse(self.api.vrchat()["tool"]["installed"])
        with self.assertRaises(AppError) as caught:
            self.api.vrchat_install(str(self.avatar), "gogoloco")
        self.assertIn("Download it", str(caught.exception))
        status = self.api.vrcget_check()
        self.assertEqual(status["latest"], "1.9.3")      # not ALCOM's tags, a beta, another file or another host
        self.assertIn("/repos/vrc-get/vrc-get/releases", self.installer.url)
        status = self.api.vrcget_download()
        self.assertEqual((status["installed"], status["own"], status["version"]), (True, True, "1.9.3"))
        self.assertEqual(self.tool.own_exe().read_bytes(), b"MZ")
        self.assertFalse(self.api.vrcget_remove()["installed"])
        with self.assertRaises(AppError):
            self.api.vrcget_remove()

    def test_own_install_is_used(self):
        from tempesthome.services.vrcget import VrcGet
        mine = self.dir / "winget" / "vrc-get.exe"
        write(mine, "")
        tool = VrcGet(self.installer, run=self.run, running=set, which=lambda name: str(mine))
        self.assertEqual((tool.status()["path"], tool.status()["own"]), (str(mine), False))
        with self.assertRaises(AppError):
            tool.download()
        with self.assertRaises(AppError):
            tool.remove()

    def test_packages(self):
        state = self.api.vrchat_packages(str(self.avatar))
        by = {p["name"]: p for p in state["packages"]}
        self.assertTrue(by["com.vrchat.base"]["direct"])
        write(self.avatar / "Packages" / "vpm-manifest.json", {"dependencies": {"com.vrchat.avatars": {"version": "3.7.1"},
                                                                               "nadena.dev.modular-avatar": {"version": "1.10.3"}},
            "locked": {"com.vrchat.base": {"version": "3.7.1", "dependencies": {}},
                       "com.vrchat.avatars": {"version": "3.7.1", "dependencies": {"com.vrchat.base": "3.7.1"}},
                       "nadena.dev.modular-avatar": {"version": "1.10.3", "dependencies": {"nadena.dev.ndmf": ">=1.0"}},
                       "nadena.dev.ndmf": {"version": "1.4.0", "dependencies": {}}}})
        write(self.avatar / "Packages" / "nadena.dev.ndmf" / "package.json", {"displayName": "NDMF", "version": "1.4.0"})
        state = self.api.vrchat_packages(str(self.avatar))
        by = {p["name"]: p for p in state["packages"]}
        self.assertEqual([p["name"] for p in state["packages"]][-2:], ["com.vrchat.base", "nadena.dev.ndmf"])  # direct ones first
        self.assertEqual((by["com.vrchat.base"]["needed_by"], by["com.vrchat.base"]["direct"]), (["com.vrchat.avatars"], False))
        self.assertEqual((by["nadena.dev.ndmf"]["display"], by["nadena.dev.ndmf"]["missing"]), ("NDMF", False))
        self.assertTrue(by["com.vrchat.avatars"]["missing"])

        self.install_tool()
        path = str(self.avatar)
        with self.assertRaises(AppError) as caught:
            self.api.vrchat_remove(path, "com.vrchat.base")
        self.assertIn("needed by VRChat SDK", str(caught.exception).replace("com.vrchat.avatars", "VRChat SDK"))
        with self.assertRaises(AppError):
            self.api.vrchat_remove(path, "nope.package")
        self.assertEqual(self.run.calls, [])               # nothing was asked of vrc-get
        self.api.vrchat_remove(path, "nadena.dev.modular-avatar")
        self.api.vrchat_install(path, "gogoloco")
        self.api.vrchat_upgrade(path, "nadena.dev.ndmf")
        self.api.vrchat_upgrade(path)
        changes = [c for c in self.run.calls if c != ["--version"]]
        self.assertEqual(changes, [["remove", "-y", "-p", path, "nadena.dev.modular-avatar"], ["install", "-y", "-p", path, "gogoloco"],
                                   ["upgrade", "-y", "-p", path, "nadena.dev.ndmf"], ["upgrade", "-y", "-p", path]])
        for bad in ("--yes", "-p", "a b", "", None, "x" * 300):
            with self.assertRaises(AppError):
                self.api.vrchat_install(path, bad)

    def test_outdated_and_failures(self):
        self.install_tool()
        path = str(self.avatar)
        self.run.answer = (0, json.dumps([{"package_name": "com.vrchat.avatars", "installed_version": "3.7.1", "newer_version": "3.10.7"}]), "w: warning\n")
        self.assertEqual(self.api.vrchat_outdated(path)["updates"], {"com.vrchat.avatars": "3.10.7"})
        self.assertEqual([c for c in self.run.calls if c != ["--version"]][-1], ["outdated", "--json-format", "1", "-p", path])
        self.run.answer = (0, "not json", "")
        with self.assertRaises(AppError):
            self.api.vrchat_outdated(path)
        self.run.answer = (1, "", "w: package.json not found\nno matching package not found\n")
        with self.assertRaises(AppError) as caught:
            self.api.vrchat_install(path, "com.nope")
        self.assertEqual(str(caught.exception), "vrc-get: no matching package not found")
        self.run.answer = (0, "", "")
        self.running = {"creatorcompanion.exe"}
        with self.assertRaises(AppError) as caught:
            self.api.vrchat_install(path, "gogoloco")
        self.assertIn("Close the VRChat Creator Companion", str(caught.exception))
        self.running = set()
        from unittest import mock
        with mock.patch("tempesthome.services.vrchat._locked", return_value=True), self.assertRaises(AppError) as caught:
            self.api.vrchat_install(path, "gogoloco")
        self.assertIn("in Unity first", str(caught.exception))
        with self.assertRaises(AppError):
            self.api.vrchat_install(str(self.plain), "gogoloco")      # no VRChat packages at all

    def test_package_lists(self):
        write(self.vcc / "Repos" / "vrc-curated.json", {"repo": {"id": "com.vrchat.repos.curated", "url": "https://curated", "packages": {
            "gogoloco": {"versions": {"1.8.6": {"displayName": "GoGoLoco", "author": {"name": "Franada"}}, "1.9.0-beta": {}}}}}})
        settings = json.loads((self.vcc / "settings.json").read_text(encoding="utf-8-sig"))
        user = self.vcc / "Repos" / "mine.json"
        write(user, {"repo": {"packages": {"gogoloco": {"versions": {"1.8.7": {"displayName": "GoGoLoco"}}}, "bad name!": {"versions": {"1.0.0": {}}}}}})
        settings["userRepos"] = [{"id": "my.list", "name": "Mine", "url": "https://mine.example/vpm.json", "localPath": str(user)}]
        write(self.vcc / "settings.json", settings)
        repos = self.api.vrchat_repos()
        self.assertEqual([(r["kind"], r["packages"]) for r in repos], [("official", 1), ("curated", 1), ("user", 2)])
        catalog = self.api.vrchat_catalog()
        self.assertEqual([(c["name"], c["version"], c["repo"]) for c in catalog if c["name"] == "gogoloco"], [("gogoloco", "1.8.7", "Mine")])
        self.assertFalse(any(c["name"] == "bad name!" for c in catalog))
        self.install_tool()
        for bad in ("http://plain", "https://a b", "https://mine.example/vpm.json/"):
            with self.assertRaises(AppError):
                self.api.vrchat_repo_add(bad)
        self.api.vrchat_repo_add(" https://new.example/index.json ")
        with self.assertRaises(AppError):
            self.api.vrchat_repo_remove("com.vrchat.repos.curated")
        self.api.vrchat_repo_remove("my.list")
        changes = [c for c in self.run.calls if c != ["--version"]]
        self.assertEqual(changes, [["repo", "add", "https://new.example/index.json"], ["repo", "remove", "--url", "https://mine.example/vpm.json"]])
