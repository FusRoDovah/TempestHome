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
