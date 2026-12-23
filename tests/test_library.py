"""Games, reading, learning, finance, shortcuts, pictures and what other apps share."""

from __future__ import annotations

import json
import unittest
from datetime import date
from pathlib import Path

from test_backend import TMP, Base

from tempesthome.api import Api
from tempesthome.core.errors import AppError
from tempesthome.services.finance import cents
from tempesthome.services.launcher import Launcher, check

PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 64


class FakeStart:
    def __init__(self):
        self.calls = []

    def __call__(self, args, path):
        self.calls.append((args, path))


class LibraryBase(Base):
    def make(self, picks=None, folder=None) -> tuple[Api, FakeStart, list]:
        started, browsed = FakeStart(), []
        picks = list(picks or [])
        api = Api(self.dir, themes=self.themes, choose_file=lambda what: picks.pop(0) if picks else None,
                  save_file=lambda name: str(self.dir / name), choose_folder=lambda: folder,
                  launcher=Launcher(start=started, browse=browsed.append))
        self.addCleanup(api._close)
        return api, started, browsed

    def file(self, name: str, data: bytes = b"x") -> str:
        path = self.dir / "files" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return str(path)


class GamesTest(LibraryBase):
    def test_statuses_dates_time_and_collections(self):
        api, _, _ = self.make()
        g = api.game_save({"title": "Tensura ISEKAI Chronicles", "status": "playing", "collections": "Slime, RPG", "rating": 9})["saved"]
        self.assertEqual(g["started"], date.today().isoformat())
        state = api.game_time(g["id"], 90)
        state = api.game_time(g["id"], -200)
        self.assertEqual(state["games"][0]["minutes"], 0)  # never below zero
        state = api.game_save({**g, "status": "completed"})
        self.assertEqual(state["saved"]["finished"], date.today().isoformat())
        self.assertEqual(state["collections"], ["RPG", "Slime"])
        for bad in ({"title": ""}, {"title": "x", "status": "beaten"}, {"title": "x", "rating": 11}):
            with self.assertRaises(AppError):
                api.game_save(bad)

    def test_program_needs_confirmation_once(self):
        exe = self.file("Game.exe")
        api, started, _ = self.make(picks=[exe])
        g = api.game_save({"title": "Game", "status": "backlog"})["saved"]
        with self.assertRaises(AppError):
            api.game_launch(g["id"])  # no program yet
        api.game_program(g["id"])
        answer = api.game_launch(g["id"])
        self.assertTrue(answer["confirm"])
        self.assertEqual(started.calls, [])
        answer = api.game_launch(g["id"], trust=True)
        self.assertEqual(started.calls, [([exe], None)])
        self.assertEqual(answer["games"][0]["status"], "playing")
        api.game_launch(g["id"])
        self.assertEqual(len(started.calls), 2)  # confirmed once is enough

    def test_cover_pictures_are_checked_copied_and_removed(self):
        good = self.file("cover.png", PNG)
        fake = self.file("cover2.png", b"<svg onload=alert(1)>")
        api, _, _ = self.make(picks=[good, fake])
        g = api.game_save({"title": "Game"})["saved"]
        cover = api.game_cover(g["id"])["games"][0]["cover"]
        self.assertTrue((self.dir / "images" / cover).is_file())
        with self.assertRaises(AppError):
            api.game_cover(g["id"])
        api.game_delete(g["id"])
        self.assertFalse((self.dir / "images" / cover).exists())


class ReadingTest(LibraryBase):
    def test_progress_starts_and_finishes_and_counts_for_the_goal(self):
        api, _, _ = self.make()
        api.set_setting("reading_goal", 5)
        b = api.book_save({"title": "Tensura Vol. 15", "author": "Fuse", "pages": 300, "lists": "Light novels"})["saved"]
        state = api.book_progress(b["id"], 120)
        book = state["books"][0]
        self.assertEqual((book["status"], book["progress"]), ("reading", 40))
        state = api.book_progress(b["id"], 300)
        self.assertEqual(state["books"][0]["status"], "completed")
        self.assertEqual((state["stats"]["finished"], state["stats"]["pages"], state["goal"]), (1, 300, 5))
        with self.assertRaises(AppError):
            api.book_progress(b["id"], 301)
        with self.assertRaises(AppError):
            api.set_setting("reading_goal", 5000)
        self.assertFalse(state["tempestread"]["shared"])


class LearningTest(LibraryBase):
    def test_progress_sessions_milestones_and_delete(self):
        api, _, _ = self.make()
        s = api.subject_save({"name": "Systems Programming (Rust)", "goal": "Async by spring"})["saved"]
        state = api.course_save({"subject_id": s["id"], "title": "Rust async book", "lessons": 25, "done_lessons": 17,
                                 "url": "https://rust-lang.github.io/async-book/"})
        course = state["subjects"][0]["courses"][0]
        self.assertEqual(state["subjects"][0]["progress"], 68)
        api.course_step(course["id"], 1)
        state = api.study_save({"subject_id": s["id"], "kind": "session", "minutes": 45, "day": date.today().isoformat()})
        self.assertEqual(state["totals"]["minutes_week"], 45)
        state = api.study_save({"subject_id": s["id"], "kind": "milestone", "title": "First async server"})
        m = next(e for e in state["subjects"][0]["entries"] if e["kind"] == "milestone")
        state = api.milestone_done(m["id"], True)
        self.assertEqual(state["totals"]["milestones_open"], 0)
        with self.assertRaises(AppError):
            api.course_save({"subject_id": s["id"], "title": "x", "url": "javascript:alert(1)"})
        with self.assertRaises(AppError):
            api.study_save({"subject_id": s["id"], "kind": "session"})  # minutes and date are needed
        state = api.subject_delete(s["id"])
        self.assertEqual(state["subjects"], [])
        self.assertEqual(api._learning.courses.list(), [])


class FinanceTest(LibraryBase):
    def test_amounts(self):
        for text, want in (("12,50", 1250), ("1.234,56", 123456), ("1,234.56", 123456), ("-8", 800), (12.5, 1250),
                           ("1.234", 123400), ("0.5", 50), ("€ 3,99", 399)):
            self.assertEqual(cents(text), want, text)
        for bad in ("abc", "0", 0, True, None):
            with self.assertRaises(AppError):
                cents(bad)

    def test_month_budgets_goals(self):
        api, _, _ = self.make()
        month = date.today().isoformat()[:7]
        api.money_save({"kind": "income", "amount": "4250", "day": f"{month}-01", "category": "Salary"})
        api.money_save({"kind": "expense", "amount": "1840,00", "day": f"{month}-02", "category": "Rent"})
        state = api.budget_save({"category": "rent", "amount": "2400"})
        self.assertEqual((state["income"], state["expense"], state["net"]), (425000, 184000, 241000))
        self.assertEqual(state["budgets"][0]["spent"], 184000)  # matched without regard to case
        with self.assertRaises(AppError):
            api.budget_save({"category": "Rent", "amount": "1"})
        g = api.goal_save({"name": "New PC", "target": "1500"})["goals"][0]
        state = api.goal_add(g["id"], "300")
        self.assertEqual(state["goals"][0]["saved_cents"], 30000)
        with self.assertRaises(AppError):
            api.goal_add(g["id"], "400", take=True)
        self.assertEqual(state["transactions"][0]["source"], "manual")

    def test_repeating_payments_are_entered_once(self):
        api, _, _ = self.make()
        api._finance.recurring.save({"kind": "expense", "amount": "9.99", "category": "Subscriptions", "note": "Music",
                            "anchor": "2026-01-15", "recurrence": {"freq": "monthly", "interval": 1}})
        made = api._finance.book_due(date(2026, 4, 20))
        self.assertEqual(made, 4)
        self.assertEqual(api._finance.book_due(date(2026, 4, 20)), 0)
        self.assertEqual(api._finance.book_due(date(2026, 5, 15)), 1)
        state = api.finance("2026-03")  # also enters everything up to today, without doubling the months above
        self.assertEqual([t["source"] for t in state["transactions"]], ["recurring"])
        t = date.today()
        self.assertEqual(state["count"], (t.year - 2026) * 12 + t.month - (0 if t.day >= 15 else 1))

    def test_csv_import_skips_duplicates_and_bad_lines(self):
        text = "Buchungstag;Verwendungszweck;Betrag;Kategorie\n02.12.2026;Rent;-1.840,00;Home\n03.12.2026;Salary;4.250,00;\nsoon;broken;1;\n"
        csv_file = self.file("bank.csv", text.encode("cp1252"))
        api, _, _ = self.make(picks=[csv_file, csv_file])
        state = api.finance_import("2026-12")
        self.assertEqual((state["imported"]["added"], state["imported"]["skipped"]), (2, 1))
        self.assertEqual({t["source"] for t in state["transactions"]}, {"imported"})
        self.assertEqual(state["expense"], 184000)
        again = api.finance_import("2026-12")
        self.assertEqual(again["imported"]["added"], 0)
        out = api.finance_export()
        self.assertEqual(out["count"], 2)
        self.assertIn("-1840.00", Path(out["file"]).read_text(encoding="utf-8-sig"))


class ShortcutsTest(LibraryBase):
    def test_rules_for_what_may_be_opened(self):
        with self.assertRaises(AppError):
            check("file", self.file("run.bat"))
        with self.assertRaises(AppError):
            check("program", self.file("tool.ps1"))
        with self.assertRaises(AppError):
            check("link", "file:///C:/Windows")
        with self.assertRaises(AppError):
            check("file", "relative.txt")
        self.assertEqual(check("link", "https://example.org/x"), "https://example.org/x")

    def test_program_confirmation_and_files_open_with_tempest_apps(self):
        exe = self.file("Tool.exe")
        song = self.file("song.flac")
        api, started, browsed = self.make(picks=[exe, song], folder=str(self.dir))
        api.shortcut_add("applications", "program")
        tool = api.shortcuts("applications")[0]
        self.assertEqual(tool["title"], "Tool")
        self.assertTrue(api.shortcut_open(tool["id"])["confirm"])
        self.assertEqual(started.calls, [])
        api.shortcut_open(tool["id"], trust=True)
        self.assertEqual(started.calls, [([exe], None)])
        api.shortcut_add("applications", "link", "https://github.com/FusRoDovah")
        link = next(s for s in api.shortcuts("applications") if s["kind"] == "link")
        api.shortcut_open(link["id"])
        self.assertEqual(browsed, ["https://github.com/FusRoDovah"])
        # a media file opens with TempestPlayer when it is installed
        player = self.file("TempestPlayer.exe")
        api._apps.locate("tempestplayer", player)
        api.shortcut_add("media", "file")
        media = api.shortcuts("media")[0]
        api.shortcut_open(media["id"])
        self.assertEqual(started.calls[-1], ([player, song], None))
        api.shortcut_add("media", "folder")
        self.assertEqual(len(api.shortcuts("media")), 2)
        listed = api.shortcut_move(media["id"], 1)
        self.assertEqual(listed[-1]["id"], media["id"])


class ActivityTest(LibraryBase):
    def write(self, app: str, payload) -> None:
        folder = TMP / "shared" / "activity"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{app}.json").write_text(payload if isinstance(payload, str) else json.dumps(payload), encoding="utf-8")

    def test_valid_broken_and_switched_off(self):
        api, started, _ = self.make()
        song = self.file("a.flac")
        self.write("tempestplayer", {"activityFile": 1, "app": "tempestplayer", "items": [
            {"kind": "track", "title": "Song", "subtitle": "Artist", "progress": 0.5, "at": "2026-12-18T19:00:00Z", "path": song},
            {"kind": "virus", "title": "x"}, {"kind": "track", "title": ""}, "nonsense",
            {"kind": "video", "title": "Clip", "progress": 7, "at": "yesterday"}]})
        self.write("tempestdl", "{ not json")
        self.write("tempestedit", {"activityFile": 1, "app": "tempestwatch", "items": []})
        shared = api.activity()
        player = shared["tempestplayer"]
        self.assertEqual([i["title"] for i in player["items"]], ["Song", "Clip"])
        self.assertIsNone(player["items"][1]["progress"])
        self.assertEqual(player["items"][1]["at"], "")
        self.assertFalse(shared["tempestdl"]["shared"])
        self.assertFalse(shared["tempestedit"]["shared"])  # names another app
        api.activity_open("tempestplayer", song)
        self.assertEqual(started.calls[-1], (None, song))
        with self.assertRaises(AppError):
            api.activity_open("tempestplayer", "C:\\Windows\\System32\\cmd.exe")
        api.set_setting("share_tempestplayer", False)
        self.assertEqual(api.activity(["tempestplayer"])["tempestplayer"]["items"], [])


    def test_continue_reading_widget(self):
        api, started, _ = self.make()
        api.finish_setup(["reading"], "default", "iso", "24h")
        book = self.file("Storm v2.epub")
        self.write("tempestread", {"activityFile": 1, "app": "tempestread", "updatedAt": "2026-12-23T09:00:00Z", "items": [
            {"kind": "book", "title": "Storm", "subtitle": "Volume 2 · Light novel", "progress": 0.4, "at": "2026-12-23T08:00:00Z", "path": book},
            {"kind": "book", "title": "Storm Lord", "subtitle": "3 new chapters", "progress": None, "at": "2026-12-22T08:00:00Z"}]})
        d = api.dashboard()
        widget = next(w for w in d["widgets"] if w["kind"] == "continue-reading")
        data = d["data"][widget["id"]]
        self.assertTrue(data["shared"] and data["enabled"])
        self.assertEqual([i["title"] for i in data["items"]], ["Storm", "Storm Lord"])
        api.activity_open("tempestread", book)
        self.assertEqual(started.calls[-1], (None, book))  # TempestRead is not installed here: the usual program
        api.widget_update(widget["id"], config={"count": 3})
        api.set_setting("share_tempestread", False)
        d = api.dashboard()
        self.assertEqual(d["data"][widget["id"]], {"items": [], "enabled": False, "installed": False, "shared": False})

    def test_releases_for_the_calendar(self):
        api, _, _ = self.make()
        self.write("tempestwatch", {"activityFile": 1, "app": "tempestwatch", "items": [], "releases": [
            {"kind": "episode", "title": "Show", "subtitle": "S1 E2", "at": "2026-12-24"},
            {"kind": "film", "title": "Film", "at": "2026-12-20T12:00:00Z"},
            {"kind": "episode", "title": "No zone", "at": "2026-12-22T12:00:00"},
            {"kind": "concert", "title": "Wrong kind", "at": "2026-12-22"},
            {"kind": "episode", "title": "Bad day", "at": "2026-13-40"},
            {"kind": "episode", "title": "Too late", "at": "2027-03-01"}]})
        found = api.calendar_releases("2026-12-01", "2026-12-31")
        self.assertTrue(found["shared"])
        self.assertEqual([r["title"] for r in found["items"]], ["Film", "Show"])
        self.assertEqual(found["items"][1], {"kind": "episode", "title": "Show", "subtitle": "S1 E2", "day": "2026-12-24", "time": None})
        self.assertRegex(found["items"][0]["time"], r"^\d\d:\d\d$")
        api.set_setting("calendar_releases", False)
        self.assertEqual(api.calendar_releases("2026-12-01", "2026-12-31")["items"], [])
        api.set_setting("calendar_releases", True)
        api.set_setting("share_tempestwatch", False)
        off = api.calendar_releases("2026-12-01", "2026-12-31")
        self.assertEqual((off["integration"], off["items"]), (False, []))


class PictureRouteTest(LibraryBase):
    def test_only_pictures_named_by_home_are_served(self):
        import http.client

        from tempesthome.server import Server
        api, _, _ = self.make()
        folder = self.dir / "images"
        folder.mkdir(parents=True, exist_ok=True)
        name = "0123456789abcdef0123456789abcdef.png"
        (folder / name).write_bytes(PNG)
        (folder / "secret.txt").write_text("no")
        server = Server(api, self.dir, self.dir, key="k", pictures=folder)
        server.start()
        self.addCleanup(server.close)

        def get(path):
            c = http.client.HTTPConnection("127.0.0.1", server.port)
            c.request("GET", f"/k/{path}")
            r = c.getresponse()
            return r.status, r.read()
        self.assertEqual(get(f"img/{name}"), (200, PNG))
        self.assertEqual(get("img/secret.txt")[0], 404)
        self.assertEqual(get("img/..%5Csecret.txt")[0], 404)


if __name__ == "__main__":
    unittest.main()
