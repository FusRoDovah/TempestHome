"""Repeating dates for tasks, events and reminders.

A rule is {"freq": "daily" | "weekly" | "monthly" | "yearly", "interval": n, "until": "YYYY-MM-DD" | None,
"count": n | None}. Every occurrence is counted from the first date (the anchor), never from the one
before it: a monthly rule on the 31st gives 31 Jan, 28 Feb, 31 Mar, and not 28 Mar after February.
"""

from __future__ import annotations

import calendar
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

from tempesthome.core.errors import AppError

FREQS = ("daily", "weekly", "monthly", "yearly")
LIMIT = 5000  # occurrences looked at in one go, so a broken rule can never hang the program


def check(rule: Any) -> dict | None:
    """A clean copy of a rule, or None for no repetition. Wrong rules are refused."""
    if rule in (None, {}, ""):
        return None
    if not isinstance(rule, dict) or rule.get("freq") not in FREQS:
        raise AppError("Unknown repetition")
    interval = rule.get("interval", 1)
    if type(interval) is not int or not 1 <= interval <= 999:
        raise AppError("Repeat every 1 to 999")
    until = rule.get("until") or None
    if until is not None:
        until = _date(until)
    count = rule.get("count") or None
    if count is not None and (type(count) is not int or not 1 <= count <= 9999):
        raise AppError("Repeat 1 to 9999 times")
    return {"freq": rule["freq"], "interval": interval, "until": until.isoformat() if until else None, "count": count}


def _date(text: Any) -> date:
    try:
        return date.fromisoformat(str(text)[:10])
    except ValueError as problem:
        raise AppError("Wrong date") from problem


def nth(anchor: date, rule: dict, k: int) -> date:
    """The k-th occurrence (k = 0 is the anchor itself)."""
    step = rule["interval"] * k
    if rule["freq"] == "daily":
        return anchor + timedelta(days=step)
    if rule["freq"] == "weekly":
        return anchor + timedelta(weeks=step)
    months = step if rule["freq"] == "monthly" else step * 12
    month0 = anchor.month - 1 + months
    year, month = anchor.year + month0 // 12, month0 % 12 + 1
    if year > 9999:
        return date.max
    return date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))


def occurrences(anchor: date, rule: dict | None, start: date | None = None) -> Iterator[date]:
    """The dates of a rule from `start` on (or from the anchor), in order. Without a rule just the anchor."""
    if not rule:
        if start is None or anchor >= start:
            yield anchor
        return
    until = date.fromisoformat(rule["until"]) if rule.get("until") else date.max
    count = rule.get("count") or LIMIT * 100
    k = 0
    if start is not None and start > anchor:
        # jump close to the start instead of walking there one step at a time
        days = (start - anchor).days
        per = {"daily": 1, "weekly": 7, "monthly": 28, "yearly": 365}[rule["freq"]] * rule["interval"]
        k = max(0, days // per - 1)
    for _ in range(LIMIT):
        if k >= count:
            return
        when = nth(anchor, rule, k)
        if when > until or when == date.max:
            return
        if start is None or when >= start:
            yield when
        k += 1


def after(anchor: date, rule: dict | None, current: date) -> date | None:
    """The first occurrence later than `current`, or None if the rule has ended."""
    for when in occurrences(anchor, rule, current + timedelta(days=1)):
        return when
    return None


def describe(rule: dict | None) -> str:
    if not rule:
        return ""
    unit = {"daily": "day", "weekly": "week", "monthly": "month", "yearly": "year"}[rule["freq"]]
    text = f"Every {unit}" if rule["interval"] == 1 else f"Every {rule['interval']} {unit}s"
    if rule.get("until"):
        text += f" until {rule['until']}"
    elif rule.get("count"):
        text += f", {rule['count']} times"
    return text
