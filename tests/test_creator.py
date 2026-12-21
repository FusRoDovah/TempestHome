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
