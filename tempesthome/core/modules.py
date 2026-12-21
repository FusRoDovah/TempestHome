"""Every TempestHome module and what it brings (spec section 16).

A module is a part of TempestHome the user can switch on and off. Switching a module off only
hides it: its data stays in the database and is there again when it is switched back on.

`available` says whether the module is built yet. Planned modules are listed honestly as planned
and cannot be switched on, so nothing in the interface leads to an empty page.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Widget:
    id: str
    name: str


@dataclass(frozen=True)
class Module:
    id: str
    name: str
    description: str
    icon: str
    version: str = "1.0.0"
    core: bool = False              # always on, not listed as optional
    available: bool = False         # built and usable in this version
    default_on: bool = True         # suggested in the first-run setup
    permissions: tuple[str, ...] = ()
    dependencies: tuple[str, ...] = ()
    widgets: tuple[Widget, ...] = ()
    nav: tuple[tuple[str, ...], ...] = ()   # (page, label) or (page, label, icon)
    settings: dict = field(default_factory=dict)
    storage: tuple[str, ...] = ()           # database tables the module owns


MODULES: tuple[Module, ...] = (
    Module("dashboard", "Home Dashboard", "Overview, clock and shortcuts to your Tempest apps.", "dashboard",
           core=True, available=True,
           widgets=(Widget("welcome", "Welcome & date"), Widget("clock", "Clock")),
           nav=(("dashboard", "Home Dashboard"),), storage=("widgets",)),
    Module("applications", "Applications", "Open, install and update Tempest apps from GitHub.", "apps",
           available=True, permissions=("network:github", "launch:tempest-apps"),
           widgets=(Widget("tempest-apps", "Tempest apps"),),
           nav=(("apps", "Applications"),), storage=("installs",)),
    Module("tasks", "Calendar & Tasks", "Appointments, tasks, priorities and reminders.", "calendar_month",
           available=True, permissions=("notifications",),
           widgets=(Widget("today", "Today's tasks"), Widget("priorities", "Important priorities"),
                    Widget("agenda", "Upcoming appointments"), Widget("reminders", "Upcoming reminders"),
                    Widget("week", "Weekly overview")),
           nav=(("tasks", "Tasks", "task_alt"), ("calendar", "Calendar", "calendar_month"), ("reminders", "Reminders", "notifications")),
           settings={"notify_reminders": True, "notify_tasks": True, "notify_events": True, "event_lead": 10},
           storage=("tasks", "events", "reminders")),
    Module("finance", "Finance", "Budgets, income, expenses and savings goals.", "account_balance_wallet",
           available=True, widgets=(Widget("finance", "Finance overview"),),
           nav=(("finance", "Finance"),), settings={"currency": "EUR", "hide_amounts": False},
           storage=("transactions", "recurring_money", "budgets", "savings_goals")),
    Module("learning", "Learning", "Subjects, courses, notes, resources and study time.", "school",
           available=True, dependencies=(), widgets=(Widget("learning", "Learning progress"),),
           nav=(("learning", "Learning"),), storage=("subjects", "courses", "study_entries")),
    Module("media", "Music & Media", "Media shortcuts, and what TempestPlayer, TempestDL and TempestWatch share.", "play_circle",
           available=True, permissions=("read:tempestplayer", "read:tempestdl", "read:tempestwatch", "launch:files"),
           widgets=(Widget("media", "Recently played media"),),
           nav=(("media", "Music & Media"),), storage=("shortcuts",)),
    Module("reading", "Reading", "Reading lists, progress, goals and statistics.", "auto_stories",
           available=True, permissions=("read:tempestread",), widgets=(Widget("reading", "Reading progress"),),
           nav=(("reading", "Reading"),), settings={"reading_goal": 12}, storage=("books",)),
    Module("games", "Games", "Personal game library, playtime and backlog.", "sports_esports",
           available=True, default_on=False, permissions=("launch:games",), widgets=(Widget("games", "Gaming activity"),),
           nav=(("games", "Games"),), storage=("games",)),
    Module("editing", "Editing", "TempestEdit quick access, favorite files and recent work.", "handyman",
           available=True, default_on=False, permissions=("read:tempestedit", "launch:files"),
           widgets=(Widget("editing", "Recent file work"),),
           nav=(("editing", "Editing"),), storage=("shortcuts",)),
)

BY_ID = {m.id: m for m in MODULES}
OPTIONAL = tuple(m for m in MODULES if not m.core)


def describe(module: Module) -> dict:
    return {
        "id": module.id, "name": module.name, "description": module.description, "icon": module.icon,
        "version": module.version, "core": module.core, "available": module.available,
        "default_on": module.default_on, "permissions": list(module.permissions),
        "dependencies": list(module.dependencies),
        "widgets": [{"id": w.id, "name": w.name} for w in module.widgets],
        "nav": [{"page": n[0], "label": n[1], "icon": n[2] if len(n) > 2 else module.icon} for n in module.nav],
    }
