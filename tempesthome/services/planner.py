"""Tasks, calendar events and reminders (spec sections 6 to 8).

Dates and times are stored as local wall-clock time of this computer ("2026-12-18T19:30"), the way
people write appointments: an appointment at 10:00 stays at 10:00 when the clocks change for summer
time. Only when a reminder is due is the time compared with the clock, again in local time.
Moments of change (created_at, done_at...) are stored in UTC.

Deleting only marks rows as deleted, so that a later synchronisation between devices can follow.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core import recurrence as R
from tempesthome.core.errors import AppError
from tempesthome.services.settings import now as utc_now
from tempesthome.storage.database import Database

PRIORITIES = (0, 1, 2, 3, 4)   # none, low, medium, high, urgent
NOTICE_WINDOW = timedelta(hours=12)  # older due things are shown in the app, not announced any more


def _rule(text: str | None) -> dict | None:
    return json.loads(text) if text else None


def _local(moment: str) -> datetime:
    return datetime.fromisoformat(moment)


class Planner:
    def __init__(self, db: Database) -> None:
        self._db = db

    # reading ---------------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        tasks = [self._task_out(r) for r in self._db.rows(
            "SELECT * FROM tasks WHERE deleted_at IS NULL ORDER BY done_at IS NOT NULL, due_date IS NULL, due_date, "
            "due_time IS NULL, due_time, priority DESC, created_at")]
        events = [self._event_out(r) for r in self._db.rows("SELECT * FROM events WHERE deleted_at IS NULL ORDER BY start")]
        reminders = [self._reminder_out(r) for r in self._db.rows(
            "SELECT * FROM reminders WHERE deleted_at IS NULL ORDER BY done_at IS NOT NULL, COALESCE(snoozed_until, at)")]
        categories = sorted({x["category"] for x in tasks + events + reminders if x["category"]}, key=str.lower)
        tag_list = sorted({t for x in tasks for t in x["tags"]}, key=str.lower)
        return {"tasks": tasks, "events": events, "reminders": reminders, "categories": categories, "tags": tag_list}

    @staticmethod
    def _task_out(r: dict) -> dict:
        rule = _rule(r["recurrence"])
        return {"id": r["id"], "title": r["title"], "notes": r["notes"], "due_date": r["due_date"], "due_time": r["due_time"],
                "priority": r["priority"], "category": r["category"], "tags": json.loads(r["tags"]),
                "parent_id": r["parent_id"], "recurrence": rule, "repeat": R.describe(rule),
                "done": r["done_at"] is not None, "done_at": r["done_at"], "created_at": r["created_at"],
                "updated_at": r["updated_at"]}

    @staticmethod
    def _event_out(r: dict) -> dict:
        rule = _rule(r["recurrence"])
        return {"id": r["id"], "title": r["title"], "notes": r["notes"], "location": r["location"], "category": r["category"],
                "all_day": bool(r["all_day"]), "start": r["start"], "end": r["end"], "recurrence": rule,
                "repeat": R.describe(rule), "skipped": json.loads(r["skipped"]), "task_id": r["task_id"]}

    @staticmethod
    def _reminder_out(r: dict) -> dict:
        rule = _rule(r["recurrence"])
        return {"id": r["id"], "title": r["title"], "notes": r["notes"], "at": r["at"], "due": r["snoozed_until"] or r["at"],
                "snoozed": r["snoozed_until"] is not None, "recurrence": rule, "repeat": R.describe(rule),
                "category": r["category"], "priority": r["priority"], "link_kind": r["link_kind"], "link_id": r["link_id"],
                "done": r["done_at"] is not None, "done_at": r["done_at"]}

    def _get(self, table: str, item_id: Any) -> dict:
        row = self._db.row(f"SELECT * FROM {table} WHERE id = ? AND deleted_at IS NULL", item_id)  # noqa: S608 - fixed names
        if row is None:
            raise AppError("This entry does not exist any more")
        return row

    # tasks --------------------------------------------------------------------------------------
    def task_save(self, data: Any) -> dict:
        if not isinstance(data, dict):
            raise AppError("Wrong task")
        title = F.text(data.get("title"), "Title", 200, required=True)
        notes = F.text(data.get("notes"), "Description", 5000)
        due_date = F.day(data.get("due_date"), "Due date")
        due_time = F.clock(data.get("due_time"), "Due time") if due_date else None
        priority = F.choice(data.get("priority", 0), "Priority", PRIORITIES)
        category = F.text(data.get("category"), "Category", 40)
        tag_list = F.tags(data.get("tags"))
        parent_id = data.get("parent_id") or None
        rule = R.check(data.get("recurrence"))
        if rule and not due_date:
            raise AppError("A repeating task needs a due date")
        if parent_id:
            parent = self._get("tasks", parent_id)
            if parent["parent_id"]:
                raise AppError("A subtask cannot have subtasks of its own")
            if rule:
                raise AppError("Subtasks repeat with their task, not on their own")
        stamp = utc_now()
        values = (title, notes, due_date, due_time, priority, category, json.dumps(tag_list), parent_id,
                  json.dumps(rule) if rule else None)
        task_id = data.get("id")
        if task_id:
            old = self._get("tasks", task_id)
            if old["parent_id"] != parent_id:
                raise AppError("A task cannot be moved to another task")
            anchor = old["anchor"] if rule and old["recurrence"] == json.dumps(rule) and old["anchor"] else due_date
            self._db.run("UPDATE tasks SET title=?, notes=?, due_date=?, due_time=?, priority=?, category=?, tags=?, parent_id=?, "
                         "recurrence=?, anchor=?, updated_at=? WHERE id=?", *values, anchor if rule else None, stamp, task_id)
        else:
            task_id = F.new_id()
            self._db.run("INSERT INTO tasks (title, notes, due_date, due_time, priority, category, tags, parent_id, recurrence, "
                         "anchor, id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         *values, due_date if rule else None, task_id, stamp, stamp)
        return self._task_out(self._get("tasks", task_id))

    def task_done(self, task_id: Any, done: bool) -> None:
        task = self._get("tasks", task_id)
        stamp = utc_now()
        with self._db.transaction():
            if done and task["done_at"] is None:
                self._db.run("UPDATE tasks SET done_at=?, updated_at=? WHERE id=?", stamp, stamp, task_id)
                if task["recurrence"] and task["due_date"]:
                    self._repeat(task, stamp)
            elif not done and task["done_at"] is not None:
                self._db.run("UPDATE tasks SET done_at=NULL, updated_at=? WHERE id=?", stamp, task_id)
                # the next repetition made when it was finished goes again, unless it was changed since
                for nxt in self._db.rows("SELECT id FROM tasks WHERE follows_id=? AND done_at IS NULL AND deleted_at IS NULL "
                                         "AND updated_at=created_at", task_id):
                    self._delete_task(nxt["id"], stamp)

    def _repeat(self, task: dict, stamp: str) -> None:
        rule = json.loads(task["recurrence"])
        anchor = date.fromisoformat(task["anchor"] or task["due_date"])
        following = R.after(anchor, rule, date.fromisoformat(task["due_date"]))
        if following is None:
            return  # the repetition has ended
        new = F.new_id()
        self._db.run("INSERT INTO tasks (id, title, notes, due_date, due_time, priority, category, tags, recurrence, anchor, "
                     "follows_id, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     new, task["title"], task["notes"], following.isoformat(), task["due_time"], task["priority"],
                     task["category"], task["tags"], task["recurrence"], anchor.isoformat(), task["id"], stamp, stamp)
        for sub in self._db.rows("SELECT * FROM tasks WHERE parent_id=? AND deleted_at IS NULL ORDER BY created_at", task["id"]):
            self._db.run("INSERT INTO tasks (id, title, notes, priority, category, tags, parent_id, created_at, updated_at) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", F.new_id(), sub["title"], sub["notes"], sub["priority"],
                         sub["category"], sub["tags"], new, stamp, stamp)

    def task_delete(self, task_id: Any) -> None:
        self._get("tasks", task_id)
        with self._db.transaction():
            self._delete_task(task_id, utc_now())

    def _delete_task(self, task_id: str, stamp: str) -> None:
        self._db.run("UPDATE tasks SET deleted_at=?, updated_at=? WHERE (id=? OR parent_id=?) AND deleted_at IS NULL",
                     stamp, stamp, task_id, task_id)
        self._db.run("UPDATE reminders SET deleted_at=?, updated_at=? WHERE link_kind='task' AND link_id=? AND deleted_at IS NULL",
                     stamp, stamp, task_id)

    # events -----------------------------------------------------------------------------------
    def event_save(self, data: Any) -> dict:
        if not isinstance(data, dict):
            raise AppError("Wrong event")
        title = F.text(data.get("title"), "Title", 200, required=True)
        all_day = bool(data.get("all_day"))
        if all_day:
            start = F.day(data.get("start"), "Start", required=True)
            end = F.day(data.get("end") or start, "End")
        else:
            start = F.moment(data.get("start"), "Start")
            end = F.moment(data.get("end") or start, "End")
        if end < start:
            raise AppError("The end is before the start")
        if (date.fromisoformat(end[:10]) - date.fromisoformat(start[:10])).days > 366:
            raise AppError("An event can last at most a year")
        rule = R.check(data.get("recurrence"))
        task_id = data.get("task_id") or None
        if task_id:
            self._get("tasks", task_id)
        values = (title, F.text(data.get("notes"), "Description", 5000), F.text(data.get("location"), "Location", 200),
                  F.text(data.get("category"), "Category", 40), int(all_day), start, end,
                  json.dumps(rule) if rule else None, task_id)
        stamp = utc_now()
        event_id = data.get("id")
        if event_id:
            self._get("events", event_id)
            self._db.run("UPDATE events SET title=?, notes=?, location=?, category=?, all_day=?, start=?, end=?, recurrence=?, "
                         "task_id=?, updated_at=? WHERE id=?", *values, stamp, event_id)
        else:
            event_id = F.new_id()
            self._db.run("INSERT INTO events (title, notes, location, category, all_day, start, end, recurrence, task_id, id, "
                         "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", *values, event_id, stamp, stamp)
        return self._event_out(self._get("events", event_id))

    def event_delete(self, event_id: Any) -> None:
        self._get("events", event_id)
        stamp = utc_now()
        with self._db.transaction():
            self._db.run("UPDATE events SET deleted_at=?, updated_at=? WHERE id=?", stamp, stamp, event_id)
            self._db.run("UPDATE reminders SET deleted_at=?, updated_at=? WHERE link_kind='event' AND link_id=? "
                         "AND deleted_at IS NULL", stamp, stamp, event_id)

    def event_skip(self, event_id: Any, day: Any) -> None:
        """Remove one occurrence of a repeating event; the others stay."""
        event = self._get("events", event_id)
        when = F.day(day, "Date", required=True)
        skipped = json.loads(event["skipped"])
        if when not in skipped:
            skipped.append(when)
        self._db.run("UPDATE events SET skipped=?, updated_at=? WHERE id=?", json.dumps(sorted(skipped)), utc_now(), event_id)

    def occurrences(self, first: Any, last: Any) -> list[dict]:
        """Every event that touches the days first..last (inclusive), repetitions expanded, in time order."""
        lo = date.fromisoformat(F.day(first, "From", required=True))
        hi = date.fromisoformat(F.day(last, "To", required=True))
        if hi < lo or (hi - lo).days > 400:
            raise AppError("Choose at most about a year")
        out = []
        for row in self._db.rows("SELECT * FROM events WHERE deleted_at IS NULL"):
            event = self._event_out(row)
            begin, finish = event["start"], event["end"]
            anchor = date.fromisoformat(begin[:10])
            span = date.fromisoformat(finish[:10]) - anchor
            for day in R.occurrences(anchor, event["recurrence"], lo - span):
                if day > hi:
                    break
                if day.isoformat() in event["skipped"]:
                    continue
                shift = day - anchor
                start = _shift(begin, shift)
                end = _shift(finish, shift)
                if date.fromisoformat(end[:10]) < lo:
                    continue
                out.append({**event, "start": start, "end": end, "day": day.isoformat(), "key": f"{event['id']}:{day}",
                            "recurring": event["recurrence"] is not None})
        out.sort(key=lambda e: (e["start"][:10], not e["all_day"], e["start"]))
        return out

    # reminders ------------------------------------------------------------------------------------
    def reminder_save(self, data: Any) -> dict:
        if not isinstance(data, dict):
            raise AppError("Wrong reminder")
        title = F.text(data.get("title"), "Title", 200, required=True)
        at = F.moment(data.get("at"), "Time")
        rule = R.check(data.get("recurrence"))
        kind = data.get("link_kind") or None
        link_id = data.get("link_id") or None
        if kind not in (None, "task", "event") or bool(kind) != bool(link_id):
            raise AppError("Wrong link")
        if kind:
            self._get("tasks" if kind == "task" else "events", link_id)
        values = (title, F.text(data.get("notes"), "Notes", 2000), at, at[:10] if rule else None, json.dumps(rule) if rule else None,
                  F.text(data.get("category"), "Category", 40), F.choice(data.get("priority", 0), "Priority", PRIORITIES),
                  kind, link_id)
        stamp = utc_now()
        reminder_id = data.get("id")
        if reminder_id:
            self._get("reminders", reminder_id)
            self._db.run("UPDATE reminders SET title=?, notes=?, at=?, anchor=?, recurrence=?, category=?, priority=?, link_kind=?, "
                         "link_id=?, snoozed_until=NULL, done_at=NULL, updated_at=? WHERE id=?", *values, stamp, reminder_id)
        else:
            reminder_id = F.new_id()
            self._db.run("INSERT INTO reminders (title, notes, at, anchor, recurrence, category, priority, link_kind, link_id, id, "
                         "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", *values, reminder_id, stamp, stamp)
        return self._reminder_out(self._get("reminders", reminder_id))

    def reminder_done(self, reminder_id: Any, now: datetime | None = None) -> None:
        """Done (or dismissed). A repeating reminder moves on to its next time after now instead."""
        row = self._get("reminders", reminder_id)
        stamp = utc_now()
        rule = _rule(row["recurrence"])
        if rule:
            now = now or datetime.now()
            at = _local(row["at"])
            anchor = date.fromisoformat(row["anchor"] or row["at"][:10])
            following = None
            for day in R.occurrences(anchor, rule, max(at.date() + timedelta(days=1), now.date())):
                candidate = datetime.combine(day, at.time())
                if candidate > now:
                    following = candidate
                    break
            if following:
                self._db.run("UPDATE reminders SET at=?, snoozed_until=NULL, updated_at=? WHERE id=?",
                             following.strftime("%Y-%m-%dT%H:%M"), stamp, reminder_id)
                return
        self._db.run("UPDATE reminders SET done_at=?, snoozed_until=NULL, updated_at=? WHERE id=?", stamp, stamp, reminder_id)

    def reminder_reopen(self, reminder_id: Any) -> None:
        self._get("reminders", reminder_id)
        self._db.run("UPDATE reminders SET done_at=NULL, updated_at=? WHERE id=?", utc_now(), reminder_id)

    def reminder_snooze(self, reminder_id: Any, minutes: Any, now: datetime | None = None) -> None:
        self._get("reminders", reminder_id)
        minutes = F.number(minutes, "Minutes", 1, 60 * 24 * 7, whole=True)
        until = (now or datetime.now()) + timedelta(minutes=minutes)
        self._db.run("UPDATE reminders SET snoozed_until=?, updated_at=? WHERE id=?", until.strftime("%Y-%m-%dT%H:%M"),
                     utc_now(), reminder_id)

    def reminder_delete(self, reminder_id: Any) -> None:
        self._get("reminders", reminder_id)
        stamp = utc_now()
        self._db.run("UPDATE reminders SET deleted_at=?, updated_at=? WHERE id=?", stamp, stamp, reminder_id)

    # notifications ----------------------------------------------------------------------------------
    def due_notices(self, now: datetime, tasks: bool = True, events: bool = True, reminders: bool = True,
                    lead_minutes: int = 10) -> list[dict]:
        """What should be announced now and was not announced before. Each thing is announced once."""
        found: list[tuple[str, dict]] = []
        oldest = now - NOTICE_WINDOW
        if reminders:
            for r in self.state()["reminders"]:
                due = _local(r["due"])
                if not r["done"] and oldest <= due <= now:
                    found.append((f"reminder:{r['id']}:{r['due']}", {"kind": "reminder", "id": r["id"], "title": r["title"],
                                  "text": r["notes"] or f"Reminder · {due:%H:%M}"}))
        if tasks:
            for t in self.state()["tasks"]:
                if t["done"] or not t["due_date"] or not t["due_time"]:
                    continue
                due = _local(f"{t['due_date']}T{t['due_time']}")
                if oldest <= due <= now:
                    found.append((f"task:{t['id']}:{t['due_date']}T{t['due_time']}", {"kind": "task", "id": t["id"],
                                  "title": t["title"], "text": f"Task due at {t['due_time']}"}))
        if events:
            for e in self.occurrences((now - timedelta(days=1)).date().isoformat(), (now + timedelta(days=1)).date().isoformat()):
                if e["all_day"]:
                    continue
                start = _local(e["start"])
                if start - timedelta(minutes=lead_minutes) <= now <= start + timedelta(minutes=15):
                    where = f" · {e['location']}" if e["location"] else ""
                    found.append((f"event:{e['id']}:{e['start']}", {"kind": "event", "id": e["id"], "title": e["title"],
                                  "text": f"Starts at {start:%H:%M}{where}"}))
        out = []
        with self._db.transaction():
            for key, notice in found:
                if self._db.run("INSERT OR IGNORE INTO notified (key, at) VALUES (?, ?)", key, utc_now()):
                    out.append(notice)
            cutoff = (datetime.now(timezone.utc) - timedelta(days=60)).isoformat(timespec="seconds")  # same form as utc_now()
            self._db.run("DELETE FROM notified WHERE at < ?", cutoff)
        return out


def _shift(moment: str, by: timedelta) -> str:
    if len(moment) == 10:
        return (date.fromisoformat(moment) + by).isoformat()
    return (datetime.fromisoformat(moment) + by).strftime("%Y-%m-%dT%H:%M")
