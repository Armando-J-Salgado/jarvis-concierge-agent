"""Migration 8 (plan phase 4, D-082, D-087): the ``question`` action type, its statuses and its
columns. Rows written before the migration keep their values."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from jarvis.store.db import connect
from jarvis.store.migrations import MIGRATIONS, migrate
from jarvis.store.repositories import ActionsRepository


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def test_the_question_type_and_its_statuses_are_accepted(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)

    question = repo.add(
        action_type="question",
        capability="mail",
        description="Doubtful email",
        call_json="{}",
        inverse_json=None,
        status="pending",
        message_id="msg1",
        sender="a@example.org",
        subject="Hola",
        snippet="Texto",
        options=("important", "informational", "junk"),
    )

    assert question.action_type == "question"
    assert question.message_id == "msg1"
    assert question.sender == "a@example.org"
    assert question.subject == "Hola"
    assert question.snippet == "Texto"
    assert question.options == ("important", "informational", "junk")
    assert question.answer is None
    assert repo.transition(question.id, "pending", "answered", None, answer="junk")
    answered = repo.get(question.id)
    assert answered is not None
    assert answered.status == "answered"
    assert answered.answer == "junk"


def test_a_question_can_be_dismissed(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)
    question = repo.add(
        action_type="question",
        capability="mail",
        description="Doubtful email",
        call_json="{}",
        inverse_json=None,
        status="pending",
        message_id="msg2",
        sender="b@example.org",
        subject="Hola",
        snippet="Texto",
        options=("important", "informational", "junk"),
    )

    assert repo.transition(question.id, "pending", "dismissed", "message_gone")
    dismissed = repo.get(question.id)
    assert dismissed is not None
    assert (dismissed.status, dismissed.reason) == ("dismissed", "message_gone")


def test_pending_question_for_finds_only_the_pending_question_of_a_message(
    conn: sqlite3.Connection,
) -> None:
    repo = ActionsRepository(conn)
    first = repo.add(
        action_type="question",
        capability="mail",
        description="Doubtful email",
        call_json="{}",
        inverse_json=None,
        status="pending",
        message_id="msg3",
        sender="c@example.org",
        subject="Uno",
        snippet="x",
        options=("important", "informational", "junk"),
    )

    assert repo.pending_question_for("msg3") is not None
    assert repo.pending_question_for("other") is None
    repo.transition(first.id, "pending", "answered", None, answer="important")
    assert repo.pending_question_for("msg3") is None


def test_rows_from_before_the_migration_keep_their_values(tmp_path: Path) -> None:
    connection = connect(tmp_path / "old.db")
    try:
        previous = tuple(m for m in MIGRATIONS if m[0] < 8)
        migrate(connection, previous)
        connection.execute(
            "INSERT INTO actions (type, capability, description, call_json, inverse_json, status, "
            "created_at, updated_at, reason) VALUES ('executed', 'mail', 'Old', '{}', NULL, "
            "'done', '2026-12-01T00:00:00+00:00', '2026-12-01T00:00:00+00:00', 'kept')"
        )
        connection.commit()

        migrate(connection)

        row = connection.execute(
            "SELECT description, status, reason, message_id FROM actions"
        ).fetchone()
        assert tuple(row) == ("Old", "done", "kept", None)
        version = connection.execute(
            "SELECT value FROM meta WHERE key = 'schema_version'"
        ).fetchone()
        assert version[0] == "11"
    finally:
        connection.close()
