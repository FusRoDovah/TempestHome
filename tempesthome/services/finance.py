"""Personal finance organisation (spec section 11): income, expenses, budgets, savings goals,
repeating payments, a CSV import and export.

Amounts are whole cents, so sums are exact. Entries say where they came from: typed in ("manual"),
entered by a repeating payment ("recurring") or read from a bank's CSV file ("imported"). TempestHome
never connects to a bank and asks for no bank login; the data stays in its database on this computer.
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from tempesthome.core import fields as F
from tempesthome.core import recurrence as R
from tempesthome.core.errors import AppError
from tempesthome.core.fields import new_id
from tempesthome.services.records import Records
from tempesthome.services.settings import now
from tempesthome.storage.database import Database

KINDS = ("income", "expense")
LARGEST = 1_000_000_000_00        # one billion
CSV_LARGEST = 5 * 1024 * 1024


def cents(value: Any, label: str = "Amount") -> int:
    """12.5, "12,50", "1.234,56", "1,234.56" or "-8" as positive cents. The sign is the caller's business."""
    if isinstance(value, bool):
        raise AppError(f"{label} must be a number")
    if isinstance(value, (int, float)):
        amount = round(abs(value) * 100)
    elif isinstance(value, str):
        text = re.sub(r"[^\d,.\-]", "", value.strip())
        text = text.lstrip("-")
        if "," in text and "." in text:
            # the later one is the decimal mark
            text = text.replace(".", "").replace(",", ".") if text.rfind(",") > text.rfind(".") else text.replace(",", "")
        elif "," in text:
            head, _, tail = text.rpartition(",")
            text = f"{head.replace(',', '')}.{tail}" if len(tail) in (1, 2) else text.replace(",", "")
        elif text.count(".") > 1 or (text.count(".") == 1 and len(text.rpartition(".")[2]) == 3 and len(text) > 4):
            text = text.replace(".", "")   # 1.234 or 1.234.567: thousands
        try:
            amount = round(float(text) * 100)
        except ValueError as problem:
            raise AppError(f"{label} is not a number") from problem
    else:
        raise AppError(f"{label} is missing")
    if not 0 < amount <= LARGEST:
        raise AppError(f"{label} must be more than 0")
    return amount


def _signed(value: str) -> int:
    """A CSV amount with its sign, in cents."""
    negative = value.strip().startswith("-") or value.strip().endswith("-") or value.strip().startswith("(")
    return -cents(value) if negative else cents(value)


class Finance:
    def __init__(self, db: Database) -> None:
        self._db = db
        self.transactions = Records(db, "transactions", self._clean_tx, order="day DESC, created_at DESC")
        self.recurring = Records(db, "recurring_money", self._clean_recurring, self._recurring_out, order="anchor")
        self.budgets = Records(db, "budgets", self._clean_budget, order="category COLLATE NOCASE")
        self.goals = Records(db, "savings_goals", self._clean_goal, order="created_at")

    # checks --------------------------------------------------------------------------------
    @staticmethod
    def _clean_tx(d: dict, old: dict | None) -> dict:
        out = {"kind": F.choice(d.get("kind") or (old and old["kind"]), "Kind", KINDS), "cents": cents(d.get("amount")),
               "day": F.day(d.get("day"), "Date", required=True), "category": F.text(d.get("category"), "Category", 40),
               "note": F.text(d.get("note"), "Note", 500)}
        if old is None:
            out["source"] = "manual"
        return out

    @staticmethod
    def _clean_recurring(d: dict, old: dict | None) -> dict:
        rule = R.check(d.get("recurrence"))
        if not rule:
            raise AppError("Choose how often it repeats")
        anchor = F.day(d.get("anchor"), "First date", required=True)
        out = {"kind": F.choice(d.get("kind"), "Kind", KINDS), "cents": cents(d.get("amount")),
               "category": F.text(d.get("category"), "Category", 40), "note": F.text(d.get("note"), "Note", 500),
               "anchor": anchor, "recurrence": json.dumps(rule)}
        if old is not None and (old["anchor"] != anchor or old["recurrence"] != out["recurrence"]):
            out["booked_until"] = None if anchor > (old["booked_until"] or "") else old["booked_until"]
        return out

    @staticmethod
    def _recurring_out(r: dict) -> dict:
        rule = json.loads(r["recurrence"])
        return {**r, "recurrence": rule, "repeat": R.describe(rule)}

    def _clean_budget(self, d: dict, old: dict | None) -> dict:
        category = F.text(d.get("category"), "Category", 40, required=True)
        same = [b for b in self.budgets.rows("category = ? COLLATE NOCASE", category) if not old or b["id"] != old["id"]]
        if same:
            raise AppError(f"There is already a budget for {category}")
        return {"category": category, "cents": cents(d.get("amount"), "Monthly budget")}

    @staticmethod
    def _clean_goal(d: dict, old: dict | None) -> dict:
        saved = d.get("saved")
        return {"name": F.text(d.get("name"), "Name", 80, required=True), "target_cents": cents(d.get("target"), "Target"),
                "saved_cents": 0 if saved in (None, "", 0, "0") else cents(saved, "Saved"),
                "day": F.day(d.get("day"), "Target date")}

    # repeating payments --------------------------------------------------------------------------
    def _insert(self, kind: str, amount: int, day: str, category: str, note: str, source: str, recurring_id: str | None = None) -> None:
        stamp = now()
        self._db.run("INSERT INTO transactions (id, kind, cents, day, category, note, source, recurring_id, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?,?,?,?)", new_id(), kind, amount, day, category, note, source, recurring_id, stamp, stamp)

    def book_due(self, today: date | None = None) -> int:
        """Enters every repetition up to today that is not entered yet. Returns how many."""
        today = today or date.today()
        made = 0
        with self._db.transaction():
            for r in self.recurring.rows():
                rule = json.loads(r["recurrence"])
                after = date.fromisoformat(r["booked_until"]) if r["booked_until"] else None
                start = after + timedelta(days=1) if after else None
                last = None
                for day in R.occurrences(date.fromisoformat(r["anchor"]), rule, start):
                    if day > today or made >= 2000:
                        break
                    self._insert(r["kind"], r["cents"], day.isoformat(), r["category"], r["note"], "recurring", r["id"])
                    made += 1
                    last = day
                if last:
                    self._db.run("UPDATE recurring_money SET booked_until = ? WHERE id = ?", last.isoformat(), r["id"])
        return made

    # overview ------------------------------------------------------------------------------------
    def state(self, month: str | None = None) -> dict:
        self.book_due()
        month = month or date.today().isoformat()[:7]
        if not re.match(r"^\d{4}-(0[1-9]|1[0-2])$", month):
            raise AppError("Wrong month")
        txs = self.transactions.list()
        in_month = [t for t in txs if t["day"][:7] == month]
        income = sum(t["cents"] for t in in_month if t["kind"] == "income")
        spent = sum(t["cents"] for t in in_month if t["kind"] == "expense")
        by_category: dict[str, int] = {}
        for t in in_month:
            if t["kind"] == "expense":
                by_category[t["category"] or ""] = by_category.get(t["category"] or "", 0) + t["cents"]
        budgets = [{**b, "spent": sum(v for k, v in by_category.items() if k.lower() == b["category"].lower())} for b in self.budgets.list()]
        year, mon = int(month[:4]), int(month[5:])
        history = []
        for back in range(11, -1, -1):
            y, m = divmod(year * 12 + mon - 1 - back, 12)
            key = f"{y:04d}-{m + 1:02d}"
            history.append({"month": key, "income": sum(t["cents"] for t in txs if t["kind"] == "income" and t["day"][:7] == key),
                            "expense": sum(t["cents"] for t in txs if t["kind"] == "expense" and t["day"][:7] == key)})
        return {
            "month": month, "transactions": in_month, "income": income, "expense": spent, "net": income - spent,
            "by_category": sorted(([k, v] for k, v in by_category.items()), key=lambda kv: -kv[1]),
            "budgets": budgets, "budget_total": sum(b["cents"] for b in budgets),
            "goals": self.goals.list(), "recurring": self.recurring.list(), "history": history,
            "categories": sorted({t["category"] for t in txs if t["category"]} | {b["category"] for b in budgets}, key=str.lower),
            "months": sorted({t["day"][:7] for t in txs} | {month}, reverse=True),
            "count": len(txs),
        }

    def goal_add(self, goal_id: Any, amount: Any, take: bool = False) -> None:
        goal = self.goals.raw(goal_id)
        change = cents(amount)
        saved = goal["saved_cents"] - change if take else goal["saved_cents"] + change
        if saved < 0:
            raise AppError("Not that much is saved")
        self.goals.update(goal_id, saved_cents=saved)

    # CSV ------------------------------------------------------------------------------------------
    def import_csv(self, file: str) -> dict:
        """Reads a bank export. Columns are found by their names (date, amount, description, category,
        in English or German); a negative amount is an expense. Lines already imported are skipped."""
        path = Path(file)
        if not path.is_file() or path.stat().st_size > CSV_LARGEST:
            raise AppError("Choose a CSV file of at most 5 MB")
        raw = path.read_bytes()
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(io.StringIO(text), dialect))
        if len(rows) < 2:
            raise AppError("The file has no lines to import")
        head = [c.strip().lower() for c in rows[0]]

        def column(*names: str) -> int | None:
            for i, c in enumerate(head):
                if any(n in c for n in names):
                    return i
            return None
        c_day = column("date", "datum", "buchungstag", "day")
        c_amount = column("amount", "betrag", "value", "umsatz")
        c_note = column("description", "verwendungszweck", "purpose", "text", "payee", "empfänger", "name", "memo", "note")
        c_cat = column("category", "kategorie")
        if c_day is None or c_amount is None:
            raise AppError("The file needs a date column and an amount column")
        added = skipped = 0
        problems: list[str] = []
        with self._db.transaction():
            for number, row in enumerate(rows[1:], 2):
                if not any(cell.strip() for cell in row):
                    continue
                try:
                    day = _day(row[c_day])
                    value = _signed(row[c_amount])
                except (AppError, IndexError, ValueError) as problem:
                    skipped += 1
                    if len(problems) < 5:
                        problems.append(f"Line {number}: {problem}")
                    continue
                note = (row[c_note].strip() if c_note is not None and c_note < len(row) else "")[:500]
                category = (row[c_cat].strip() if c_cat is not None and c_cat < len(row) else "")[:40]
                kind = "expense" if value < 0 else "income"
                if self._db.value("SELECT COUNT(*) FROM transactions WHERE deleted_at IS NULL AND source = 'imported' AND day = ? "
                                  "AND cents = ? AND kind = ? AND note = ?", day, abs(value), kind, note):
                    skipped += 1
                    continue
                self._insert(kind, abs(value), day, category, note, "imported")
                added += 1
        return {"added": added, "skipped": skipped, "problems": problems}

    def export_csv(self, file: str) -> int:
        txs = sorted(self.transactions.list(), key=lambda t: (t["day"], t["created_at"]))
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["date", "amount", "kind", "category", "note", "source"])
        for t in txs:
            sign = "-" if t["kind"] == "expense" else ""
            writer.writerow([t["day"], f"{sign}{t['cents'] // 100}.{t['cents'] % 100:02d}", t["kind"], t["category"], t["note"], t["source"]])
        Path(file).write_text(out.getvalue(), encoding="utf-8-sig")
        return len(txs)


def _day(text: str) -> str:
    text = text.strip()
    for form in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%m/%d/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, form).date().isoformat()
        except ValueError:
            continue
    raise AppError(f"“{text[:20]}” is not a date")
