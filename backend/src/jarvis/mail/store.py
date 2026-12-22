"""SQLite state of the mail triage (plan phase 4, D-083): the last pass and the decision of each
message it made. Migration 7 creates ``mail_state`` (one row) and ``mail_triage`` (one row per
message). Nothing here holds a sender, a subject or a body: only ids, classes, counts and codes.
"""

import json
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from jarvis.mail.classify import CLASSES

STATE_KEY = "triage"
COUNT_KEYS: tuple[str, ...] = ("read", "trashed", "labeled", "doubtful", "important")
NO_COUNTS: Mapping[str, int] = {key: 0 for key in COUNT_KEYS}


@dataclass(frozen=True)
class MailState:
    """The last pass. ``status`` is ``done``, ``failed`` or ``no_baseline``. ``marker_epoch`` is
    None until a pass has ended (the first triage has no baseline, D-083)."""

    updated_at: str | None = None
    status: str = "none"
    marker_epoch: int | None = None
    seen: tuple[str, ...] = ()
    counts: Mapping[str, int] = field(default_factory=lambda: dict(NO_COUNTS))
    more: bool = False
    missing_labels: tuple[str, ...] = ()


@dataclass(frozen=True)
class MessageResult:
    """What one pass decided for one message: its id, final class, where the class came from, the
    label names that were applied, and whether every write of the message ran."""

    message_id: str
    klass: str
    source: str
    labels: tuple[str, ...]
    status: str


class MailStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def state(self) -> MailState:
        row = self._conn.execute(
            "SELECT updated_at, status, marker_epoch, seen_json, counts_json, more, "
            "missing_labels_json FROM mail_state WHERE key = ?",
            (STATE_KEY,),
        ).fetchone()
        if row is None:
            return MailState()
        counts = {key: 0 for key in COUNT_KEYS}
        counts.update({k: int(v) for k, v in json.loads(row["counts_json"]).items()})
        return MailState(
            updated_at=str(row["updated_at"]) or None,
            status=str(row["status"]),
            marker_epoch=None if row["marker_epoch"] is None else int(row["marker_epoch"]),
            seen=tuple(json.loads(row["seen_json"])),
            counts=counts,
            more=bool(row["more"]),
            missing_labels=tuple(json.loads(row["missing_labels_json"])),
        )

    def save_state(self, state: MailState) -> None:
        self._conn.execute(
            "INSERT INTO mail_state (key, updated_at, status, marker_epoch, seen_json, "
            "counts_json, more, missing_labels_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (key) DO UPDATE SET updated_at = excluded.updated_at, "
            "status = excluded.status, marker_epoch = excluded.marker_epoch, "
            "seen_json = excluded.seen_json, counts_json = excluded.counts_json, "
            "more = excluded.more, missing_labels_json = excluded.missing_labels_json",
            (
                STATE_KEY,
                state.updated_at or "",
                state.status,
                state.marker_epoch,
                json.dumps(list(state.seen)),
                json.dumps(dict(state.counts), sort_keys=True),
                1 if state.more else 0,
                json.dumps(list(state.missing_labels)),
            ),
        )

    def record_results(
        self, pass_id: str, results: Sequence[MessageResult], decided_at: str
    ) -> None:
        self._conn.executemany(
            "INSERT INTO mail_triage (message_id, pass_id, class, source, labels_json, status, "
            "decided_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    item.message_id,
                    pass_id,
                    _checked_class(item.klass),
                    item.source,
                    json.dumps(list(item.labels), ensure_ascii=False),
                    item.status,
                    decided_at,
                )
                for item in results
            ],
        )

    def results_of(self, pass_id: str) -> list[dict[str, Any]]:
        """The decisions of one pass, as stored (ids and codes only)."""
        rows = self._conn.execute(
            "SELECT message_id, class, source, labels_json, status FROM mail_triage "
            "WHERE pass_id = ? ORDER BY id",
            (pass_id,),
        ).fetchall()
        return [
            {
                "message_id": str(row["message_id"]),
                "class": str(row["class"]),
                "source": str(row["source"]),
                "labels": json.loads(row["labels_json"]),
                "status": str(row["status"]),
            }
            for row in rows
        ]


def _checked_class(value: str) -> str:
    if value not in CLASSES:
        raise ValueError("a triage class must be one of the four classes")
    return value
