import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from jarvis.store.db import connect
from jarvis.store.migrations import MIGRATIONS, Migration, migrate
from jarvis.store.repositories import (
    ActionsRepository,
    CacheRepository,
    CalendarSnapshotsRepository,
    MetaRepository,
    ObservedResourcesRepository,
    ProgressRepository,
    QueueRepository,
)

EXPECTED_TABLES = {"actions", "observed_resources", "cache", "queue", "progress", "meta"}


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {str(row[0]) for row in rows}


# ---- connection --------------------------------------------------------------


def test_connect_creates_missing_directory_and_uses_wal(tmp_path: Path) -> None:
    connection = connect(tmp_path / "nested" / "jarvis.db")

    try:
        assert (tmp_path / "nested" / "jarvis.db").exists()
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    finally:
        connection.close()


def test_connect_enables_foreign_keys(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")

    try:
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    finally:
        connection.close()


# ---- migrations --------------------------------------------------------------


def test_migration_one_creates_the_plan_tables(conn: sqlite3.Connection) -> None:
    assert _tables(conn) >= EXPECTED_TABLES


def test_migrate_records_schema_version_in_meta(conn: sqlite3.Connection) -> None:
    latest = max(version for version, _ in MIGRATIONS)

    assert MetaRepository(conn).get("schema_version") == str(latest)


def test_migrate_is_idempotent(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    try:
        migrate(connection)
        ActionsRepository(connection).add(
            action_type="executed",
            capability="calendar",
            description="kept",
            call_json="{}",
            inverse_json=None,
            status="done",
        )

        migrate(connection)

        assert (
            connection.execute("SELECT COUNT(*) FROM actions WHERE status = 'done'").fetchone()[0]
            == 1
        )
        rows = connection.execute("SELECT COUNT(*) FROM meta WHERE key = 'schema_version'")
        assert rows.fetchone()[0] == 1
    finally:
        connection.close()


def test_failing_migration_rolls_back_the_whole_step(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    broken: tuple[Migration, ...] = (
        (
            1,
            (
                "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
                "CREATE TABLE first_step (id INTEGER PRIMARY KEY)",
            ),
        ),
        (2, ("CREATE TABLE second_step (id INTEGER PRIMARY KEY)", "THIS IS NOT SQL")),
    )
    try:
        with pytest.raises(sqlite3.Error):
            migrate(connection, broken)

        assert "first_step" not in _tables(connection)
        assert "second_step" not in _tables(connection)
        assert "meta" not in _tables(connection)
    finally:
        connection.close()


def test_migrate_applies_only_pending_migrations(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    try:
        migrate(
            connection, ((1, ("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",)),)
        )
        migrate(
            connection,
            (
                (1, ("CREATE TABLE should_not_exist (id INTEGER)",)),
                (2, ("CREATE TABLE added_later (id INTEGER)",)),
            ),
        )

        assert "should_not_exist" not in _tables(connection)
        assert "added_later" in _tables(connection)
        assert MetaRepository(connection).get("schema_version") == "2"
    finally:
        connection.close()


# ---- actions -----------------------------------------------------------------


def test_actions_add_get_and_change_status(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)
    expires = datetime.now(UTC) + timedelta(hours=24)

    added = repo.add(
        action_type="proposed",
        capability="todos_notion",
        description="Delete project database",
        call_json='{"tool": "notion_delete"}',
        inverse_json=None,
        status="pending",
        expires_at=expires,
    )

    fetched = repo.get(added.id)
    assert fetched is not None
    assert fetched.action_type == "proposed"
    assert fetched.status == "pending"
    assert fetched.expires_at is not None
    assert fetched.expires_at.replace(microsecond=0) == expires.replace(microsecond=0)

    assert repo.set_status(added.id, "accepted") is True
    updated = repo.get(added.id)
    assert updated is not None
    assert updated.status == "accepted"
    assert updated.updated_at >= added.updated_at


def test_actions_get_missing_returns_none(conn: sqlite3.Connection) -> None:
    assert ActionsRepository(conn).get(999) is None
    assert ActionsRepository(conn).set_status(999, "done") is False


def test_actions_list_filters_by_status(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)
    repo.add(
        action_type="executed",
        capability="calendar",
        description="event",
        call_json="{}",
        inverse_json="{}",
        status="done",
    )
    repo.add(
        action_type="proposed",
        capability="mail",
        description="label",
        call_json="{}",
        inverse_json=None,
        status="pending",
    )

    assert [a.capability for a in repo.list_by_status("pending")] == ["mail"]


def test_actions_reject_unknown_type_or_status(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO actions "
            "(type, capability, description, call_json, status, created_at, updated_at) "
            "VALUES ('weird', 'mail', 'x', '{}', 'done', 'now', 'now')"
        )


def test_parameters_are_stored_literally(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)
    hostile = "x'); DROP TABLE actions; --"

    added = repo.add(
        action_type="executed",
        capability="mail",
        description=hostile,
        call_json="{}",
        inverse_json=None,
        status="done",
    )

    fetched = repo.get(added.id)
    assert fetched is not None
    assert fetched.description == hostile
    assert "actions" in _tables(conn)


# ---- observed resources ------------------------------------------------------


def test_observed_resource_add_is_idempotent(conn: sqlite3.Connection) -> None:
    repo = ObservedResourcesRepository(conn)

    assert repo.add("notion_page", "page-1", "notion-search") is True
    assert repo.add("notion_page", "page-1", "notion-search") is False

    items = repo.list_by_type("notion_page")
    assert [item.resource_id for item in items] == ["page-1"]
    assert items[0].source_tool == "notion-search"


def test_observed_has_reports_known_ids_only(conn: sqlite3.Connection) -> None:
    repo = ObservedResourcesRepository(conn)
    repo.add("notion", "a" * 32, "notion-create-pages")

    assert repo.has("notion", "a" * 32) is True
    assert repo.has("notion", "b" * 32) is False
    assert repo.has("gmail_thread", "a" * 32) is False


# ---- cache -------------------------------------------------------------------


def test_cache_put_get_and_update(conn: sqlite3.Connection) -> None:
    repo = CacheRepository(conn)

    repo.put("headlines", '{"v": 1}')
    first = repo.get("headlines")
    assert first is not None
    assert first.value_json == '{"v": 1}'

    repo.put("headlines", '{"v": 2}')
    second = repo.get("headlines")
    assert second is not None
    assert second.value_json == '{"v": 2}'
    assert second.updated_at >= first.updated_at


def test_cache_missing_key_returns_none(conn: sqlite3.Connection) -> None:
    assert CacheRepository(conn).get("nothing") is None


# ---- queue -------------------------------------------------------------------


def test_queue_enqueue_get_and_change_status(conn: sqlite3.Connection) -> None:
    repo = QueueRepository(conn)

    item = repo.enqueue("notion_update", '{"page": "p1"}')
    assert item.status == "pending"

    assert repo.set_status(item.id, "done") is True
    fetched = repo.get(item.id)
    assert fetched is not None
    assert fetched.status == "done"
    assert repo.list_by_status("pending") == []


def test_queue_lists_open_items_of_a_kind_in_order(conn: sqlite3.Connection) -> None:
    repo = QueueRepository(conn)
    first = repo.enqueue("todo_status", '{"todo_id": "a"}')
    other = repo.enqueue("other", "{}")
    second = repo.enqueue("todo_status", '{"todo_id": "b"}')
    repo.set_status(first.id, "done")
    failed = repo.enqueue("todo_status", '{"todo_id": "c"}')
    repo.set_status(failed.id, "failed")

    open_items = repo.list_open("todo_status")

    assert [item.id for item in open_items] == [second.id, failed.id]
    assert other.id not in [item.id for item in open_items]


def test_queue_update_replaces_status_and_payload(conn: sqlite3.Connection) -> None:
    repo = QueueRepository(conn)
    item = repo.enqueue("todo_status", '{"status": "pending"}')

    assert repo.update(item.id, "failed", '{"status": "finished"}') is True

    fetched = repo.get(item.id)
    assert fetched is not None
    assert fetched.status == "failed"
    assert fetched.payload_json == '{"status": "finished"}'
    assert repo.update(999, "done", "{}") is False


def test_queue_delete_removes_the_item(conn: sqlite3.Connection) -> None:
    repo = QueueRepository(conn)
    item = repo.enqueue("todo_status", "{}")

    assert repo.delete(item.id) is True
    assert repo.get(item.id) is None
    assert repo.delete(item.id) is False


# ---- progress ----------------------------------------------------------------


def test_progress_set_get_and_change(conn: sqlite3.Connection) -> None:
    repo = ProgressRepository(conn)

    repo.set("import-batch", "10")
    repo.set("import-batch", "20")

    entry = repo.get("import-batch")
    assert entry is not None
    assert entry.value == "20"
    assert repo.get("unknown") is None


# ---- meta --------------------------------------------------------------------


def test_meta_set_and_get(conn: sqlite3.Connection) -> None:
    repo = MetaRepository(conn)

    repo.set("owner-label", "staging")
    assert repo.get("owner-label") == "staging"
    repo.set("owner-label", "production")
    assert repo.get("owner-label") == "production"
    assert repo.get("missing") is None


# ---- actions: compare-and-set transitions (feature 4) -------------------------


def _add_pending(repo: ActionsRepository) -> int:
    added = repo.add(
        action_type="proposed",
        capability="todos_notion",
        description="Deleted Notion pages",
        call_json='{"input":{},"name":"x"}',
        inverse_json=None,
        status="pending",
        expires_at=datetime.now(UTC) + timedelta(hours=24),
    )
    return added.id


def test_actions_transition_changes_status_only_when_expected_matches(
    conn: sqlite3.Connection,
) -> None:
    repo = ActionsRepository(conn)
    action_id = _add_pending(repo)

    assert repo.transition(action_id, "done", "undone") is False
    before = repo.get(action_id)
    assert before is not None
    assert before.status == "pending"

    assert repo.transition(action_id, "pending", "accepted") is True
    assert repo.transition(action_id, "pending", "rejected") is False
    fetched = repo.get(action_id)
    assert fetched is not None
    assert fetched.status == "accepted"


def test_actions_transition_missing_id_returns_false(conn: sqlite3.Connection) -> None:
    assert ActionsRepository(conn).transition(999, "pending", "rejected") is False


def test_actions_set_inverse_stores_inverse_json(conn: sqlite3.Connection) -> None:
    repo = ActionsRepository(conn)
    action_id = _add_pending(repo)

    assert repo.set_inverse(action_id, '{"input":{},"name":"y"}') is True
    fetched = repo.get(action_id)
    assert fetched is not None
    assert fetched.inverse_json == '{"input":{},"name":"y"}'
    assert repo.set_inverse(999, "{}") is False


# ---- migration 2: reason of an action ------------------------------------------

V1_ROW = (
    "INSERT INTO actions (type, capability, description, call_json, inverse_json, status, "
    "created_at, updated_at, expires_at) VALUES ('executed', 'calendar', 'kept', '{}', NULL, "
    "'done', '2026-12-13T12:00:00+00:00', '2026-12-13T12:00:00+00:00', NULL)"
)


def test_migration_two_adds_reason_and_keeps_the_rows_of_version_one(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    try:
        migrate(connection, MIGRATIONS[:1])
        connection.execute(V1_ROW)

        migrate(connection, MIGRATIONS[:2])

        columns = {row[1] for row in connection.execute("PRAGMA table_info(actions)")}
        assert "reason" in columns
        assert MetaRepository(connection).get("schema_version") == "2"
        kept = connection.execute("SELECT description, reason FROM actions").fetchall()
        assert [tuple(row) for row in kept] == [("kept", None)]
    finally:
        connection.close()


def test_migration_two_is_idempotent(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    try:
        migrate(connection, MIGRATIONS[:1])
        connection.execute(V1_ROW)
        migrate(connection, MIGRATIONS[:2])

        migrate(connection, MIGRATIONS[:2])

        assert MetaRepository(connection).get("schema_version") == "2"
        assert (
            connection.execute("SELECT COUNT(*) FROM actions WHERE status = 'done'").fetchone()[0]
            == 1
        )
    finally:
        connection.close()


def test_transition_stores_the_reason_and_a_plain_transition_clears_it(
    conn: sqlite3.Connection,
) -> None:
    repo = ActionsRepository(conn)
    action = repo.add(
        action_type="executed",
        capability="calendar",
        description="Created a calendar event",
        call_json="{}",
        inverse_json="{}",
        status="done",
    )

    assert repo.transition(action.id, "done", "undo_failed", "profile") is True
    failed = repo.get(action.id)
    assert failed is not None
    assert failed.reason == "profile"

    assert repo.transition(action.id, "undo_failed", "undone") is True
    undone = repo.get(action.id)
    assert undone is not None
    assert undone.reason is None


# ---- queue: in-flight rows (migration 3, plan § 6) -----------------------------


def test_queue_accepts_syncing_and_recovers_it_to_failed(conn: sqlite3.Connection) -> None:
    repo = QueueRepository(conn)
    item = repo.enqueue("todo_status", "{}")

    assert repo.set_status(item.id, "syncing") is True
    assert repo.list_open("todo_status") == []
    assert [i.id for i in repo.list_open("todo_status", include_syncing=True)] == [item.id]

    assert repo.recover_syncing("todo_status") == 1
    fetched = repo.get(item.id)
    assert fetched is not None
    assert fetched.status == "failed"
    assert repo.recover_syncing("todo_status") == 0


def test_migration_three_allows_syncing_and_keeps_the_queue_rows(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    try:
        migrate(connection, MIGRATIONS[:2])
        QueueRepository(connection).enqueue("todo_status", '{"todo_id": "a"}')

        migrate(connection)

        repo = QueueRepository(connection)
        rows = repo.list_by_status("pending")
        assert len(rows) == 1
        assert rows[0].payload_json == '{"todo_id": "a"}'
        assert repo.set_status(rows[0].id, "syncing") is True
        assert MetaRepository(connection).get("schema_version") == "11"
    finally:
        connection.close()


def test_migration_five_backfills_the_calendar_pair_of_old_creates(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    try:
        migrate(connection, MIGRATIONS[:4])
        delete = "mcp__claude_ai_Google_Calendar__delete_event"
        rows = [
            f'{{"name":"{delete}","input":{{"calendarId":"cal-1","eventId":"evt_1"}}}}',
            f'{{"name":"{delete}","input":{{"eventId":"evt_2"}}}}',
            '{"name":"mcp__claude_ai_Gmail__trash_message","input":{"messageId":"m1"}}',
        ]
        for inverse in rows:
            connection.execute(
                "INSERT INTO actions (type, capability, description, call_json, inverse_json, "
                "status, created_at, updated_at) VALUES ('executed', 'calendar', 'x', '{}', ?, "
                "'done', '2026-01-01T00:00:00+00:00', '2026-01-01T00:00:00+00:00')",
                (inverse,),
            )

        migrate(connection)

        pairs = connection.execute(
            "SELECT calendar_id, event_id FROM actions ORDER BY id"
        ).fetchall()
        assert [tuple(pair) for pair in pairs] == [
            ("cal-1", "evt_1"),
            ("primary", "evt_2"),
            (None, None),
        ]
    finally:
        connection.close()


def test_migration_six_creates_calendar_snapshots_and_keeps_the_rows(tmp_path: Path) -> None:
    connection = connect(tmp_path / "jarvis.db")
    try:
        migrate(connection, MIGRATIONS[:5])
        connection.execute(
            "INSERT INTO cache (key, value_json, updated_at) VALUES ('dates', '{}', '2026-01-01')"
        )

        migrate(connection)

        assert "calendar_snapshots" in _tables(connection)
        assert connection.execute("SELECT COUNT(*) FROM cache").fetchone()[0] == 1
    finally:
        connection.close()


def test_calendar_snapshots_put_replaces_and_get_reads_by_pair(conn: sqlite3.Connection) -> None:
    repo = CalendarSnapshotsRepository(conn)

    repo.put("primary", "evt_1", '{"summary":"A"}')
    repo.put("primary", "evt_1", '{"summary":"B"}')
    repo.put("cal-2", "evt_1", '{"summary":"C"}')

    assert repo.get("primary", "evt_1") == '{"summary":"B"}'
    assert repo.get("cal-2", "evt_1") == '{"summary":"C"}'
    assert repo.get("primary", "evt_9") is None


def test_calendar_snapshots_get_reads_none_when_the_table_is_missing(
    conn: sqlite3.Connection,
) -> None:
    conn.execute("DROP TABLE calendar_snapshots")

    assert CalendarSnapshotsRepository(conn).get("primary", "evt_1") is None
