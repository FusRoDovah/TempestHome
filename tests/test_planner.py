"""Tasks, calendar and reminders: repetition, notifications and keeping data."""

from __future__ import annotations

import unittest
from datetime import date, datetime

from test_backend import Base

from tempesthome.api import Api
from tempesthome.core import recurrence as R
from tempesthome.core.errors import AppError


class RecurrenceTest(unittest.TestCase):
    def test_monthly_on_the_31st_keeps_its_day(self):
        rule = R.check({"freq": "monthly", "interval": 1})
        days = list(R.occurrences(date(2026, 1, 31), rule))[:4]
        self.assertEqual(days, [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)])

    def test_until_count_and_start(self):
        weekly = R.check({"freq": "weekly", "interval": 2, "until": "2026-02-01"})
        self.assertEqual(list(R.occurrences(date(2026, 1, 1), weekly)), [date(2026, 1, 1), date(2026, 1, 15), date(2026, 1, 29)])
        daily = R.check({"freq": "daily", "interval": 1, "count": 3})
        self.assertEqual(list(R.occurrences(date(2026, 1, 1), daily, date(2026, 1, 2))), [date(2026, 1, 2), date(2026, 1, 3)])
        self.assertEqual(R.after(date(2026, 1, 1), daily, date(2026, 1, 3)), None)
        yearly = R.check({"freq": "yearly", "interval": 1})
        self.assertEqual(R.after(date(2024, 2, 29), yearly, date(2024, 2, 29)), date(2025, 2, 28))
        self.assertEqual(R.nth(date(2024, 2, 29), yearly, 4), date(2028, 2, 29))

    def test_far_start_is_found_quickly(self):
        daily = R.check({"freq": "daily", "interval": 1})
        self.assertEqual(next(R.occurrences(date(2000, 1, 1), daily, date(2026, 6, 1))), date(2026, 6, 1))

    def test_wrong_rules(self):
        for bad in ({"freq": "hourly"}, {"freq": "daily", "interval": 0}, {"freq": "daily", "until": "soon"}, "daily"):
            with self.assertRaises(AppError):
                R.check(bad)
        self.assertIsNone(R.check(None))


class TasksTest(Base):
    def test_create_edit_subtasks_done_and_delete(self):
        api = self.api()
        t = api.task_save({"title": " Pay rent ", "priority": 3, "due_date": "2026-12-20", "due_time": "18:00",
                           "category": "Home", "tags": "money, Money, monthly"})["saved"]
        self.assertEqual((t["title"], t["tags"]), ("Pay rent", ["money", "monthly"]))
        sub = api.task_save({"title": "Transfer", "parent_id": t["id"]})["saved"]
        with self.assertRaises(AppError):
            api.task_save({"title": "Deeper", "parent_id": sub["id"]})
        state = api.task_save({**t, "title": "Pay the rent"})
        self.assertEqual(next(x for x in state["tasks"] if x["id"] == t["id"])["title"], "Pay the rent")
        self.assertEqual(state["categories"], ["Home"])
        state = api.task_done(t["id"], True)
        self.assertTrue(next(x for x in state["tasks"] if x["id"] == t["id"])["done"])
        state = api.task_delete(t["id"])
        self.assertEqual(state["tasks"], [])  # the subtask goes with its task

    def test_wrong_values_are_refused(self):
        api = self.api()
        for bad in ({"title": ""}, {"title": "x", "priority": 9}, {"title": "x", "due_date": "2026-02-30"},
                    {"title": "x", "due_date": "2026-01-01", "due_time": "25:00"},
                    {"title": "x", "recurrence": {"freq": "daily", "interval": 1}}, {"title": "x" * 201}):
            with self.assertRaises(AppError):
                api.task_save(bad)

    def test_repeating_task_makes_the_next_one_and_reopening_takes_it_back(self):
        api = self.api()
        t = api.task_save({"title": "Report", "due_date": "2026-01-31", "recurrence": {"freq": "monthly", "interval": 1}})["saved"]
        api.task_save({"title": "Gather numbers", "parent_id": t["id"]})
        state = api.task_done(t["id"], True)
        open_tasks = [x for x in state["tasks"] if not x["done"] and not x["parent_id"]]
        self.assertEqual([x["due_date"] for x in open_tasks], ["2026-02-28"])
        nxt = open_tasks[0]
        self.assertEqual([x["title"] for x in state["tasks"] if x["parent_id"] == nxt["id"]], ["Gather numbers"])
        state = api.task_done(nxt["id"], True)
        self.assertIn("2026-03-31", [x["due_date"] for x in state["tasks"] if not x["done"]])  # the 31st again
        state = api.task_done(nxt["id"], False)
        self.assertEqual(sorted(x["due_date"] for x in state["tasks"] if not x["parent_id"]), ["2026-01-31", "2026-02-28"])


class CalendarTest(Base):
    def test_events_repeat_skip_and_span_days(self):
        api = self.api()
        e = api.event_save({"title": "Study", "start": "2026-12-01T19:30", "end": "2026-12-01T20:30",
                            "recurrence": {"freq": "weekly", "interval": 1}})["saved"]
        api.event_save({"title": "Trip", "all_day": True, "start": "2026-11-30", "end": "2026-12-02"})
        days = api.calendar("2026-12-01", "2026-12-31")
        self.assertEqual([x["day"] for x in days if x["title"] == "Study"], ["2026-12-01", "2026-12-08", "2026-12-15", "2026-12-22", "2026-12-29"])
        self.assertEqual([x["start"] for x in days if x["title"] == "Trip"], ["2026-11-30"])  # started before, still shown
        api.event_skip(e["id"], "2026-12-15")
        days = api.calendar("2026-12-01", "2026-12-31")
        self.assertNotIn("2026-12-15", [x["day"] for x in days if x["title"] == "Study"])
        self.assertEqual(next(x for x in days if x["day"] == "2026-12-22")["end"], "2026-12-22T20:30")

    def test_wrong_events(self):
        api = self.api()
        with self.assertRaises(AppError):
            api.event_save({"title": "Back", "start": "2026-12-02T10:00", "end": "2026-12-01T10:00"})
        with self.assertRaises(AppError):
            api.calendar("2026-01-01", "2028-01-01")


class RemindersTest(Base):
    def test_snooze_done_and_repeating(self):
        api = self.api()
        planner = api._planner
        r = api.reminder_save({"title": "Water plants", "at": "2026-12-18T08:00",
                               "recurrence": {"freq": "daily", "interval": 1}})["saved"]
        planner.reminder_snooze(r["id"], 15, now=datetime(2026, 12, 18, 8, 1))
        self.assertEqual(api.planner()["reminders"][0]["due"], "2026-12-18T08:16")
        planner.reminder_done(r["id"], now=datetime(2026, 12, 20, 9, 0))  # missed two days
        again = api.planner()["reminders"][0]
        self.assertEqual((again["due"], again["done"]), ("2026-12-21T08:00", False))
        once = api.reminder_save({"title": "Call", "at": "2026-12-18T10:00"})["saved"]
        planner.reminder_done(once["id"])
        self.assertTrue(next(x for x in api.planner()["reminders"] if x["id"] == once["id"])["done"])
        api.reminder_reopen(once["id"])
        self.assertFalse(next(x for x in api.planner()["reminders"] if x["id"] == once["id"])["done"])

    def test_links_and_deleting_the_linked_task(self):
        api = self.api()
        t = api.task_save({"title": "Taxes"})["saved"]
        api.reminder_save({"title": "Start taxes", "at": "2026-12-18T10:00", "link_kind": "task", "link_id": t["id"]})
        with self.assertRaises(AppError):
            api.reminder_save({"title": "x", "at": "2026-12-18T10:00", "link_kind": "task", "link_id": "missing"})
        self.assertEqual(api.task_delete(t["id"])["reminders"], [])

    def test_notices_once_and_only_recent(self):
        api = self.api()
        api.module_enable("tasks", True)
        planner = api._planner
        api.reminder_save({"title": "Old", "at": "2026-12-17T08:00"})
        api.reminder_save({"title": "Now", "at": "2026-12-18T09:00"})
        api.task_save({"title": "Due", "due_date": "2026-12-18", "due_time": "09:30"})
        api.event_save({"title": "Meeting", "start": "2026-12-18T10:05", "end": "2026-12-18T11:00", "location": "Office"})
        at = datetime(2026, 12, 18, 10, 0)
        notices = planner.due_notices(at, lead_minutes=10)
        self.assertEqual(sorted(n["title"] for n in notices), ["Due", "Meeting", "Now"])
        self.assertIn("Office", next(n for n in notices if n["kind"] == "event")["text"])
        self.assertEqual(planner.due_notices(at), [])  # never twice
        self.assertEqual(planner.due_notices(at, reminders=False, tasks=False, events=False), [])

    def test_notices_follow_settings_and_module(self):
        api = self.api()
        api._planner.reminder_save({"title": "Now", "at": datetime.now().strftime("%Y-%m-%dT%H:%M")})
        self.assertEqual(api._notices(), [])  # module off
        api.module_enable("tasks", True)
        api.set_setting("notify_reminders", False)
        self.assertEqual(api._notices(), [])
        api.set_setting("notify_reminders", True)
        self.assertEqual([n["title"] for n in api._notices()], ["Now"])

    def test_planner_data_survives_restart_and_module_switch(self):
        api = self.api()
        api.module_enable("tasks", True)
        api.task_save({"title": "Keep me"})
        api.module_enable("tasks", False)
        api._close()
        again = Api(self.dir, themes=self.themes)
        self.addCleanup(again._close)
        again.module_enable("tasks", True)
        self.assertEqual([t["title"] for t in again.planner()["tasks"]], ["Keep me"])


if __name__ == "__main__":
    unittest.main()
