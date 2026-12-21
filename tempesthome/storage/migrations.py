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
    # 3: libraries (games, books), learning, finance, shortcuts and pictures
    """
    CREATE TABLE games (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        platform TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'backlog'
            CHECK (status IN ('playing', 'completed', 'on_hold', 'dropped', 'backlog', 'wishlist')),
        rating INTEGER CHECK (rating BETWEEN 1 AND 10),     -- personal rating, 10 = five stars
        minutes INTEGER NOT NULL DEFAULT 0,                 -- recorded playtime
        notes TEXT NOT NULL DEFAULT '',
        collections TEXT NOT NULL DEFAULT '[]',             -- JSON list of names
        cover TEXT,                                         -- picture file in images/
        program TEXT,                                       -- a game file the user chose, to start the game
        trusted INTEGER NOT NULL DEFAULT 0,                 -- the user confirmed starting that program
        started TEXT, finished TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE books (
        id TEXT PRIMARY KEY,
        title TEXT NOT NULL,
        author TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'planned' CHECK (status IN ('reading', 'planned', 'completed', 'dropped')),
        pages INTEGER, page INTEGER NOT NULL DEFAULT 0,
        rating INTEGER CHECK (rating BETWEEN 1 AND 10),
        notes TEXT NOT NULL DEFAULT '',
        lists TEXT NOT NULL DEFAULT '[]',                   -- JSON list of reading list names
        cover TEXT,
        started TEXT, finished TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE subjects (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        description TEXT NOT NULL DEFAULT '',
        goal TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'done')),
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE courses (
        id TEXT PRIMARY KEY,
        subject_id TEXT NOT NULL,
        title TEXT NOT NULL,
        provider TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL DEFAULT '',
        lessons INTEGER, done_lessons INTEGER NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'planned', 'done')),
        notes TEXT NOT NULL DEFAULT '',
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE study_entries (
        id TEXT PRIMARY KEY,
        subject_id TEXT NOT NULL,
        course_id TEXT,
        kind TEXT NOT NULL CHECK (kind IN ('note', 'resource', 'milestone', 'session')),
        title TEXT NOT NULL,
        body TEXT NOT NULL DEFAULT '',
        url TEXT NOT NULL DEFAULT '',
        day TEXT,                       -- milestone: target date; session: the day studied
        minutes INTEGER,                -- session length
        done_at TEXT,                   -- milestone reached
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE transactions (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('income', 'expense')),
        cents INTEGER NOT NULL CHECK (cents > 0),
        day TEXT NOT NULL,
        category TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'manual' CHECK (source IN ('manual', 'recurring', 'imported')),
        recurring_id TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE INDEX transactions_day ON transactions (day);
    CREATE TABLE recurring_money (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('income', 'expense')),
        cents INTEGER NOT NULL CHECK (cents > 0),
        category TEXT NOT NULL DEFAULT '',
        note TEXT NOT NULL DEFAULT '',
        anchor TEXT NOT NULL,           -- first date
        recurrence TEXT NOT NULL,       -- JSON rule
        booked_until TEXT,              -- last date already entered as a transaction
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE budgets (
        id TEXT PRIMARY KEY,
        category TEXT NOT NULL,
        cents INTEGER NOT NULL CHECK (cents > 0),   -- per month
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE savings_goals (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        target_cents INTEGER NOT NULL CHECK (target_cents > 0),
        saved_cents INTEGER NOT NULL DEFAULT 0 CHECK (saved_cents >= 0),
        day TEXT,                       -- target date
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE TABLE shortcuts (
        id TEXT PRIMARY KEY,
        module TEXT NOT NULL,           -- applications, media or editing
        kind TEXT NOT NULL CHECK (kind IN ('program', 'file', 'folder', 'link')),
        title TEXT NOT NULL,
        target TEXT NOT NULL,           -- a path the user chose, or a web address
        category TEXT NOT NULL DEFAULT '',
        pinned INTEGER NOT NULL DEFAULT 0,
        trusted INTEGER NOT NULL DEFAULT 0,  -- the user confirmed starting this program
        position INTEGER NOT NULL DEFAULT 0,
        used_at TEXT,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    """,
    # 4: saved dashboard layouts. data is a JSON list of {kind, size, hidden, config}.
    """
    CREATE TABLE layouts (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        data TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    """,
    # 5: colour palettes saved in the Theme Creator. colors is a JSON object of theme colour tokens.
    """
    CREATE TABLE palettes (
        id TEXT PRIMARY KEY,
        name TEXT NOT NULL,
        colors TEXT NOT NULL,
        created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    """,
    # 6: games found in launchers (Steam, Epic Games, Riot Games, HoYoPlay, GOG).
    """
    ALTER TABLE games ADD COLUMN source TEXT;      -- the launcher it was found in
    ALTER TABLE games ADD COLUMN source_id TEXT;   -- the launcher's own id for it
    ALTER TABLE games ADD COLUMN launch TEXT;      -- JSON: how its launcher starts it, checked before every start
    CREATE INDEX games_source ON games (source, source_id);
    """,
]
