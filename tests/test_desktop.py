"""Desktop mode: where the window goes, its settings, and switching it on and off."""

from __future__ import annotations

import sys
import unittest

from test_library import LibraryBase

from tempesthome.core.errors import AppError
from tempesthome.system import desktop

SCREENS = [{"primary": True, "device": "A", "work": (0, 0, 2505, 1440), "size": (2560, 1440), "left": 0},
           {"primary": False, "device": "B", "work": (2560, 0, 1920, 1040), "size": (1920, 1080), "left": 2560}]


class PlaceTest(unittest.TestCase):
    def test_place(self):
        self.assertEqual(desktop.place(SCREENS, 0), (0, 0, 2505, 1440))         # up to a taskbar on the right
        self.assertEqual(desktop.place(SCREENS, 1), (2560, 0, 1920, 1040))
        self.assertEqual(desktop.place(SCREENS, 7), (0, 0, 2505, 1440))         # a screen that is gone: the main one
        self.assertIsNone(desktop.place([], 0))

    def test_back_to_a_normal_window(self):
        self.assertEqual(desktop.centered(SCREENS, 1.0), ((2505 - 1400) // 2, (1440 - 920) // 2, 1400, 920))
        self.assertEqual(desktop.centered([{**SCREENS[0], "work": (0, 0, 1000, 700)}], 1.5), (0, 0, 1000, 700))
        self.assertIsNone(desktop.centered([], 1.0))

    def test_names(self):
        self.assertEqual([s["name"] for s in desktop.screen_names(SCREENS)], ["Screen 1 (main) · 2560 × 1440", "Screen 2 · 1920 × 1080"])

    @unittest.skipUnless(sys.platform == "win32", "asks Windows for the screens")
    def test_this_computer(self):
        screens = desktop.monitors()
        self.assertTrue(screens and screens[0]["primary"])
        self.assertTrue(all(s["work"][2] > 0 and s["work"][3] > 0 for s in screens))


@unittest.skipUnless(sys.platform == "win32", "desktop mode is for Windows")
class SwitchTest(unittest.TestCase):
    def test_follows_the_setting(self):
        settings = {"desktop_mode": False}
        form: list = []
        mode = desktop.Desktop(lambda: form[0] if form else None, lambda: settings)
        steps: list[str] = []
        mode._on_ui = lambda work: work()
        mode._enter, mode._leave, mode._fit = (lambda: steps.append("enter")), (lambda: steps.append("leave")), (lambda: steps.append("fit"))
        mode._keep_in_place = lambda: None
        settings["desktop_mode"] = True
        mode.apply()
        self.assertEqual(steps, [])                     # no window yet
        form.append(object())
        mode.apply()
        mode.apply()                                    # already on: only put in place
        settings["desktop_mode"] = False
        mode.apply()
        mode.apply()
        self.assertEqual(steps, ["enter", "fit", "leave"])
        self.assertFalse(mode.on)
        settings["desktop_mode"] = True
        mode.close()                                    # quitting: nothing changes any more
        mode.apply()
        self.assertEqual(steps, ["enter", "fit", "leave"])


class SettingsTest(LibraryBase):
    def test_settings(self):
        api, _, _ = self.make()
        calls: list[str] = []
        api._on_desktop = lambda: calls.append("changed")
        self.assertFalse(api._settings.get("desktop_mode"))
        api.set_setting("desktop_mode", True)
        api.set_setting("desktop_screen", 2)
        api.set_setting("time_format", "12h")            # other settings leave the window alone
        self.assertEqual(len(calls), 2)
        for key, value in [("desktop_screen", 16), ("desktop_screen", -1), ("desktop_mode", "yes"), ("desktop_side", "left")]:
            with self.assertRaises(AppError, msg=(key, value)):
                api.set_setting(key, value)
        self.assertIsInstance(api.desktop_screens(), list)


if __name__ == "__main__":
    unittest.main()
