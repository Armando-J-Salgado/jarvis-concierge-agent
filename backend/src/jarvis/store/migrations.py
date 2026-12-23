"""Versioned schema migrations, applied in order inside one transaction (D-044).

Each migration is ``(version, statements)``. Pending migrations run in order inside a
single transaction. Statements run one by one (not through ``executescript``, which
would commit early). The applied version is stored in the ``meta`` table under
``schema_version``.
"""

import sqlite3
from collections.abc import Sequence

Migration = tuple[int, tuple[str, ...]]

SCHEMA_VERSION_KEY = "schema_version"

MIGRATIONS: tuple[Migration, ...] = (
    (
        1,
        (
            """
            CREATE TABLE meta (
                key   TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE actions (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                type        TEXT NOT NULL CHECK (type IN ('executed', 'proposed')),
                capability  TEXT NOT NULL,
                description TEXT NOT NULL,
                call_json   TEXT NOT NULL,
                inverse_json TEXT,
                status      TEXT NOT NULL CHECK (status IN (
                    'pending', 'done', 'undone', 'undo_failed',
                    'accepted', 'rejected', 'expired', 'failed'
                )),
                created_at  TEXT NOT NULL,
                updated_at  TEXT NOT NULL,
                expires_at  TEXT
            )
            """,
            """
            CREATE TABLE observed_resources (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                resource_type TEXT NOT NULL,
                resource_id   TEXT NOT NULL,
                source_tool   TEXT NOT NULL,
                observed_at   TEXT NOT NULL,
                UNIQUE (resource_type, resource_id)
            )
            """,
            """
            CREATE TABLE cache (
                key        TEXT PRIMARY KEY,
                value_json TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE queue (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                kind         TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status       TEXT NOT NULL CHECK (status IN ('pending', 'done', 'failed')),
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE progress (
                key        TEXT PRIMARY KEY,
                value      TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
        ),
    ),
    (
        2,
        # The reason of the last status change: a code (a filter rule or a fixed reason), never
        # connector text (D-050). Rows from version 1 keep NULL.
        ("ALTER TABLE actions ADD COLUMN reason TEXT NULL",),
    ),
    (
        3,
        # A queue row can be "syncing" while its batch is in flight (plan § 6). SQLite cannot change
        # a CHECK constraint in place, so the table is rebuilt; the rows keep their ids.
        (
            """
            CREATE TABLE queue_new (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                kind         TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                status       TEXT NOT NULL CHECK (
                    status IN ('pending', 'syncing', 'done', 'failed')
                ),
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL
            )
            """,
            """
            INSERT INTO queue_new (id, kind, payload_json, status, created_at, updated_at)
                SELECT id, kind, payload_json, status, created_at, updated_at FROM queue
            """,
            "DROP TABLE queue",
            "ALTER TABLE queue_new RENAME TO queue",
        ),
    ),
    (
        4,
        # Production provenance (D-064) lives apart from the staging one (D-043): an id observed in
        # one profile never counts in the other. Same shape as observed_resources.
        (
            """
            CREATE TABLE production_observed_resources (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                resource_type TEXT NOT NULL,
                resource_id   TEXT NOT NULL,
                source_tool   TEXT NOT NULL,
                observed_at   TEXT NOT NULL,
                UNIQUE (resource_type, resource_id)
            )
            """,
        ),
    ),
    (
        5,
        # The (calendar, event) pair of a created calendar event (D-072). A create's inverse is a
        # delete with its calendarId and eventId; rows whose inverse names no calendar read as
        # "primary" (the default the create used). Other rows keep NULL.
        (
            "ALTER TABLE actions ADD COLUMN calendar_id TEXT NULL",
            "ALTER TABLE actions ADD COLUMN event_id TEXT NULL",
            """
            UPDATE actions SET
                calendar_id = COALESCE(json_extract(inverse_json, '$.input.calendarId'), 'primary'),
                event_id = json_extract(inverse_json, '$.input.eventId')
            WHERE json_extract(inverse_json, '$.name')
                = 'mcp__claude_ai_Google_Calendar__delete_event'
                AND json_extract(inverse_json, '$.input.eventId') IS NOT NULL
            """,
        ),
    ),
    (
        6,
        # Photos of calendar events (D-068): the editable fields of an event as it was last read or
        # written, by (canonical calendar, event id). An edit needs one; its undo restores it. Only
        # the editable fields are stored, never the whole connector answer (NFR: security).
        (
            """
            CREATE TABLE calendar_snapshots (
                calendar_id TEXT NOT NULL,
                event_id    TEXT NOT NULL,
                fields_json TEXT NOT NULL,
                saved_at    TEXT NOT NULL,
                PRIMARY KEY (calendar_id, event_id)
            )
            """,
        ),
    ),
    (
        7,
        (
            # Mail triage (plan phase 4, D-083): the state of the last pass, one row. ``seen_json``
            # holds the ids already triaged, ``marker_epoch`` the epoch the next pass reads from.
            """
            CREATE TABLE mail_state (
                key                 TEXT PRIMARY KEY CHECK (key = 'triage'),
                updated_at          TEXT NOT NULL,
                status              TEXT NOT NULL,
                marker_epoch        INTEGER,
                seen_json           TEXT NOT NULL,
                counts_json         TEXT NOT NULL,
                more                INTEGER NOT NULL CHECK (more IN (0, 1)),
                missing_labels_json TEXT NOT NULL
            )
            """,
            # One row per message a pass decided. Only the id: sender and subject are read again
            # from Gmail when they are shown (data minimisation, plan phase 4, D-082).
            """
            CREATE TABLE mail_triage (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                message_id  TEXT NOT NULL,
                pass_id     TEXT NOT NULL,
                class       TEXT NOT NULL
                    CHECK (class IN ('important', 'informational', 'junk', 'doubtful')),
                source      TEXT NOT NULL CHECK (source IN ('rule', 'model', 'fallback')),
                labels_json TEXT NOT NULL,
                status      TEXT NOT NULL CHECK (status IN ('done', 'failed', 'unclassified')),
                decided_at  TEXT NOT NULL
            )
            """,
            "CREATE INDEX mail_triage_pass ON mail_triage (pass_id)",
        ),
    ),
    (
        8,
        # Doubtful mail as questions (plan phase 4, D-082, D-087): the ``question`` type, two new
        # statuses (answered, dismissed) and the columns of a question. SQLite cannot change a
        # CHECK constraint in place, so the table is rebuilt; the rows keep their ids. The sender,
        # subject and snippet are stored only to show them as plain text, never in logs.
        (
            """
            CREATE TABLE actions_new (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                type         TEXT NOT NULL CHECK (type IN ('executed', 'proposed', 'question')),
                capability   TEXT NOT NULL,
                description  TEXT NOT NULL,
                call_json    TEXT NOT NULL,
                inverse_json TEXT,
                status       TEXT NOT NULL CHECK (status IN (
                    'pending', 'done', 'undone', 'undo_failed', 'accepted', 'rejected',
                    'expired', 'failed', 'answered', 'dismissed'
                )),
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL,
                expires_at   TEXT,
                reason       TEXT NULL,
                calendar_id  TEXT NULL,
                event_id     TEXT NULL,
                message_id   TEXT NULL,
                sender       TEXT NULL,
                subject      TEXT NULL,
                snippet      TEXT NULL,
                options_json TEXT NULL,
                answer       TEXT NULL
            )
            """,
            """
            INSERT INTO actions_new (id, type, capability, description, call_json, inverse_json,
                status, created_at, updated_at, expires_at, reason, calendar_id, event_id)
                SELECT id, type, capability, description, call_json, inverse_json, status,
                    created_at, updated_at, expires_at, reason, calendar_id, event_id
                FROM actions
            """,
            "DROP TABLE actions",
            "ALTER TABLE actions_new RENAME TO actions",
        ),
    ),
    (
        9,
        # Inbox cleanup by Gmail category (plan phase 4, § 7, D-088, D-089). ``cleanup_runs`` holds
        # one row per category (its simulation, approval and execution), ``cleanup_messages`` the
        # decision of each message (sender and subject only to show them, never in logs) and
        # ``cleanup_batches`` the exact write batches. ``actions.batch_id`` groups the actions of a
        # batch so that the actions panel can leave them out (D-049).
        (
            """
            CREATE TABLE cleanup_runs (
                category      TEXT PRIMARY KEY CHECK (
                    category IN ('promotions', 'social', 'updates', 'primary')
                ),
                status        TEXT NOT NULL CHECK (status IN (
                    'simulating', 'simulated', 'paused', 'approved', 'executing', 'executed',
                    'failed'
                )),
                phase         TEXT NULL CHECK (phase IN ('simulate', 'execute')),
                pause_reason  TEXT NULL,
                cursor        TEXT NOT NULL DEFAULT '',
                approved_json TEXT NULL,
                updated_at    TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE cleanup_messages (
                category    TEXT NOT NULL,
                message_id  TEXT NOT NULL,
                klass       TEXT NOT NULL
                    CHECK (klass IN ('important', 'informational', 'junk', 'doubtful')),
                source      TEXT NOT NULL
                    CHECK (source IN ('rule', 'category', 'model', 'fallback')),
                action      TEXT NOT NULL CHECK (action IN ('trash', 'read', 'label', 'none')),
                labels_json TEXT NOT NULL,
                sender      TEXT NOT NULL,
                subject     TEXT NOT NULL,
                excluded    INTEGER NOT NULL DEFAULT 0 CHECK (excluded IN (0, 1)),
                result      TEXT NULL CHECK (result IN ('done', 'gone', 'failed')),
                batch_id    TEXT NULL,
                decided_at  TEXT NOT NULL,
                PRIMARY KEY (category, message_id)
            )
            """,
            """
            CREATE TABLE cleanup_batches (
                batch_id   TEXT PRIMARY KEY,
                category   TEXT NOT NULL CHECK (
                    category IN ('promotions', 'social', 'updates', 'primary')
                ),
                status     TEXT NOT NULL CHECK (
                    status IN ('executed', 'failed', 'undone', 'undo_failed')
                ),
                changes    INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "ALTER TABLE actions ADD COLUMN batch_id TEXT NULL",
            "CREATE INDEX actions_batch ON actions (batch_id)",
        ),
    ),
    (
        10,
        # Keep (plan phase 4, D-091): a done action the user keeps becomes ``kept`` (it leaves the
        # panel and can no longer be undone), and a mail action stores the reason of its decision
        # (``mail_reason``: its class and origin, as plain text). SQLite cannot change a CHECK
        # constraint in place, so the table is rebuilt with every column; the rows keep their ids
        # and their batch ids, and the batch index is created again.
        (
            """
            CREATE TABLE actions_new (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                type         TEXT NOT NULL CHECK (type IN ('executed', 'proposed', 'question')),
                capability   TEXT NOT NULL,
                description  TEXT NOT NULL,
                call_json    TEXT NOT NULL,
                inverse_json TEXT,
                status       TEXT NOT NULL CHECK (status IN (
                    'pending', 'done', 'undone', 'undo_failed', 'accepted', 'rejected',
                    'expired', 'failed', 'answered', 'dismissed', 'kept'
                )),
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL,
                expires_at   TEXT,
                reason       TEXT NULL,
                calendar_id  TEXT NULL,
                event_id     TEXT NULL,
                message_id   TEXT NULL,
                sender       TEXT NULL,
                subject      TEXT NULL,
                snippet      TEXT NULL,
                options_json TEXT NULL,
                answer       TEXT NULL,
                batch_id     TEXT NULL,
                mail_reason  TEXT NULL
            )
            """,
            """
            INSERT INTO actions_new (id, type, capability, description, call_json, inverse_json,
                status, created_at, updated_at, expires_at, reason, calendar_id, event_id,
                message_id, sender, subject, snippet, options_json, answer, batch_id)
                SELECT id, type, capability, description, call_json, inverse_json, status,
                    created_at, updated_at, expires_at, reason, calendar_id, event_id,
                    message_id, sender, subject, snippet, options_json, answer, batch_id
                FROM actions
            """,
            "DROP TABLE actions",
            "ALTER TABLE actions_new RENAME TO actions",
            "CREATE INDEX actions_batch ON actions (batch_id)",
        ),
    ),
    (
        11,
        # Daily summary (phase 5, D-096, D-097). ``mail_seen`` keeps the sender, subject, snippet
        # and date of the important and informational messages of each triage pass, as plain text
        # for the summary and the detail view; ``read_at`` is set when Jarvis itself marks one read.
        # ``summaries`` keeps every summary with its quota before and after (D-097).
        (
            """
            CREATE TABLE mail_seen (
                message_id   TEXT PRIMARY KEY,
                pass_id      TEXT NOT NULL,
                klass        TEXT NOT NULL CHECK (klass IN ('important', 'informational')),
                sender_name  TEXT NOT NULL,
                sender       TEXT NOT NULL,
                subject      TEXT NOT NULL,
                snippet      TEXT NOT NULL,
                date_epoch   INTEGER NOT NULL,
                date         TEXT NOT NULL,
                read_at      TEXT NULL
            )
            """,
            "CREATE INDEX mail_seen_date ON mail_seen (date_epoch)",
            """
            CREATE TABLE summaries (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at        TEXT NOT NULL,
                status            TEXT NOT NULL CHECK (status IN ('running', 'done', 'failed')),
                text              TEXT NULL,
                sections_json     TEXT NULL,
                stale_json        TEXT NULL,
                fallback          INTEGER NULL CHECK (fallback IN (0, 1)),
                reason            TEXT NULL,
                quota_before_json TEXT NULL,
                quota_after_json  TEXT NULL
            )
            """,
        ),
    ),
)


def _current_version(conn: sqlite3.Connection) -> int:
    has_meta = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'"
    ).fetchone()
    if has_meta is None:
        return 0
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (SCHEMA_VERSION_KEY,)).fetchone()
    return int(row[0]) if row is not None else 0


def migrate(conn: sqlite3.Connection, migrations: Sequence[Migration] = MIGRATIONS) -> None:
    """Apply every migration newer than the stored version, all in one transaction.

    Safe to run repeatedly: when nothing is pending it does nothing.
    """
    current = _current_version(conn)
    pending = [
        (version, statements) for version, statements in sorted(migrations) if version > current
    ]
    if not pending:
        return

    conn.execute("BEGIN IMMEDIATE")
    try:
        for version, statements in pending:
            for statement in statements:
                conn.execute(statement)
            conn.execute(
                "INSERT INTO meta (key, value) VALUES (?, ?) "
                "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                (SCHEMA_VERSION_KEY, str(version)),
            )
    except sqlite3.Error:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
