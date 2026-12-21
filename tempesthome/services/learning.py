"""Learning organisation (spec section 12): subjects with courses, notes, resources, milestones and
study sessions. Study tasks and study times are ordinary tasks and appointments in the planner whose
category is the subject's name, so they also appear in the calendar and can notify.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core.errors import AppError
from tempesthome.services.records import Records
from tempesthome.services.settings import now
from tempesthome.storage.database import Database

KINDS = ("note", "resource", "milestone", "session")


class Learning:
    def __init__(self, db: Database) -> None:
        self._db = db
        self.subjects = Records(db, "subjects", self._clean_subject, order="status = 'done', name COLLATE NOCASE")
        self.courses = Records(db, "courses", self._clean_course, self._course_out, order="created_at")
        self.entries = Records(db, "study_entries", self._clean_entry, order="COALESCE(day, created_at) DESC")

    # checks --------------------------------------------------------------------------------
    @staticmethod
    def _clean_subject(d: dict, old: dict | None) -> dict:
        return {"name": F.text(d.get("name"), "Name", 80, required=True), "description": F.text(d.get("description"), "Description", 2000),
                "goal": F.text(d.get("goal"), "Goal", 300),
                "status": F.choice(d.get("status", old["status"] if old else "active"), "Status", ("active", "paused", "done"))}

    def _clean_course(self, d: dict, old: dict | None) -> dict:
        subject = d.get("subject_id") or (old and old["subject_id"])
        self.subjects.raw(subject)
        lessons = F.number(d.get("lessons"), "Lessons", 1, 10_000, whole=True, required=False)
        done = F.number(d.get("done_lessons", 0) or 0, "Lessons done", 0, 10_000, whole=True)
        if lessons and done > lessons:
            raise AppError("More lessons done than the course has")
        status = F.choice(d.get("status", old["status"] if old else "active"), "Status", ("active", "planned", "done"))
        if lessons and done == lessons:
            status = "done"
        return {"subject_id": subject, "title": F.text(d.get("title"), "Title", 200, required=True),
                "provider": F.text(d.get("provider"), "Provider", 80), "url": F.link(d.get("url"), "Link"),
                "lessons": lessons, "done_lessons": done, "status": status, "notes": F.text(d.get("notes"), "Notes", 5000)}

    @staticmethod
    def _course_out(r: dict) -> dict:
        return {**r, "progress": round(100 * r["done_lessons"] / r["lessons"]) if r["lessons"] else (100 if r["status"] == "done" else None)}

    def _clean_entry(self, d: dict, old: dict | None) -> dict:
        kind = F.choice(d.get("kind") or (old and old["kind"]), "Kind", KINDS)
        subject = d.get("subject_id") or (old and old["subject_id"])
        self.subjects.raw(subject)
        course = d.get("course_id") or None
        if course and self.courses.raw(course)["subject_id"] != subject:
            raise AppError("The course belongs to another subject")
        minutes = F.number(d.get("minutes"), "Minutes", 1, 24 * 60, whole=True, required=kind == "session")
        day = F.day(d.get("day"), "Date", required=kind == "session")
        title = F.text(d.get("title"), "Title", 200, required=kind != "session") or "Study session"
        return {"kind": kind, "subject_id": subject, "course_id": course, "title": title,
                "body": F.text(d.get("body"), "Text", 20_000), "url": F.link(d.get("url"), "Link"),
                "day": day, "minutes": minutes if kind == "session" else None}

    # reading ---------------------------------------------------------------------------------
    def state(self, today: date | None = None) -> dict:
        today = today or date.today()
        week_start = today - timedelta(days=today.weekday())
        courses = self.courses.list()
        entries = self.entries.list()
        subjects = []
        for s in self.subjects.list():
            mine = [c for c in courses if c["subject_id"] == s["id"]]
            items = [e for e in entries if e["subject_id"] == s["id"]]
            milestones = [e for e in items if e["kind"] == "milestone"]
            lessons = sum(c["lessons"] or 0 for c in mine)
            if lessons:
                progress = round(100 * sum(min(c["done_lessons"], c["lessons"] or 0) for c in mine) / lessons)
            elif milestones:
                progress = round(100 * sum(1 for m in milestones if m["done_at"]) / len(milestones))
            else:
                progress = None
            sessions = [e for e in items if e["kind"] == "session"]
            subjects.append({**s, "courses": mine, "entries": items, "progress": progress,
                             "minutes_week": sum(e["minutes"] for e in sessions if e["day"] >= week_start.isoformat()),
                             "minutes_total": sum(e["minutes"] for e in sessions)})
        sessions = [e for e in entries if e["kind"] == "session"]
        return {"subjects": subjects,
                "totals": {"minutes_week": sum(e["minutes"] for e in sessions if e["day"] >= week_start.isoformat()),
                           "minutes_month": sum(e["minutes"] for e in sessions if e["day"][:7] == today.isoformat()[:7]),
                           "active": sum(1 for s in subjects if s["status"] == "active"),
                           "milestones_open": sum(1 for e in entries if e["kind"] == "milestone" and not e["done_at"])}}

    # changes ---------------------------------------------------------------------------------
    def delete_subject(self, subject_id: Any) -> None:
        self.subjects.raw(subject_id)
        stamp = now()
        with self._db.transaction():
            self.subjects.delete(subject_id)
            for table in ("courses", "study_entries"):
                self._db.run(f"UPDATE {table} SET deleted_at = ?, updated_at = ? WHERE subject_id = ? AND deleted_at IS NULL",  # noqa: S608
                             stamp, stamp, subject_id)

    def step(self, course_id: Any, by: Any) -> None:
        course = self.courses.raw(course_id)
        if by not in (-1, 1):
            raise AppError("Wrong step")
        done = max(0, course["done_lessons"] + by)
        if course["lessons"]:
            done = min(done, course["lessons"])
        status = "done" if course["lessons"] and done == course["lessons"] else ("active" if course["status"] == "done" else course["status"])
        self.courses.update(course_id, done_lessons=done, status=status)

    def milestone(self, entry_id: Any, done: bool) -> None:
        entry = self.entries.raw(entry_id)
        if entry["kind"] != "milestone":
            raise AppError("Only milestones can be reached")
        self.entries.update(entry_id, done_at=now() if done else None)
