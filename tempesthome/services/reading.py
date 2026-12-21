"""Reading organisation (spec section 13): books, reading lists, progress, goals and statistics.

TempestRead is not a dependency. Its progress can be shown once TempestRead shares it (see
services/activity.py); everything here also works by hand.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core.errors import AppError
from tempesthome.services.games import rating
from tempesthome.services.records import Records
from tempesthome.storage.database import Database

STATUSES = ("reading", "planned", "completed", "dropped")


def _clean(d: dict, old: dict | None) -> dict:
    pages = F.number(d.get("pages"), "Pages", 1, 100_000, whole=True, required=False)
    page = F.number(d.get("page", 0) or 0, "Current page", 0, 100_000, whole=True)
    status = F.choice(d.get("status", old["status"] if old else "planned"), "Status", STATUSES)
    if pages and page > pages:
        raise AppError("The current page is after the last page")
    today = date.today().isoformat()
    started = F.day(d.get("started"), "Started")
    finished = F.day(d.get("finished"), "Finished")
    if status == "reading" and not started:
        started = today
    if status == "completed":
        finished = finished or today
        page = pages or page
    return {"title": F.text(d.get("title"), "Title", 200, required=True), "author": F.text(d.get("author"), "Author", 120),
            "status": status, "pages": pages, "page": page, "rating": rating(d.get("rating")),
            "notes": F.text(d.get("notes"), "Notes", 10_000), "lists": json.dumps(F.tags(d.get("lists"), "Reading lists")),
            "started": started, "finished": finished}


def _out(r: dict) -> dict:
    progress = round(100 * r["page"] / r["pages"]) if r["pages"] else (100 if r["status"] == "completed" else None)
    return {"id": r["id"], "title": r["title"], "author": r["author"], "status": r["status"], "pages": r["pages"],
            "page": r["page"], "progress": progress, "rating": r["rating"], "notes": r["notes"],
            "lists": json.loads(r["lists"]), "cover": r["cover"], "started": r["started"], "finished": r["finished"],
            "updated_at": r["updated_at"], "created_at": r["created_at"]}


class Reading:
    def __init__(self, db: Database) -> None:
        self.records = Records(db, "books", _clean, _out, order="updated_at DESC")

    def state(self, goal: int, year: int | None = None) -> dict:
        books = self.records.list()
        year = year or date.today().year
        done = [b for b in books if b["status"] == "completed" and (b["finished"] or "").startswith(str(year))]
        rated = [b["rating"] for b in books if b["rating"]]
        return {
            "books": books,
            "lists": sorted({name for b in books for name in b["lists"]}, key=str.lower),
            "goal": goal, "year": year,
            "stats": {"finished": len(done), "pages": sum(b["pages"] or 0 for b in done),
                      "reading": sum(1 for b in books if b["status"] == "reading"),
                      "planned": sum(1 for b in books if b["status"] == "planned"),
                      "rating": round(sum(rated) / len(rated) / 2, 1) if rated else None},
        }

    def progress(self, book_id: Any, page: Any) -> None:
        """Sets the current page; the last page finishes the book, a first page starts it."""
        book = self.records.raw(book_id)
        page = F.number(page, "Page", 0, 100_000, whole=True)
        if book["pages"] and page > book["pages"]:
            raise AppError("The book has only %d pages" % book["pages"])
        changes: dict[str, Any] = {"page": page}
        today = date.today().isoformat()
        if book["pages"] and page == book["pages"] and book["status"] != "completed":
            changes.update(status="completed", finished=today)
        elif page > 0 and book["status"] == "planned":
            changes.update(status="reading", started=book["started"] or today)
        self.records.update(book_id, **changes)
