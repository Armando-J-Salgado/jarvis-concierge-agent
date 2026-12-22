"""One repository per table. Every query is parametrized; values never enter SQL text.

Timestamps are stored as ISO 8601 strings in UTC and returned as aware ``datetime``.
"""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

ActionType = Literal["executed", "proposed"]
ActionStatus = Literal[
    "pending",
    "done",
    "undone",
    "undo_failed",
    "accepted",
    "rejected",
    "expired",
    "failed",
]
QueueStatus = Literal["pending", "syncing", "done", "failed"]


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(value: datetime) -> str:
    return value.isoformat()


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


# ---- actions -----------------------------------------------------------------


@dataclass(frozen=True)
class ActionRecord:
    id: int
    action_type: ActionType
    capability: str
    description: str
    call_json: str
    inverse_json: str | None
    status: ActionStatus
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None
    reason: str | None
    # The (calendar, event) pair of a created calendar event (D-072). Set only for a create whose
    # inverse is a single delete; NULL on every other action.
    calendar_id: str | None = None
    event_id: str | None = None


_INSERT_ACTION = (
    "INSERT INTO actions (type, capability, description, call_json, inverse_json, status, "
    "created_at, updated_at, expires_at, calendar_id, event_id) "
    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
)
_ACTION_COLUMNS = (
    "SELECT id, type, capability, description, call_json, inverse_json, status, "
    "created_at, updated_at, expires_at, reason, calendar_id, event_id FROM actions"
)
_SELECT_ACTION = f"{_ACTION_COLUMNS} WHERE id = ?"
_SELECT_ACTIONS_BY_STATUS = f"{_ACTION_COLUMNS} WHERE status = ? ORDER BY id"
_UPDATE_ACTION_STATUS = "UPDATE actions SET status = ?, updated_at = ? WHERE id = ?"
_TRANSITION_ACTION = (
    "UPDATE actions SET status = ?, reason = ?, updated_at = ? WHERE id = ? AND status = ?"
)
_SET_ACTION_INVERSE = (
    "UPDATE actions SET inverse_json = ?, calendar_id = ?, event_id = ?, updated_at = ? "
    "WHERE id = ?"
)


class ActionsRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(
        self,
        *,
        action_type: ActionType,
        capability: str,
        description: str,
        call_json: str,
        inverse_json: str | None,
        status: ActionStatus,
        expires_at: datetime | None = None,
        calendar_id: str | None = None,
        event_id: str | None = None,
    ) -> ActionRecord:
        now = _now()
        cursor = self._conn.execute(
            _INSERT_ACTION,
            (
                action_type,
                capability,
                description,
                call_json,
                inverse_json,
                status,
                _iso(now),
                _iso(now),
                _iso(expires_at) if expires_at is not None else None,
                calendar_id,
                event_id,
            ),
        )
        action_id = cursor.lastrowid
        if action_id is None:
            raise RuntimeError("SQLite did not return the id of the new action")
        added = self.get(action_id)
        if added is None:
            raise RuntimeError("action disappeared right after insert")
        return added

    def get(self, action_id: int) -> ActionRecord | None:
        row = self._conn.execute(_SELECT_ACTION, (action_id,)).fetchone()
        return _to_action(row) if row is not None else None

    def list_by_status(self, status: ActionStatus) -> list[ActionRecord]:
        rows = self._conn.execute(_SELECT_ACTIONS_BY_STATUS, (status,)).fetchall()
        return [_to_action(row) for row in rows]

    def set_status(self, action_id: int, status: ActionStatus) -> bool:
        cursor = self._conn.execute(_UPDATE_ACTION_STATUS, (status, _iso(_now()), action_id))
        return cursor.rowcount == 1

    def transition(
        self,
        action_id: int,
        expected: ActionStatus,
        new: ActionStatus,
        reason: str | None = None,
    ) -> bool:
        """Compare-and-set: change the status only if it is still ``expected``.

        One UPDATE with the condition in its WHERE clause, so the check and the change are
        atomic. The reason is stored with the new status (NULL when none is given). Returns
        False when the action is missing or its status differs.
        """
        cursor = self._conn.execute(
            _TRANSITION_ACTION, (new, reason, _iso(_now()), action_id, expected)
        )
        return cursor.rowcount == 1

    def set_inverse(
        self,
        action_id: int,
        inverse_json: str,
        calendar_id: str | None = None,
        event_id: str | None = None,
    ) -> bool:
        cursor = self._conn.execute(
            _SET_ACTION_INVERSE,
            (inverse_json, calendar_id, event_id, _iso(_now()), action_id),
        )
        return cursor.rowcount == 1


def _to_action(row: sqlite3.Row) -> ActionRecord:
    expires_at = row["expires_at"]
    return ActionRecord(
        id=int(row["id"]),
        action_type=row["type"],
        capability=str(row["capability"]),
        description=str(row["description"]),
        call_json=str(row["call_json"]),
        inverse_json=row["inverse_json"],
        status=row["status"],
        created_at=_parse(str(row["created_at"])),
        updated_at=_parse(str(row["updated_at"])),
        expires_at=_parse(expires_at) if expires_at is not None else None,
        reason=str(row["reason"]) if row["reason"] is not None else None,
        calendar_id=row["calendar_id"],
        event_id=row["event_id"],
    )


# ---- observed resources (staging provenance, D-043) --------------------------


@dataclass(frozen=True)
class ObservedResource:
    id: int
    resource_type: str
    resource_id: str
    source_tool: str
    observed_at: datetime


class ObservedResourcesRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        """Record an observed id. Returns False if it was already known."""
        cursor = self._conn.execute(
            "INSERT OR IGNORE INTO observed_resources "
            "(resource_type, resource_id, source_tool, observed_at) VALUES (?, ?, ?, ?)",
            (resource_type, resource_id, source_tool, _iso(_now())),
        )
        return cursor.rowcount == 1

    def has(self, resource_type: str, resource_id: str) -> bool:
        """True if the id was recorded as observed inside the sandbox."""
        row = self._conn.execute(
            "SELECT 1 FROM observed_resources WHERE resource_type = ? AND resource_id = ?",
            (resource_type, resource_id),
        ).fetchone()
        return row is not None

    def list_by_type(self, resource_type: str) -> list[ObservedResource]:
        rows = self._conn.execute(
            "SELECT id, resource_type, resource_id, source_tool, observed_at "
            "FROM observed_resources WHERE resource_type = ? ORDER BY id",
            (resource_type,),
        ).fetchall()
        return [
            ObservedResource(
                id=int(row["id"]),
                resource_type=str(row["resource_type"]),
                resource_id=str(row["resource_id"]),
                source_tool=str(row["source_tool"]),
                observed_at=_parse(str(row["observed_at"])),
            )
            for row in rows
        ]


class ProductionObservedResourcesRepository:
    """Observed ids of production (D-064). Fails closed: a missing or unreadable table reads as
    empty (nothing observed, so every write is rejected) and records nothing. The next Refresh
    observes the bases again."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        try:
            cursor = self._conn.execute(
                "INSERT OR IGNORE INTO production_observed_resources "
                "(resource_type, resource_id, source_tool, observed_at) VALUES (?, ?, ?, ?)",
                (resource_type, resource_id, source_tool, _iso(_now())),
            )
        except sqlite3.Error:
            return False
        return cursor.rowcount == 1

    def has(self, resource_type: str, resource_id: str) -> bool:
        try:
            row = self._conn.execute(
                "SELECT 1 FROM production_observed_resources "
                "WHERE resource_type = ? AND resource_id = ?",
                (resource_type, resource_id),
            ).fetchone()
        except sqlite3.Error:
            return False
        return row is not None


# ---- calendar photos (D-068) -------------------------------------------------


class CalendarSnapshotsRepository:
    """The editable fields of a calendar event, by (canonical calendar id, event id) (D-068).

    ``get`` fails closed: a missing or unreadable table reads as "no photo", so an edit is refused.
    ``put`` may raise ``sqlite3.Error``; the caller logs it and the write itself is not affected.
    """

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def put(self, calendar_id: str, event_id: str, fields_json: str) -> None:
        self._conn.execute(
            "INSERT INTO calendar_snapshots (calendar_id, event_id, fields_json, saved_at) "
            "VALUES (?, ?, ?, ?) ON CONFLICT (calendar_id, event_id) DO UPDATE SET "
            "fields_json = excluded.fields_json, saved_at = excluded.saved_at",
            (calendar_id, event_id, fields_json, _iso(_now())),
        )

    def get(self, calendar_id: str, event_id: str) -> str | None:
        try:
            row = self._conn.execute(
                "SELECT fields_json FROM calendar_snapshots WHERE calendar_id = ? AND event_id = ?",
                (calendar_id, event_id),
            ).fetchone()
        except sqlite3.Error:
            return None
        return None if row is None else str(row["fields_json"])


# ---- cache -------------------------------------------------------------------


@dataclass(frozen=True)
class CacheEntry:
    key: str
    value_json: str
    updated_at: datetime


class CacheRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def put(self, key: str, value_json: str) -> None:
        self._conn.execute(
            "INSERT INTO cache (key, value_json, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value_json = excluded.value_json, "
            "updated_at = excluded.updated_at",
            (key, value_json, _iso(_now())),
        )

    def get(self, key: str) -> CacheEntry | None:
        row = self._conn.execute(
            "SELECT key, value_json, updated_at FROM cache WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        return CacheEntry(
            key=str(row["key"]),
            value_json=str(row["value_json"]),
            updated_at=_parse(str(row["updated_at"])),
        )


# ---- queue (changes pending to sync, phase 2; D-055, plan § 6) ---------------


@dataclass(frozen=True)
class QueueItem:
    id: int
    kind: str
    payload_json: str
    status: QueueStatus
    created_at: datetime
    updated_at: datetime


_SELECT_OPEN = (
    "SELECT id, kind, payload_json, status, created_at, updated_at FROM queue "
    "WHERE kind = ? AND status IN ('pending', 'failed') ORDER BY id"
)
_SELECT_OPEN_WITH_SYNCING = (
    "SELECT id, kind, payload_json, status, created_at, updated_at FROM queue "
    "WHERE kind = ? AND status IN ('pending', 'failed', 'syncing') ORDER BY id"
)
_RECOVER_SYNCING = (
    "UPDATE queue SET status = 'failed', updated_at = ? WHERE kind = ? AND status = 'syncing'"
)


class QueueRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def enqueue(self, kind: str, payload_json: str) -> QueueItem:
        now = _iso(_now())
        cursor = self._conn.execute(
            "INSERT INTO queue (kind, payload_json, status, created_at, updated_at) "
            "VALUES (?, ?, 'pending', ?, ?)",
            (kind, payload_json, now, now),
        )
        if cursor.lastrowid is None:
            raise RuntimeError("SQLite did not return the id of the queue item")
        item = self.get(cursor.lastrowid)
        if item is None:
            raise RuntimeError("queue item disappeared right after insert")
        return item

    def get(self, item_id: int) -> QueueItem | None:
        row = self._conn.execute(
            "SELECT id, kind, payload_json, status, created_at, updated_at FROM queue WHERE id = ?",
            (item_id,),
        ).fetchone()
        return _to_queue_item(row) if row is not None else None

    def list_by_status(self, status: QueueStatus) -> list[QueueItem]:
        rows = self._conn.execute(
            "SELECT id, kind, payload_json, status, created_at, updated_at "
            "FROM queue WHERE status = ? ORDER BY id",
            (status,),
        ).fetchall()
        return [_to_queue_item(row) for row in rows]

    def set_status(self, item_id: int, status: QueueStatus) -> bool:
        cursor = self._conn.execute(
            "UPDATE queue SET status = ?, updated_at = ? WHERE id = ?",
            (status, _iso(_now()), item_id),
        )
        return cursor.rowcount == 1

    def list_open(self, kind: str, *, include_syncing: bool = False) -> list[QueueItem]:
        """Items of ``kind`` still to be done (``pending`` or ``failed``, and ``syncing`` if asked),
        oldest first."""
        query = _SELECT_OPEN_WITH_SYNCING if include_syncing else _SELECT_OPEN
        rows = self._conn.execute(query, (kind,)).fetchall()
        return [_to_queue_item(row) for row in rows]

    def recover_syncing(self, kind: str) -> int:
        """Rows left ``syncing`` by a process that died mid-batch go back to ``failed``, so the
        next sync sends them again (the Notion update is idempotent). Returns how many."""
        cursor = self._conn.execute(_RECOVER_SYNCING, (_iso(_now()), kind))
        return cursor.rowcount

    def update(self, item_id: int, status: QueueStatus, payload_json: str) -> bool:
        """Replace the status and the payload of one item (for example, to coalesce a change)."""
        cursor = self._conn.execute(
            "UPDATE queue SET status = ?, payload_json = ?, updated_at = ? WHERE id = ?",
            (status, payload_json, _iso(_now()), item_id),
        )
        return cursor.rowcount == 1

    def delete(self, item_id: int) -> bool:
        """Remove an item that no longer has to be done (a cancelled change)."""
        cursor = self._conn.execute("DELETE FROM queue WHERE id = ?", (item_id,))
        return cursor.rowcount == 1


def _to_queue_item(row: sqlite3.Row) -> QueueItem:
    return QueueItem(
        id=int(row["id"]),
        kind=str(row["kind"]),
        payload_json=str(row["payload_json"]),
        status=row["status"],
        created_at=_parse(str(row["created_at"])),
        updated_at=_parse(str(row["updated_at"])),
    )


# ---- progress (key/value for batch jobs) -------------------------------------


@dataclass(frozen=True)
class ProgressEntry:
    key: str
    value: str
    updated_at: datetime


class ProgressRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def set(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO progress (key, value, updated_at) VALUES (?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value, "
            "updated_at = excluded.updated_at",
            (key, value, _iso(_now())),
        )

    def get(self, key: str) -> ProgressEntry | None:
        row = self._conn.execute(
            "SELECT key, value, updated_at FROM progress WHERE key = ?", (key,)
        ).fetchone()
        if row is None:
            return None
        return ProgressEntry(
            key=str(row["key"]),
            value=str(row["value"]),
            updated_at=_parse(str(row["updated_at"])),
        )


# ---- meta (schema version and small flags) -----------------------------------


class MetaRepository:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def set(self, key: str, value: str) -> None:
        self._conn.execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def get(self, key: str) -> str | None:
        row = self._conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row is not None else None
