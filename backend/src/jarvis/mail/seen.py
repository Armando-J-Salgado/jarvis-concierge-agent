"""The important and informational mail of each triage pass, kept locally (phase 5, D-096).

The daily summary names the important mail of the last 24 hours (sender, subject and snippet),
and the detail view lists the informational mail. The triage stores these fields for those two
classes only, in ``mail_seen`` (migration 11). Nothing here is logged: the sender, the subject
and the snippet are plain text for the user's own screens (D-050).

A message counts as read when Jarvis itself marked it read later (``read_at``). A read done in
Gmail is seen only by the next pass that reads the message, which is the limit D-096 accepts.
"""

import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from jarvis.mail.model import MailMessage

SUBJECT_MAX_LENGTH = 200
SNIPPET_MAX_LENGTH = 300
# The classes the triage keeps. The others are not stored (D-096).
SEEN_CLASSES: tuple[str, ...] = ("important", "informational")


@dataclass(frozen=True)
class SeenMessage:
    message_id: str
    klass: str
    sender_name: str
    sender: str
    subject: str
    snippet: str
    date: datetime


_SINCE_QUERY = (
    "SELECT message_id, klass, sender_name, sender, subject, snippet, date_epoch "
    "FROM mail_seen WHERE klass = ? AND date_epoch >= ? ORDER BY date_epoch DESC"
)
_SINCE_UNREAD_QUERY = (
    "SELECT message_id, klass, sender_name, sender, subject, snippet, date_epoch "
    "FROM mail_seen WHERE klass = ? AND date_epoch >= ? AND read_at IS NULL "
    "ORDER BY date_epoch DESC"
)


class SeenStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def record(
        self,
        pass_id: str,
        decided: Sequence[tuple[MailMessage, str]],
        read_ids: Iterable[str],
        decided_at: datetime,
    ) -> None:
        """Stores the important and informational messages of a pass, and marks the ids that
        Jarvis marked read in it. Other classes are skipped."""
        rows = [
            (
                message.id,
                pass_id,
                klass,
                message.display_name or message.sender,
                message.sender,
                message.subject[:SUBJECT_MAX_LENGTH],
                message.snippet[:SNIPPET_MAX_LENGTH],
                int(message.date.timestamp()),
                message.date.astimezone(UTC).isoformat(),
            )
            for message, klass in decided
            if klass in SEEN_CLASSES
        ]
        self._conn.executemany(
            "INSERT OR REPLACE INTO mail_seen (message_id, pass_id, klass, sender_name, sender, "
            "subject, snippet, date_epoch, date, read_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)",
            rows,
        )
        stamp = decided_at.astimezone(UTC).isoformat()
        self._conn.executemany(
            "UPDATE mail_seen SET read_at = ? WHERE message_id = ? AND read_at IS NULL",
            [(stamp, message_id) for message_id in read_ids],
        )

    def important_since(self, since: datetime) -> list[SeenMessage]:
        """Important mail dated at or after ``since`` and not read by Jarvis, newest first."""
        return self._since("important", since, unread_only=True)

    def informational_since(self, since: datetime) -> list[SeenMessage]:
        """Informational mail dated at or after ``since``, newest first, including the mail Jarvis
        marked read: the list shows what Jarvis read for the user."""
        return self._since("informational", since, unread_only=False)

    def _since(self, klass: str, since: datetime, *, unread_only: bool) -> list[SeenMessage]:
        query = _SINCE_UNREAD_QUERY if unread_only else _SINCE_QUERY
        rows = self._conn.execute(query, (klass, int(since.timestamp()))).fetchall()
        return [
            SeenMessage(
                message_id=str(row["message_id"]),
                klass=str(row["klass"]),
                sender_name=str(row["sender_name"]),
                sender=str(row["sender"]),
                subject=str(row["subject"]),
                snippet=str(row["snippet"]),
                date=datetime.fromtimestamp(int(row["date_epoch"]), tz=UTC),
            )
            for row in rows
        ]
