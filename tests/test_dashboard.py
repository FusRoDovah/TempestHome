"""Dashboard widgets: defaults per module, changes, order, layouts and the data each widget shows."""

from __future__ import annotations

from datetime import date

from test_library import LibraryBase

from tempesthome.core.errors import AppError


class DashboardTest(LibraryBase):
    def kinds(self, d: dict) -> list[str]:
        return [w["kind"] for w in d["widgets"]]

    def test_defaults_follow_enabled_modules(self):
        api, _, _ = self.make()
        api.finish_setup(["applications", "tasks"], "default", "iso", "24h")
        d = api.dashboard()
        self.assertEqual(self.kinds(d), ["welcome", "theme", "tempest-apps", "shortcuts", "today", "agenda", "reminders"])
        self.assertNotIn("finance", [a["kind"] for a in d["addable"]])
        self.assertIn("clock", [a["kind"] for a in d["addable"]])
        # switching a module on places its default widgets once; off hides them, the rows stay
        api._modules.set_enabled("finance", True)
        self.assertEqual(self.kinds(api.dashboard())[-1], "finance")
        api._modules.set_enabled("tasks", False)
        self.assertNotIn("today", self.kinds(api.dashboard()))
        api._modules.set_enabled("tasks", True)
        self.assertEqual(self.kinds(api.dashboard()).count("today"), 1)

    def test_change_order_remove_and_add(self):
        api, _, _ = self.make()
        api.finish_setup(["tasks"], "default", "iso", "24h")
        d = api.dashboard()
        ids = {w["kind"]: w["id"] for w in d["widgets"]}
        d = api.widget_update(ids["today"], size="l", config={"overdue": False})
        today = next(w for w in d["widgets"] if w["kind"] == "today")
        self.assertEqual((today["size"], today["config"]), ("l", {"overdue": False}))
        with self.assertRaises(AppError):
            api.widget_update(ids["reminders"], size="l")        # not a size of this widget
        with self.assertRaises(AppError):
            api.widget_update(ids["agenda"], config={"days": 99})
        d = api.widget_update(ids["agenda"], hidden=True)
        self.assertNotIn(ids["agenda"], d["data"])                # hidden widgets get no data
        order = [ids["reminders"], ids["welcome"]]
        d = api.widget_order(order)
        self.assertEqual(self.kinds(d)[:2], ["reminders", "welcome"])
        d = api.widget_remove(ids["theme"])
        self.assertNotIn("theme", self.kinds(d))
        self.assertIn("theme", [a["kind"] for a in d["addable"]])
        d = api.widget_add("theme")
        self.assertEqual(self.kinds(d)[-1], "theme")
        with self.assertRaises(AppError):
            api.widget_add("theme")
        with self.assertRaises(AppError):
            api.widget_add("nope")

    def test_layouts(self):
        api, _, _ = self.make()
        api.finish_setup(["tasks"], "default", "iso", "24h")
        api.widget_add("clock")
        d = api.layout_save("Mine")
        mine = next(x for x in d["layouts"] if x["name"] == "Mine")
        d = api.layout_apply("focus")
        self.assertEqual(self.kinds(d), ["welcome", "today", "agenda", "priorities", "reminders", "clock"])
        d = api.layout_apply(mine["id"])
        self.assertEqual(self.kinds(d)[-1], "clock")
        self.assertNotIn("priorities", self.kinds(d))
        d = api.layout_apply("default")
        self.assertNotIn("clock", self.kinds(d))
        with self.assertRaises(AppError):
            api.layout_delete("focus")
        d = api.layout_delete(mine["id"])
        self.assertFalse(any(x["name"] == "Mine" for x in d["layouts"]))

    def test_widget_data(self):
        api, _, _ = self.make()
        api.finish_setup(["tasks", "finance", "reading"], "default", "iso", "24h")
        iso = date.today().isoformat()
        api.task_save({"title": "Today", "due_date": iso})
        api.task_save({"title": "Old", "due_date": "2020-01-01", "priority": 4})
        api.money_save({"kind": "expense", "amount": "12.50", "day": iso, "category": "Food"})
        api._reading.records.save({"title": "Book", "status": "reading", "pages": 100, "page": 10})
        d = api.dashboard()
        by_kind = {w["kind"]: d["data"][w["id"]] for w in d["widgets"]}
        self.assertEqual([t["title"] for t in by_kind["today"]["tasks"]], ["Old", "Today"])
        self.assertEqual(by_kind["finance"]["expense"], 1250)
        self.assertEqual(by_kind["reading"]["books"][0]["title"], "Book")
        api.widget_add("priorities")
        api.widget_add("week")
        d = api.dashboard()
        by_kind = {w["kind"]: d["data"][w["id"]] for w in d["widgets"]}
        self.assertEqual([t["title"] for t in by_kind["priorities"]], ["Old"])
        self.assertEqual(len(by_kind["week"]["days"]), 7)
        self.assertTrue(any(t["title"] == "Today" for day in by_kind["week"]["days"] for t in day["tasks"]))
