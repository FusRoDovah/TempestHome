"""Desktop mode: where the panel goes, its settings, and opening and closing its window."""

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
        self.assertEqual(desktop.place(SCREENS, 0, "right", "narrow", 1.0), (2145, 0, 360, 1440))   # left of a taskbar on the right
        self.assertEqual(desktop.place(SCREENS, 0, "left", "wide", 1.0), (0, 0, 480, 1440))
        self.assertEqual(desktop.place(SCREENS, 1, "right", "narrow", 1.5), (2560 + 1920 - 540, 0, 540, 1040))
        self.assertEqual(desktop.place(SCREENS, 7, "left", "narrow", 1.0), (0, 0, 360, 1440))      # a screen that is gone: the main one
        self.assertEqual(desktop.place(SCREENS, 0, "left", "odd", 1.0)[2], 360)
        tiny = [{**SCREENS[0], "work": (0, 0, 300, 600)}]
        self.assertEqual(desktop.place(tiny, 0, "right", "wide", 2.0), (0, 0, 300, 600))
        self.assertIsNone(desktop.place([], 0, "right", "narrow", 1.0))

    def test_names(self):
        self.assertEqual([s["name"] for s in desktop.screen_names(SCREENS)], ["Screen 1 (main) · 2560 × 1440", "Screen 2 · 1920 × 1080"])

    @unittest.skipUnless(sys.platform == "win32", "asks Windows for the screens")
    def test_this_computer(self):
        screens = desktop.monitors()
        self.assertTrue(screens and screens[0]["primary"])
        self.assertTrue(all(s["work"][2] > 0 and s["work"][3] > 0 for s in screens))


class FakeEvent(list):
    def __iadd__(self, handler):
        self.append(handler)
        return self

    def fire(self):
        for handler in self:
            handler()


class FakeWindow:
    def __init__(self):
        self.events = type("Events", (), {})()
        self.events.shown, self.events.closed = FakeEvent(), FakeEvent()
        self.destroyed = False

    def destroy(self):
        self.destroyed = True
        self.events.closed.fire()


@unittest.skipUnless(sys.platform == "win32", "desktop mode is for Windows")
class PanelTest(unittest.TestCase):
    def test_opens_and_closes_with_the_setting(self):
        settings = {"desktop_mode": False}
        made: list[FakeWindow] = []
        panel = desktop.Desktop(lambda: made.append(FakeWindow()) or made[-1], lambda: settings)
        panel.apply()
        self.assertEqual(made, [])
        settings["desktop_mode"] = True
        panel.apply()
        panel.apply()                                   # already open: only moved
        self.assertEqual(len(made), 1)
        self.assertIs(panel.window, made[0])
        settings["desktop_mode"] = False
        panel.apply()
        self.assertTrue(made[0].destroyed)
        self.assertIsNone(panel.window)
        settings["desktop_mode"] = True
        panel.apply()
        self.assertEqual(len(made), 2)
        panel.close()                                   # TempestHome quits
        self.assertTrue(made[1].destroyed)
        panel.apply()
        self.assertEqual(len(made), 2)                  # nothing opens while quitting


class SettingsTest(LibraryBase):
    def test_settings_and_calls(self):
        api, _, _ = self.make()
        calls: list[str] = []
        opened: list[str] = []
        api._on_desktop, api._open_page = (lambda: calls.append("moved")), opened.append
        self.assertFalse(api._settings.get("desktop_mode"))
        api.set_setting("desktop_mode", True)
        api.set_setting("desktop_side", "left")
        api.set_setting("desktop_width", "wide")
        api.set_setting("desktop_screen", 2)
        api.set_setting("time_format", "12h")            # other settings leave the panel alone
        self.assertEqual(len(calls), 4)
        for key, value in [("desktop_side", "top"), ("desktop_width", 300), ("desktop_screen", 16), ("desktop_screen", -1), ("desktop_mode", "yes")]:
            with self.assertRaises(AppError, msg=(key, value)):
                api.set_setting(key, value)
        api.desktop_open("tasks")
        api.desktop_open("tempest-apps")
        self.assertEqual(opened, ["tasks", "tempest-apps"])
        for page in ("", "a b", "../x", "x" * 41, None):
            with self.assertRaises(AppError):
                api.desktop_open(page)
        self.assertIsInstance(api.desktop_screens(), list)


if __name__ == "__main__":
    unittest.main()
