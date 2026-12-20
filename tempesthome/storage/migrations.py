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
]
