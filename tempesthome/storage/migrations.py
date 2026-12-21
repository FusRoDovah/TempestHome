"""Every change of the database structure, in order. Released steps are never edited: add a new one.

Ids are random text and rows carry their time of change, so that a later optional synchronisation
between devices can merge them (spec section 19). Disabling a module never deletes its rows.
"""

STEPS: list[str] = [
    """
    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL,              -- JSON
        updated_at TEXT NOT NULL
    );
    CREATE TABLE modules (
        id TEXT PRIMARY KEY,
        enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
        position INTEGER NOT NULL,
        config TEXT NOT NULL DEFAULT '{}',  -- JSON
        updated_at TEXT NOT NULL
    );
    CREATE TABLE widgets (
        id TEXT PRIMARY KEY,
        module_id TEXT NOT NULL,
        kind TEXT NOT NULL,
        position INTEGER NOT NULL,
        size TEXT NOT NULL DEFAULT 'm' CHECK (size IN ('s', 'm', 'l')),
        hidden INTEGER NOT NULL DEFAULT 0 CHECK (hidden IN (0, 1)),
        config TEXT NOT NULL DEFAULT '{}',
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT
    );
    CREATE INDEX widgets_module ON widgets (module_id);
    CREATE TABLE installs (
        app_id TEXT PRIMARY KEY,
        path TEXT NOT NULL,                 -- the program file
        version TEXT,
        source TEXT NOT NULL CHECK (source IN ('installed', 'located')),
        installed_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """,
    # 2: planner (tasks, events, reminders). Dates and times are local wall-clock time, see planner.py.
    """
    CREATE TABLE tasks (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        due_date TEXT,                      -- YYYY-MM-DD
        due_time TEXT,                      -- HH:MM
        priority INTEGER NOT NULL DEFAULT 0 CHECK (priority BETWEEN 0 AND 4),
        category TEXT NOT NULL DEFAULT '',
        tags TEXT NOT NULL DEFAULT '[]',    -- JSON
        parent_id TEXT,                     -- a subtask belongs to this task
        recurrence TEXT,                    -- JSON rule, see core/recurrence.py
        anchor TEXT,                        -- first due date of a repeating task
        follows_id TEXT,                    -- the finished task this repetition was made from
        done_at TEXT,
        position INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT
    );
    CREATE INDEX tasks_parent ON tasks (parent_id);
    CREATE TABLE events (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        location TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT '',
        all_day INTEGER NOT NULL DEFAULT 0 CHECK (all_day IN (0, 1)),
        start TEXT NOT NULL,                -- YYYY-MM-DD (all day) or YYYY-MM-DDTHH:MM
        end TEXT NOT NULL,                  -- same form; for all-day events the last day
        recurrence TEXT,
        skipped TEXT NOT NULL DEFAULT '[]', -- JSON list of dates whose occurrence was removed
        task_id TEXT,                       -- a task this appointment belongs to
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT
    );
    CREATE TABLE reminders (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        at TEXT NOT NULL,                   -- YYYY-MM-DDTHH:MM
        anchor TEXT,
        recurrence TEXT,
        category TEXT NOT NULL DEFAULT '',
        priority INTEGER NOT NULL DEFAULT 0 CHECK (priority BETWEEN 0 AND 4),
        link_kind TEXT CHECK (link_kind IN ('task', 'event')),
        link_id TEXT,
        snoozed_until TEXT,
        done_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL,
        deleted_at TEXT
    );
    CREATE TABLE notified (
        key TEXT PRIMARY KEY,               -- what was announced, e.g. reminder:<id>:<time>
        at TEXT NOT NULL
    );
    """,
]
