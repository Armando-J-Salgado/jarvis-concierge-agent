"""The summaries kept in SQLite (phase 5, D-097): one row per run, with its text, its sections, its
stale marks, whether it came from the fallback, and the quota before and after it.

A row is ``running`` while the summary works. A row a dead process left ``running`` becomes
``failed`` with the reason ``restart`` when the server starts (the summary always ends).
"""

import json
import sqlite3
from typing import Any

RUNNING = "running"
DONE = "done"
FAILED = "failed"
RESTART_REASON = "restart"
# The informational mail of a summary lives in its sections JSON, under this key (no migration).
INFORMATIONAL_KEY = "informational"


class SummaryStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def start(self, created_at: str, quota_before: dict[str, Any] | None) -> int:
        cursor = self._conn.execute(
            "INSERT INTO summaries (created_at, status, quota_before_json) VALUES (?, ?, ?)",
            (created_at, RUNNING, _dump(quota_before)),
        )
        return int(cursor.lastrowid or 0)

    def finish(
        self,
        summary_id: int,
        *,
        text: str,
        sections: dict[str, Any],
        stale: list[dict[str, str]],
        fallback: bool,
        quota_after: dict[str, Any] | None,
        informational: list[dict[str, str]] | None = None,
    ) -> None:
        stored = {**sections, INFORMATIONAL_KEY: informational or []}
        self._conn.execute(
            "UPDATE summaries SET status = ?, text = ?, sections_json = ?, stale_json = ?, "
            "fallback = ?, quota_after_json = ? WHERE id = ?",
            (
                DONE,
                text,
                _dump(stored),
                _dump(stale),
                1 if fallback else 0,
                _dump(quota_after),
                summary_id,
            ),
        )

    def fail(self, summary_id: int, reason: str, quota_after: dict[str, Any] | None) -> None:
        self._conn.execute(
            "UPDATE summaries SET status = ?, reason = ?, quota_after_json = ? WHERE id = ?",
            (FAILED, reason, _dump(quota_after), summary_id),
        )

    def recover_interrupted(self) -> int:
        """Rows a dead process left running become failed (restart). Returns how many."""
        cursor = self._conn.execute(
            "UPDATE summaries SET status = ?, reason = ? WHERE status = ?",
            (FAILED, RESTART_REASON, RUNNING),
        )
        return cursor.rowcount

    def latest(self) -> dict[str, Any] | None:
        """The last summary as ``GET /summary`` shows it, or None when there is none."""
        row = self._conn.execute(
            "SELECT id, created_at, status, text, sections_json, stale_json, fallback, reason, "
            "quota_before_json, quota_after_json FROM summaries ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        stale = _load(row["stale_json"]) or []
        stored = _load(row["sections_json"])
        informational = stored.pop(INFORMATIONAL_KEY, []) if stored is not None else []
        return {
            "id": int(row["id"]),
            "created_at": str(row["created_at"]),
            "status": str(row["status"]),
            "text": row["text"],
            "sections": stored,
            "informational": informational,
            "fallback": None if row["fallback"] is None else bool(row["fallback"]),
            "quota_before": _load(row["quota_before_json"]),
            "quota_after": _load(row["quota_after_json"]),
            "stale_sections": stale,
            "reason": row["reason"],
        }


def _dump(value: Any) -> str | None:
    # Key order is kept: the sections are stored in their fixed order (D-095).
    return None if value is None else json.dumps(value, ensure_ascii=False)


def _load(value: str | None) -> Any:
    return None if value is None else json.loads(value)
