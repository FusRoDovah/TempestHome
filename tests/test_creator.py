"""Theme Creator: presets, checks, saving (never over a built-in), history and palettes."""

from __future__ import annotations

from tempest_themes import accessibility_report, validate_theme

from test_library import LibraryBase

from tempesthome.core.errors import AppError
from tempesthome.core.presets import PRESETS


def theme_of(preset: dict, name: str) -> dict:
    return {"schemaVersion": 1, "id": preset["id"], "name": name, "version": "1.0.0", "mode": preset["mode"],
            "colors": dict(preset["colors"]), "shape": dict(preset["shape"]), "typography": dict(preset["typography"])}


class CreatorTest(LibraryBase):
    def test_presets_are_valid_and_readable(self):
        for preset in PRESETS:
            with self.subTest(preset["id"]):
                data = theme_of(preset, preset["name"])
                validate_theme(data)
                failing = [c["pair"] for c in accessibility_report(data) if not c["ok"]]
                self.assertEqual(failing, [])

    def test_check_reports_problems_and_contrast(self):
        api, _, _ = self.make()
        good = theme_of(PRESETS[0], "Mine")
        result = api.theme_check(good)
        self.assertIsNone(result["problem"])
        self.assertEqual(len(result["contrast"]), 10)
        bad = dict(good, colors=dict(good["colors"], onSurface="#1B1F26"))
        result = api.theme_check(bad)
        self.assertFalse(next(c for c in result["contrast"] if c["pair"] == "onSurface / surface")["ok"])
        self.assertIn("colors.primary", api.theme_check(dict(good, colors=dict(good["colors"], primary="blue")))["problem"])
        self.assertEqual(api.theme_check("nonsense")["contrast"], [])

    def test_saving(self):
        api, _, _ = self.make()
        # a built-in theme is never changed: saving it gives a copy
        source = api.theme_details("default")
        copy = dict(source["theme"], name="My Default", colors=dict(source["theme"]["colors"], primary="#FF00AA"))
        saved = api.theme_save(copy, motif_from="default")["saved"]
        self.assertNotEqual(saved["id"], "default")
        self.assertEqual(api.theme_details("default")["theme"]["colors"]["primary"], "#00E5FF")
        mine = api.theme_details(saved["id"])
        self.assertEqual(mine["theme"]["colors"]["primary"], "#FF00AA")
        self.assertIsNotNone(mine["motif"])
        # saving the custom theme again: same id, next version, the old one in the history
        again = dict(mine["theme"], name="My Default 2")
        again.pop("motif")
        result = api.theme_save(again)
        self.assertEqual((result["saved"]["id"], result["saved"]["version"]), (saved["id"], "1.0.1"))
        self.assertIsNone(result["motif"])
        history = api.theme_history(saved["id"])
        self.assertEqual(len(history), 1)
        old = api.theme_version(saved["id"], history[0]["version"])
        self.assertEqual(old["theme"]["name"], "My Default")
        self.assertTrue(old["motif"].lstrip().startswith("<svg"))
        # a copy of a custom theme is a new theme
        copied = api.theme_save(dict(again), copy=True)["saved"]
        self.assertNotEqual(copied["id"], saved["id"])
        # a preset from scratch, without background art
        fresh = api.theme_save(theme_of(PRESETS[3], "Sea"))["saved"]
        self.assertEqual(fresh["id"], "sea")
        with self.assertRaises(AppError):
            api.theme_save(dict(theme_of(PRESETS[0], "X"), motif={"file": "motif.svg", "opacity": 0.5}))   # no art chosen
        with self.assertRaises(AppError):
            api.theme_save(dict(theme_of(PRESETS[0], "X"), colors={"primary": "#000000"}))

    def test_palettes(self):
        api, _, _ = self.make()
        listed = api.palette_save({"name": "Neon", "colors": {"primary": "#FF00FF", "accent": "#00FFFF80"}})
        self.assertEqual(listed[0]["colors"]["accent"], "#00FFFF80")
        self.assertEqual(api.theme_creator()["palettes"][0]["name"], "Neon")
        for bad in ({"name": "x", "colors": {"primary": "pink"}}, {"name": "x", "colors": {"unknown": "#000000"}}, {"name": "", "colors": {"primary": "#000000"}}):
            with self.subTest(bad):
                with self.assertRaises(AppError):
                    api.palette_save(bad)
        self.assertEqual(api.palette_delete(listed[0]["id"]), [])


class ApplyTest(LibraryBase):
    def by_app(self, state):
        return {a["id"]: a for a in state["apps"]}

    def test_apply_targets_and_modes(self):
        api, _, _ = self.make()
        mine = api.theme_save(theme_of(PRESETS[2], "Night"))["saved"]["id"]
        api.theme_app("tempestwatch", "hotline-miami")  # an own theme for Watch
        state = api.theme_apply(mine, "home")
        self.assertEqual(self.by_app(state)["tempesthome"]["theme"], mine)
        self.assertEqual(self.by_app(state)["tempestdl"]["theme"], "default")

        api.theme_mode("global")
        state = api.theme_apply(mine, "app", "tempestdl")
        self.assertEqual(state["mode"], "global-with-overrides")  # app choices are not used in Global mode
        self.assertEqual(self.by_app(state)["tempestdl"]["theme"], mine)

        state = api.theme_apply("jura-tempest", "global-overrides")
        self.assertEqual((state["mode"], state["global"]), ("global-with-overrides", "jura-tempest"))
        self.assertEqual(self.by_app(state)["tempestwatch"]["theme"], "hotline-miami")
        self.assertEqual(self.by_app(state)["tempestplayer"]["theme"], "jura-tempest")

        state = api.theme_apply("jura-tempest", "global")
        self.assertEqual(state["mode"], "global")
        self.assertEqual(self.by_app(state)["tempestwatch"]["theme"], "jura-tempest")
        api.theme_mode("global-with-overrides")  # the own choice was kept
        self.assertEqual(self.by_app(api.themes())["tempestwatch"]["theme"], "hotline-miami")

        for bad in (("default", "everywhere"), ("nope", "home")):
            with self.assertRaises(AppError):
                api.theme_apply(*bad)

    def test_library_knows_imported_themes_dates_and_support(self):
        exported = None
        api, _, _ = self.make()
        mine = api.theme_save(theme_of(PRESETS[3], "Ocean Mine"))["saved"]["id"]
        exported = api.theme_export(mine)
        api2, _, _ = self.make(picks=[exported])
        state = api2.theme_import()
        new_id = state["imported"]["id"]
        themes = {t["id"]: t for t in state["themes"]}
        self.assertTrue(themes[new_id]["imported"])
        self.assertFalse(themes[mine]["imported"])
        self.assertIsNone(themes["default"]["changed"])
        self.assertRegex(themes[mine]["changed"], r"^\d{4}-\d\d-\d\dT")
        self.assertEqual(themes["default"]["support"]["tempesthome"], "full")
        self.assertEqual(themes["default"]["support"]["tempestread"], "full")
        state = api2.theme_delete(new_id)
        self.assertNotIn(new_id, api2._settings.get("imported_themes"))
        with self.assertRaises(AppError):
            api2.set_setting("imported_themes", [1, 2])
