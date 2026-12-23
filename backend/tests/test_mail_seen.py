"""The local memory of the important and informational mail (phase 5, D-096): what the triage
stores per message, the window of "today", the read mark Jarvis sets, and what never gets stored."""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from jarvis.mail.model import MailMessage
from jarvis.mail.seen import SNIPPET_MAX_LENGTH, SUBJECT_MAX_LENGTH, SeenStore
from jarvis.store.db import connect
from jarvis.store.migrations import migrate

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def _message(
    message_id: str,
    *,
    hours_ago: float = 1.0,
    display_name: str = "Ana Ruiz",
    subject: str = "Contract to sign",
    snippet: str = "Please sign by Friday.",
) -> MailMessage:
    return MailMessage(
        id=message_id,
        thread_id="t-" + message_id,
        sender="ana@example.com",
        sender_domain="example.com",
        display_name=display_name,
        subject=subject,
        snippet=snippet,
        date=NOW - timedelta(hours=hours_ago),
        label_ids=("UNREAD", "INBOX"),
    )


def test_record_keeps_sender_subject_snippet_and_date(conn: sqlite3.Connection) -> None:
    store = SeenStore(conn)

    store.record("p1", [(_message("m1"), "important")], read_ids=(), decided_at=NOW)

    rows = store.important_since(NOW - timedelta(hours=24))
    assert len(rows) == 1
    assert rows[0].message_id == "m1"
    assert rows[0].sender_name == "Ana Ruiz"
    assert rows[0].sender == "ana@example.com"
    assert rows[0].subject == "Contract to sign"
    assert rows[0].snippet == "Please sign by Friday."
    assert rows[0].date == NOW - timedelta(hours=1)


def test_sender_name_falls_back_to_the_address(conn: sqlite3.Connection) -> None:
    store = SeenStore(conn)

    store.record("p1", [(_message("m1", display_name=""), "important")], (), NOW)

    assert store.important_since(NOW - timedelta(hours=24))[0].sender_name == "ana@example.com"


def test_only_important_and_informational_are_stored(conn: sqlite3.Connection) -> None:
    store = SeenStore(conn)

    store.record(
        "p1",
        [
            (_message("m1"), "important"),
            (_message("m2"), "junk"),
            (_message("m3"), "doubtful"),
            (_message("m4"), "informational"),
        ],
        (),
        NOW,
    )

    assert [r.message_id for r in store.important_since(NOW - timedelta(hours=24))] == ["m1"]
    assert [r.message_id for r in store.informational_since(NOW - timedelta(hours=24))] == ["m4"]


def test_subject_and_snippet_are_cut_to_their_limits(conn: sqlite3.Connection) -> None:
    store = SeenStore(conn)
    long_message = _message("m1", subject="s" * 500, snippet="n" * 500)

    store.record("p1", [(long_message, "important")], (), NOW)

    row = store.important_since(NOW - timedelta(hours=24))[0]
    assert len(row.subject) == SUBJECT_MAX_LENGTH == 200
    assert len(row.snippet) == SNIPPET_MAX_LENGTH == 300


def test_today_window_is_the_last_24_hours(conn: sqlite3.Connection) -> None:
    store = SeenStore(conn)
    store.record(
        "p1",
        [
            (_message("recent", hours_ago=2), "important"),
            (_message("old", hours_ago=30), "important"),
        ],
        (),
        NOW,
    )

    ids = [r.message_id for r in store.important_since(NOW - timedelta(hours=24))]

    assert ids == ["recent"]


def test_a_message_read_by_jarvis_leaves_today(conn: sqlite3.Connection) -> None:
    store = SeenStore(conn)
    store.record("p1", [(_message("m1"), "important")], (), NOW)

    store.record("p2", [], read_ids=("m1",), decided_at=NOW + timedelta(minutes=5))

    assert store.important_since(NOW - timedelta(hours=24)) == []


def test_record_is_idempotent_for_the_same_message(conn: sqlite3.Connection) -> None:
    store = SeenStore(conn)
    store.record("p1", [(_message("m1"), "important")], (), NOW)

    store.record("p2", [(_message("m1"), "important")], (), NOW)

    assert len(store.important_since(NOW - timedelta(hours=24))) == 1


def test_stored_rows_are_plain_text_and_never_a_body(conn: sqlite3.Connection) -> None:
    """The table has no column for a body: the columns are the ones D-096 names."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(mail_seen)").fetchall()}

    assert columns == {
        "message_id",
        "pass_id",
        "klass",
        "sender_name",
        "sender",
        "subject",
        "snippet",
        "date_epoch",
        "date",
        "read_at",
    }


def test_informational_read_by_jarvis_stays_listed_but_important_does_not(
    conn: sqlite3.Connection,
) -> None:
    """The informational list is what Jarvis read for the user; only important mail drops out."""
    store = SeenStore(conn)

    store.record(
        "p1",
        [(_message("m1"), "important"), (_message("m2"), "informational")],
        ("m1", "m2"),
        NOW,
    )

    assert store.important_since(NOW - timedelta(hours=24)) == []
    assert [r.message_id for r in store.informational_since(NOW - timedelta(hours=24))] == ["m2"]
