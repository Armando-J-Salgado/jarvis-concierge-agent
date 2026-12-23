"""Migration 10 (plan phase 4, D-091): the ``kept`` status and the ``mail_reason`` column of an
action. Rows written before the migration keep their values and their batch id."""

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


def test_the_kept_status_is_accepted_and_a_done_action_can_move_to_it(
    conn: sqlite3.Connection,
) -> None:
    repo = ActionsRepository(conn)
    done = repo.add(
        action_type="executed",
        capability="mail",
        description="Moved to trash",
        call_json="{}",
        inverse_json="{}",
        status="done",
    )

    moved = repo.transition(done.id, "done", "kept")

    fetched = repo.get(done.id)
    assert moved is True
    assert fetched is not None
    assert fetched.status == "kept"


def test_mail_reason_is_stored_and_read_back(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)

    record = repo.add(
        action_type="executed",
        capability="mail",
        description="Moved to trash",
        call_json="{}",
        inverse_json=None,
        status="done",
        sender="PedidosYa",
        subject="Regalo",
        mail_reason="Promotions",
    )

    fetched = repo.get(record.id)
    assert fetched is not None
    assert (fetched.sender, fetched.subject, fetched.mail_reason) == (
        "PedidosYa",
        "Regalo",
        "Promotions",
    )


def test_a_new_action_without_mail_context_has_no_mail_reason(conn: sqlite3.Connection) -> None:
    record = ActionsRepository(conn).add(
        action_type="executed",
        capability="todos_notion",
        description="Added TO-DO x",
        call_json="{}",
        inverse_json=None,
        status="done",
    )

    assert record.mail_reason is None


def test_migration_ten_keeps_the_rows_and_the_batch_index(tmp_path: Path) -> None:
    connection = connect(tmp_path / "old.db")
    try:
        migrate(connection, MIGRATIONS[:9])
        connection.execute(
            "INSERT INTO actions (type, capability, description, call_json, inverse_json, status, "
            "created_at, updated_at, batch_id) VALUES ('executed', 'mail', 'Moved', '{}', NULL, "
            "'done', '2026-12-22T10:00:00+00:00', '2026-12-22T10:00:00+00:00', 'batch-1')"
        )
        migrate(connection)

        row = connection.execute("SELECT status, batch_id FROM actions").fetchone()
        index = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'index' AND name = 'actions_batch'"
        ).fetchone()
    finally:
        connection.close()

    assert tuple(row) == ("done", "batch-1")
    assert index is not None
