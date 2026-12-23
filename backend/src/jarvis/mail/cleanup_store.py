"""SQLite state of the inbox cleanup (plan phase 4, § 7, D-088, D-089): one run per Gmail category,
the decision of each message, and the exact write batches. Migration 9 creates the tables.

A message keeps its sender and subject only to show them as plain text in the cleanup view; they
never reach a log (D-050). Nothing here calls Gmail or the model.
"""

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from jarvis.mail.plan import Klass, Source

Category = Literal["promotions", "social", "updates", "primary"]
RunStatus = Literal[
    "simulating", "simulated", "paused", "approved", "executing", "executed", "failed"
]
Phase = Literal["simulate", "execute"]
Action = Literal["trash", "read", "label", "none"]
Result = Literal["done", "gone", "failed"]
BatchStatus = Literal["executed", "failed", "undone", "undo_failed"]

CATEGORIES: tuple[Category, ...] = ("promotions", "social", "updates", "primary")
ACTIONS: tuple[Action, ...] = ("trash", "read", "label", "none")
# The last state of a run that was working when the process stopped (plan, NFR resiliencia).
_WORKING: tuple[RunStatus, ...] = ("simulating", "executing")


@dataclass(frozen=True)
class CleanupRun:
    """One category's run. ``cursor`` is the ``pageToken`` of the next page to read ('' for the
    first page). ``approved`` holds the counts by action the user approved, None before approval."""

    category: Category
    status: RunStatus
    phase: Phase | None
    pause_reason: str | None
    cursor: str
    approved: Mapping[str, int] | None
    updated_at: str


@dataclass(frozen=True)
class CleanupMessage:
    """The decision of one message of a category. ``labels`` are the own-label names its rules
    matched; ``action`` is the main write it plans (trash, read, label or none)."""

    category: Category
    message_id: str
    klass: Klass
    source: Source
    action: Action
    labels: tuple[str, ...]
    sender: str
    subject: str
    excluded: bool
    result: Result | None
    batch_id: str | None


@dataclass(frozen=True)
class CleanupBatch:
    batch_id: str
    category: Category
    status: BatchStatus
    changes: int
    created_at: str


class CleanupStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    # ---- runs ------------------------------------------------------------------

    def run(self, category: Category) -> CleanupRun | None:
        row = self._conn.execute(
            "SELECT category, status, phase, pause_reason, cursor, approved_json, updated_at "
            "FROM cleanup_runs WHERE category = ?",
            (category,),
        ).fetchone()
        return None if row is None else _to_run(row)

    def runs(self) -> list[CleanupRun]:
        rows = self._conn.execute(
            "SELECT category, status, phase, pause_reason, cursor, approved_json, updated_at "
            "FROM cleanup_runs"
        ).fetchall()
        found = [_to_run(row) for row in rows]
        return sorted(found, key=lambda run: CATEGORIES.index(run.category))

    def save_run(self, run: CleanupRun) -> None:
        approved = None if run.approved is None else json.dumps(dict(run.approved), sort_keys=True)
        self._conn.execute(
            "INSERT INTO cleanup_runs (category, status, phase, pause_reason, cursor, "
            "approved_json, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (category) DO UPDATE SET status = excluded.status, "
            "phase = excluded.phase, pause_reason = excluded.pause_reason, "
            "cursor = excluded.cursor, approved_json = excluded.approved_json, "
            "updated_at = excluded.updated_at",
            (
                run.category,
                run.status,
                run.phase,
                run.pause_reason,
                run.cursor,
                approved,
                run.updated_at,
            ),
        )

    def recover_interrupted(self, now: str) -> int:
        """A run that was simulating or executing when the process stopped is paused, so that the
        same endpoint resumes it (NFR resiliencia). Returns how many runs changed."""
        changed = 0
        for run in self.runs():
            if run.status not in _WORKING:
                continue
            self.save_run(
                CleanupRun(
                    category=run.category,
                    status="paused",
                    phase=run.phase or ("execute" if run.status == "executing" else "simulate"),
                    pause_reason="restart",
                    cursor=run.cursor,
                    approved=run.approved,
                    updated_at=now,
                )
            )
            changed += 1
        return changed

    # ---- messages --------------------------------------------------------------

    def decided_ids(self, category: Category) -> set[str]:
        rows = self._conn.execute(
            "SELECT message_id FROM cleanup_messages WHERE category = ?", (category,)
        ).fetchall()
        return {str(row["message_id"]) for row in rows}

    def save_messages(self, messages: Sequence[CleanupMessage], decided_at: str) -> None:
        self._conn.executemany(
            "INSERT OR IGNORE INTO cleanup_messages (category, message_id, klass, source, action, "
            "labels_json, sender, subject, excluded, result, batch_id, decided_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, NULL, ?)",
            [
                (
                    item.category,
                    item.message_id,
                    item.klass,
                    item.source,
                    item.action,
                    json.dumps(list(item.labels), ensure_ascii=False),
                    item.sender,
                    item.subject,
                    decided_at,
                )
                for item in messages
            ],
        )

    def list_messages(
        self, category: Category, *, action: Action | None, offset: int, limit: int
    ) -> tuple[int, list[CleanupMessage]]:
        """A page of the messages of a category, optionally of one action, and the total."""
        if action is None:
            total = self._conn.execute(
                "SELECT COUNT(*) FROM cleanup_messages WHERE category = ?", (category,)
            ).fetchone()[0]
            rows = self._conn.execute(
                "SELECT * FROM cleanup_messages WHERE category = ? ORDER BY rowid LIMIT ? OFFSET ?",
                (category, limit, offset),
            ).fetchall()
        else:
            total = self._conn.execute(
                "SELECT COUNT(*) FROM cleanup_messages WHERE category = ? AND action = ?",
                (category, action),
            ).fetchone()[0]
            rows = self._conn.execute(
                "SELECT * FROM cleanup_messages WHERE category = ? AND action = ? "
                "ORDER BY rowid LIMIT ? OFFSET ?",
                (category, action, limit, offset),
            ).fetchall()
        return int(total), [_to_message(row) for row in rows]

    def set_excluded(self, category: Category, ids: Sequence[str], excluded: bool) -> int:
        """Marks the listed messages (only those of the category). Returns how many changed."""
        changed = 0
        for message_id in ids:
            cursor = self._conn.execute(
                "UPDATE cleanup_messages SET excluded = ? WHERE category = ? AND message_id = ?",
                (1 if excluded else 0, category, message_id),
            )
            changed += cursor.rowcount
        return changed

    def approved_messages(self, category: Category) -> list[CleanupMessage]:
        """What a run may write: not excluded, a planned write, and no result yet."""
        rows = self._conn.execute(
            "SELECT * FROM cleanup_messages WHERE category = ? AND excluded = 0 "
            "AND action != 'none' AND result IS NULL ORDER BY rowid",
            (category,),
        ).fetchall()
        return [_to_message(row) for row in rows]

    def mark_result(
        self, category: Category, message_id: str, result: Result, batch_id: str | None
    ) -> None:
        self._conn.execute(
            "UPDATE cleanup_messages SET result = ?, batch_id = ? "
            "WHERE category = ? AND message_id = ?",
            (result, batch_id, category, message_id),
        )

    def close_open_as_gone(self, category: Category) -> int:
        """The approved messages the run never met again are gone (read or moved meanwhile)."""
        cursor = self._conn.execute(
            "UPDATE cleanup_messages SET result = 'gone' WHERE category = ? AND excluded = 0 "
            "AND action != 'none' AND result IS NULL",
            (category,),
        )
        return cursor.rowcount

    def action_counts(self, category: Category) -> dict[str, int]:
        """The messages of a category by planned action, not counting the excluded ones."""
        counts: dict[str, int] = {action: 0 for action in ACTIONS}
        rows = self._conn.execute(
            "SELECT action, COUNT(*) AS n FROM cleanup_messages WHERE category = ? "
            "AND excluded = 0 GROUP BY action",
            (category,),
        ).fetchall()
        for row in rows:
            counts[str(row["action"])] = int(row["n"])
        return counts

    def excluded_count(self, category: Category) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) FROM cleanup_messages WHERE category = ? AND excluded = 1",
            (category,),
        ).fetchone()
        return int(row[0])

    def result_counts(self, category: Category) -> dict[str, int]:
        counts = {"done": 0, "gone": 0, "failed": 0}
        rows = self._conn.execute(
            "SELECT result, COUNT(*) AS n FROM cleanup_messages WHERE category = ? "
            "AND result IS NOT NULL GROUP BY result",
            (category,),
        ).fetchall()
        for row in rows:
            counts[str(row["result"])] = int(row["n"])
        return counts

    def handled_ids(self) -> frozenset[str]:
        """Every message a run has already written or found gone: the daily triage skips them."""
        rows = self._conn.execute(
            "SELECT message_id FROM cleanup_messages WHERE result IS NOT NULL"
        ).fetchall()
        return frozenset(str(row["message_id"]) for row in rows)

    # ---- batches ---------------------------------------------------------------

    def add_batch(
        self, batch_id: str, category: Category, *, changes: int, status: BatchStatus, now: str
    ) -> None:
        self._conn.execute(
            "INSERT INTO cleanup_batches (batch_id, category, status, changes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (batch_id, category, status, changes, now, now),
        )

    def set_batch_status(self, batch_id: str, status: BatchStatus, now: str) -> None:
        self._conn.execute(
            "UPDATE cleanup_batches SET status = ?, updated_at = ? WHERE batch_id = ?",
            (status, now, batch_id),
        )

    def batch(self, batch_id: str) -> CleanupBatch | None:
        row = self._conn.execute(
            "SELECT batch_id, category, status, changes, created_at FROM cleanup_batches "
            "WHERE batch_id = ?",
            (batch_id,),
        ).fetchone()
        return None if row is None else _to_batch(row)

    def batches(self, category: Category) -> list[CleanupBatch]:
        rows = self._conn.execute(
            "SELECT batch_id, category, status, changes, created_at FROM cleanup_batches "
            "WHERE category = ? ORDER BY rowid",
            (category,),
        ).fetchall()
        return [_to_batch(row) for row in rows]


def _to_run(row: sqlite3.Row) -> CleanupRun:
    approved_raw = row["approved_json"]
    approved = (
        None
        if approved_raw is None
        else {str(k): int(v) for k, v in json.loads(approved_raw).items()}
    )
    return CleanupRun(
        category=row["category"],
        status=row["status"],
        phase=row["phase"],
        pause_reason=row["pause_reason"],
        cursor=str(row["cursor"]),
        approved=approved,
        updated_at=str(row["updated_at"]),
    )


def _to_message(row: sqlite3.Row) -> CleanupMessage:
    return CleanupMessage(
        category=row["category"],
        message_id=str(row["message_id"]),
        klass=row["klass"],
        source=row["source"],
        action=row["action"],
        labels=tuple(json.loads(row["labels_json"])),
        sender=str(row["sender"]),
        subject=str(row["subject"]),
        excluded=bool(row["excluded"]),
        result=row["result"],
        batch_id=row["batch_id"],
    )


def _to_batch(row: sqlite3.Row) -> CleanupBatch:
    return CleanupBatch(
        batch_id=str(row["batch_id"]),
        category=row["category"],
        status=row["status"],
        changes=int(row["changes"]),
        created_at=str(row["created_at"]),
    )
