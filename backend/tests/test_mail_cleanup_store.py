"""The SQLite state of the inbox cleanup (plan phase 4, § 7, migration 9): runs, messages and
batches. Nothing here calls Gmail or the model (D-012)."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from jarvis.mail.cleanup_store import (
    Action,
    Category,
    CleanupMessage,
    CleanupRun,
    CleanupStore,
    Phase,
    RunStatus,
)
from jarvis.store.db import connect
from jarvis.store.migrations import MIGRATIONS, migrate
from jarvis.store.repositories import ActionsRepository

NOW = "2026-12-22T10:00:00+00:00"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def _run(
    category: Category,
    status: RunStatus,
    phase: Phase | None = None,
    pause_reason: str | None = None,
    cursor: str = "",
) -> CleanupRun:
    return CleanupRun(
        category=category,
        status=status,
        phase=phase,
        pause_reason=pause_reason,
        cursor=cursor,
        approved=None,
        updated_at=NOW,
    )


def _message(
    message_id: str, action: Action = "trash", category: Category = "promotions"
) -> CleanupMessage:
    return CleanupMessage(
        category=category,
        message_id=message_id,
        klass="junk" if action == "trash" else "informational",
        source="category",
        action=action,
        labels=("ESEN",) if action == "label" else (),
        sender="shop@example.net",
        subject="Oferta",
        excluded=False,
        result=None,
        batch_id=None,
    )


def test_migration_nine_is_the_latest_and_keeps_existing_actions(tmp_path: Path) -> None:
    connection = connect(tmp_path / "old.db")
    migrate(connection, tuple(m for m in MIGRATIONS if m[0] <= 8))
    connection.execute(
        "INSERT INTO actions (type, capability, description, call_json, inverse_json, status, "
        "created_at, updated_at) VALUES ('executed', 'mail', 'x', '{}', NULL, 'done', ?, ?)",
        (NOW, NOW),
    )
    migrate(connection)

    row = connection.execute("SELECT batch_id FROM actions").fetchone()
    assert row["batch_id"] is None
    assert max(version for version, _ in MIGRATIONS) == 10
    connection.close()


def test_a_run_is_saved_and_read_back_with_its_pause(conn: sqlite3.Connection) -> None:
    store = CleanupStore(conn)
    assert store.run("promotions") is None

    store.save_run(_run("promotions", "simulating", phase="simulate"))
    store.save_run(_run("promotions", "paused", "simulate", "quota", "t2"))

    run = store.run("promotions")
    assert run is not None
    assert (run.status, run.phase, run.pause_reason, run.cursor) == (
        "paused",
        "simulate",
        "quota",
        "t2",
    )


def test_messages_are_saved_once_and_listed_by_action(conn: sqlite3.Connection) -> None:
    store = CleanupStore(conn)
    store.save_messages([_message("m1"), _message("m2"), _message("m3", "none")], NOW)

    assert store.decided_ids("promotions") == {"m1", "m2", "m3"}
    total, items = store.list_messages("promotions", action="trash", offset=0, limit=50)
    assert total == 2
    assert {item.message_id for item in items} == {"m1", "m2"}
    assert store.action_counts("promotions") == {"trash": 2, "read": 0, "label": 0, "none": 1}


def test_exclusion_only_changes_the_listed_ids(conn: sqlite3.Connection) -> None:
    store = CleanupStore(conn)
    store.save_messages([_message("m1"), _message("m2")], NOW)

    changed = store.set_excluded("promotions", ["m1", "nope"], True)

    assert changed == 1
    _, items = store.list_messages("promotions", action=None, offset=0, limit=50)
    assert {item.message_id: item.excluded for item in items} == {"m1": True, "m2": False}


def test_handled_ids_are_the_messages_with_a_result(conn: sqlite3.Connection) -> None:
    store = CleanupStore(conn)
    store.save_messages([_message("m1"), _message("m2")], NOW)
    store.mark_result("promotions", "m1", "done", batch_id="b1")

    assert store.handled_ids() == frozenset({"m1"})


def test_approved_messages_leave_out_excluded_none_and_finished_ones(
    conn: sqlite3.Connection,
) -> None:
    store = CleanupStore(conn)
    store.save_messages(
        [_message("m1"), _message("m2"), _message("m3", "none"), _message("m4", "label")], NOW
    )
    store.set_excluded("promotions", ["m2"], True)
    store.mark_result("promotions", "m4", "done", batch_id="b1")

    assert [m.message_id for m in store.approved_messages("promotions")] == ["m1"]


def test_open_approved_messages_become_gone_at_the_end(conn: sqlite3.Connection) -> None:
    store = CleanupStore(conn)
    store.save_messages([_message("m1"), _message("m2")], NOW)
    store.mark_result("promotions", "m1", "done", batch_id="b1")

    assert store.close_open_as_gone("promotions") == 1
    assert store.result_counts("promotions") == {"done": 1, "gone": 1, "failed": 0}


def test_batches_are_listed_per_category_with_their_status(conn: sqlite3.Connection) -> None:
    store = CleanupStore(conn)
    store.add_batch("b1", "promotions", changes=20, status="executed", now=NOW)
    store.add_batch("b2", "social", changes=3, status="executed", now=NOW)
    store.set_batch_status("b1", "undone", NOW)

    batches = store.batches("promotions")
    assert [(b.batch_id, b.status, b.changes) for b in batches] == [("b1", "undone", 20)]
    assert store.batch("b2") is not None


def test_recover_pauses_runs_that_were_working(conn: sqlite3.Connection) -> None:
    store = CleanupStore(conn)
    store.save_run(_run("promotions", "executing", phase="execute"))
    store.save_run(_run("social", "simulating", phase="simulate"))
    store.save_run(_run("updates", "simulated", phase="simulate"))

    assert store.recover_interrupted(NOW) == 2

    promotions = store.run("promotions")
    social = store.run("social")
    updates = store.run("updates")
    assert promotions is not None and promotions.status == "paused"
    assert promotions.phase == "execute"
    assert social is not None and social.pause_reason == "restart"
    assert updates is not None and updates.status == "simulated"


def test_the_actions_repository_keeps_the_batch_of_an_action(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)
    record = repo.add(
        action_type="executed",
        capability="mail",
        description="Moved to trash",
        call_json="{}",
        inverse_json=None,
        status="done",
        batch_id="b1",
    )

    assert record.batch_id == "b1"
    assert [a.id for a in repo.list_by_batch("b1")] == [record.id]
