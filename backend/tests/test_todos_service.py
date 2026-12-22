"""TodosService: Refresh, the local queue and the panel (plan § 6, D-057).

Runs against a real SQLite store with a scripted exact runner (no brain, no connector).
"""

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pytest
from support_actions import FakeClock, open_store
from support_todos import (
    PROJECT_DB,
    PROJECT_DS,
    PROJECT_ID,
    TODAY,
    TODO_DB,
    TODO_DS,
    TODO_VIEW_URL,
    Answer,
    Harness,
    answer,
    notion_script,
    project_row,
    query_response,
    sources,
    todo_id,
    todo_row,
)

from jarvis.store.repositories import (
    CacheRepository,
    ObservedResourcesRepository,
    ProductionObservedResourcesRepository,
    QueueRepository,
)
from jarvis.todos.service import InvalidStatusError, UnknownTodoError, WritesBlockedError
from jarvis.tools.model import ToolCall
from jarvis.tools.names import NOTION_FETCH, NOTION_QUERY_DATA_SOURCES


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


def _observe_all(conn: sqlite3.Connection) -> None:
    observed = ObservedResourcesRepository(conn)
    for resource in (TODO_DB, TODO_DS, PROJECT_DB, PROJECT_DS):
        observed.add("notion", resource, "notion-fetch")


def _queued(conn: sqlite3.Connection) -> int:
    return len(QueueRepository(conn).list_open("todo_status"))


def _local_day(day: date) -> datetime:
    return datetime(day.year, day.month, day.day, 12, 0).astimezone()


def _view_url(call: ToolCall) -> str:
    data: Any = call.input.get("data")
    return str(data.get("view_url", "")) if isinstance(data, dict) else ""


# ---- Refresh: what is read and when ------------------------------------------


async def test_staging_without_observed_bases_fetches_both_bases_first(
    conn: sqlite3.Connection,
) -> None:
    harness = Harness(conn, FakeClock())

    outcome = await harness.service.refresh()

    assert outcome.ok is True
    first = harness.exact.batches[0]
    assert [(call.name, dict(call.input)) for call in first[:2]] == [
        (NOTION_FETCH, {"id": TODO_DB}),
        (NOTION_FETCH, {"id": PROJECT_DB}),
    ]
    assert [call.name for call in first[2:]] == [NOTION_QUERY_DATA_SOURCES] * 2


async def test_observed_bases_are_not_fetched_again(conn: sqlite3.Connection) -> None:
    _observe_all(conn)
    harness = Harness(conn, FakeClock())

    await harness.service.refresh()

    assert [call.name for call in harness.exact.batches[0]] == [NOTION_QUERY_DATA_SOURCES] * 2


async def test_production_fetches_unobserved_bases_first(conn: sqlite3.Connection) -> None:
    # D-064: production observes its bases too, in its own store (plan § 6).
    harness = Harness(conn, FakeClock(), observed=ProductionObservedResourcesRepository(conn))

    outcome = await harness.service.refresh()

    assert outcome.ok is True
    first = harness.exact.batches[0]
    assert [(call.name, dict(call.input)) for call in first[:2]] == [
        (NOTION_FETCH, {"id": TODO_DB}),
        (NOTION_FETCH, {"id": PROJECT_DB}),
    ]


async def test_production_observed_bases_are_not_fetched_again(conn: sqlite3.Connection) -> None:
    observed = ProductionObservedResourcesRepository(conn)
    for resource in (TODO_DB, TODO_DS, PROJECT_DB, PROJECT_DS):
        observed.add("notion", resource, "notion-fetch")
    harness = Harness(conn, FakeClock(), observed=observed)

    await harness.service.refresh()

    assert NOTION_FETCH not in [call.name for call in harness.exact.batches[0]]


async def test_staging_observations_do_not_count_for_production(conn: sqlite3.Connection) -> None:
    _observe_all(conn)
    harness = Harness(conn, FakeClock(), observed=ProductionObservedResourcesRepository(conn))

    await harness.service.refresh()

    assert [call.name for call in harness.exact.batches[0]].count(NOTION_FETCH) == 2


async def test_pagination_asks_for_the_next_page_with_its_cursor(conn: sqlite3.Connection) -> None:
    _observe_all(conn)
    pages: dict[object, dict[str, Any]] = {
        None: query_response([todo_row(1, "Primera")], has_more=True, next_cursor="cursor-2"),
        "cursor-2": query_response([todo_row(2, "Segunda")]),
    }

    def respond(call: ToolCall) -> Answer:
        if _view_url(call) == TODO_VIEW_URL:
            return answer(pages[call.input["data"].get("start_cursor")])
        return answer(query_response([project_row()]))

    harness = Harness(conn, FakeClock(), respond=respond)

    outcome = await harness.service.refresh()

    assert outcome.ok is True
    assert len(harness.exact.batches) == 2
    second = harness.exact.batches[1]
    assert len(second) == 1
    assert second[0].input["data"]["start_cursor"] == "cursor-2"
    assert [t.name for t in harness.service.cached_todos()] == ["Primera", "Segunda"]


async def test_unreadable_answer_leaves_the_cache_alone_and_marks_stale(
    conn: sqlite3.Connection,
) -> None:
    _observe_all(conn)
    harness = Harness(conn, FakeClock(), respond=notion_script([todo_row(1, "Antes")]))
    await harness.service.refresh()
    harness.exact.respond = notion_script([{"Status": "Pending"}])  # a row without a url

    outcome = await harness.service.refresh()

    assert outcome.ok is False
    assert outcome.reason == "unreadable"
    assert [t.name for t in harness.service.cached_todos()] == ["Antes"]
    assert harness.panels()[-1]["stale"] is True


async def test_not_executed_query_is_a_failed_refresh(conn: sqlite3.Connection) -> None:
    _observe_all(conn)
    base = notion_script()

    def respond(call: ToolCall) -> Answer:
        if _view_url(call) == TODO_VIEW_URL:
            return ("not_executed", None)
        return base(call)

    harness = Harness(conn, FakeClock(), respond=respond)

    outcome = await harness.service.refresh()

    assert outcome.ok is False
    assert outcome.reason == "not_executed"
    assert harness.panels()[-1]["stale"] is True


async def test_successful_refresh_fills_the_cache_and_emits_the_panel(
    conn: sqlite3.Connection,
) -> None:
    _observe_all(conn)
    rows = [
        todo_row(1, "Hoy", "In progress", end="2026-12-17", project=PROJECT_ID),
        todo_row(2, "Mañana", "Pending", end="2026-12-18"),
        todo_row(3, "Atrasado", "Pending", end="2026-12-14"),
        todo_row(4, "Terminada", "Finished", end="2026-12-17"),
    ]
    clock = FakeClock(_local_day(TODAY))
    harness = Harness(conn, clock, respond=notion_script(rows, [project_row("Sandbox Project A")]))

    outcome = await harness.service.refresh()

    assert outcome.ok is True
    panel = harness.panels()[-1]
    assert [item["name"] for item in panel["today"]] == ["Atrasado", "Hoy"]
    assert [item["name"] for item in panel["tomorrow"]] == ["Mañana"]
    assert panel["today"][1]["project"] == "Sandbox Project A"
    assert panel["today"][0]["overdue"] is True
    assert panel["stale"] is False
    assert panel["pending_sync"] == 0
    assert panel["updated_at"] is not None
    assert CacheRepository(conn).get("todos") is not None
    assert CacheRepository(conn).get("projects") is not None


async def test_refresh_keeps_a_queued_change_on_top_of_the_fresh_read(
    conn: sqlite3.Connection,
) -> None:
    _observe_all(conn)
    harness = Harness(conn, FakeClock(), respond=notion_script([todo_row(1, "Tarea")]))
    await harness.service.refresh()
    harness.service.set_status(todo_id(1), "finished")

    await harness.service.refresh()

    assert [t.status for t in harness.service.cached_todos()] == ["finished"]
    assert _queued(conn) == 1


async def test_refresh_cancels_a_queued_change_already_true_in_notion(
    conn: sqlite3.Connection,
) -> None:
    _observe_all(conn)
    harness = Harness(conn, FakeClock(), respond=notion_script([todo_row(1, "Tarea")]))
    await harness.service.refresh()
    harness.service.set_status(todo_id(1), "in_progress")
    harness.exact.respond = notion_script([todo_row(1, "Tarea", "In progress")])

    await harness.service.refresh()

    assert _queued(conn) == 0


# ---- the local queue (set_status) --------------------------------------------


async def _with_one_todo(conn: sqlite3.Connection) -> Harness:
    _observe_all(conn)
    harness = Harness(conn, FakeClock(), respond=notion_script([todo_row(1, "Tarea")]))
    await harness.service.refresh()
    harness.events.clear()
    return harness


async def test_set_status_updates_the_cache_at_once_without_calling_notion(
    conn: sqlite3.Connection,
) -> None:
    harness = await _with_one_todo(conn)
    batches_before = len(harness.exact.batches)

    updated = harness.service.set_status(todo_id(1), "in_progress")

    assert updated.status == "in_progress"
    assert harness.service.cached_todos()[0].status == "in_progress"
    assert _queued(conn) == 1
    assert len(harness.exact.batches) == batches_before
    assert harness.panels()[-1]["pending_sync"] == 1


async def test_queue_coalesces_changes_and_the_last_one_wins(conn: sqlite3.Connection) -> None:
    harness = await _with_one_todo(conn)

    harness.service.set_status(todo_id(1), "in_progress")
    harness.service.set_status(todo_id(1), "finished")

    items = QueueRepository(conn).list_open("todo_status")
    assert len(items) == 1
    assert '"status":"finished"' in items[0].payload_json
    assert '"status":"pending"' in items[0].payload_json  # the original stays


async def test_returning_to_the_original_status_cancels_the_change(
    conn: sqlite3.Connection,
) -> None:
    harness = await _with_one_todo(conn)

    harness.service.set_status(todo_id(1), "finished")
    harness.service.set_status(todo_id(1), "pending")

    assert _queued(conn) == 0
    assert harness.panels()[-1]["pending_sync"] == 0


async def test_production_refuses_writes_and_queues_nothing(conn: sqlite3.Connection) -> None:
    _observe_all(conn)
    harness = Harness(conn, FakeClock(), writes_allowed=False, respond=notion_script([]))

    with pytest.raises(WritesBlockedError):
        harness.service.set_status(todo_id(1), "finished")
    assert _queued(conn) == 0


async def test_unknown_todo_and_invalid_status_are_refused(conn: sqlite3.Connection) -> None:
    harness = await _with_one_todo(conn)

    with pytest.raises(UnknownTodoError):
        harness.service.set_status(todo_id(99), "finished")
    with pytest.raises(InvalidStatusError):
        harness.service.set_status(todo_id(1), "archived")
    assert _queued(conn) == 0


async def test_failed_query_is_a_failed_refresh_that_keeps_the_cache_and_marks_stale(
    conn: sqlite3.Connection,
) -> None:
    _observe_all(conn)
    base = notion_script()

    def respond(call: ToolCall) -> Answer:
        if _view_url(call) == TODO_VIEW_URL:
            return ("failed", None)
        return base(call)

    harness = Harness(conn, FakeClock(), respond=respond)

    outcome = await harness.service.refresh()

    assert outcome.ok is False
    assert outcome.reason == "failed"
    assert harness.panels()[-1]["stale"] is True
    assert list(harness.service.cached_todos()) == []


# ---- D-062: a finished change waiting to sync stays visible -------------------


async def _with_dated_todo(conn: sqlite3.Connection, update_status: Any = "executed") -> Harness:
    _observe_all(conn)
    rows = [todo_row(1, "Tarea", end=TODAY.isoformat())]
    clock = FakeClock(_local_day(TODAY))
    harness = Harness(conn, clock, respond=notion_script(rows, update_status=update_status))
    await harness.service.refresh()
    harness.events.clear()
    return harness


async def test_finished_change_stays_visible_with_pending_sync_until_it_is_sent(
    conn: sqlite3.Connection,
) -> None:
    harness = await _with_dated_todo(conn)

    harness.service.set_status(todo_id(1), "finished")

    data = harness.panels()[-1]
    assert [item["id"] for item in data["today"]] == [todo_id(1)]
    assert data["today"][0]["status"] == "finished"
    assert data["today"][0]["pending_sync"] is True


async def test_a_todo_without_open_changes_has_pending_sync_false(conn: sqlite3.Connection) -> None:
    harness = await _with_dated_todo(conn)

    assert harness.service.panel_data()["today"][0]["pending_sync"] is False


async def test_finished_change_is_hidden_after_a_successful_sync(conn: sqlite3.Connection) -> None:
    harness = await _with_dated_todo(conn)
    harness.service.set_status(todo_id(1), "finished")

    await harness.service.sync()

    data = harness.service.panel_data()
    assert data["today"] == []
    assert data["pending_sync"] == 0


async def test_a_failed_sync_keeps_the_finished_change_visible(conn: sqlite3.Connection) -> None:
    harness = await _with_dated_todo(conn, update_status="failed")
    harness.service.set_status(todo_id(1), "finished")

    await harness.service.sync()

    data = harness.service.panel_data()
    assert [item["id"] for item in data["today"]] == [todo_id(1)]
    assert data["today"][0]["pending_sync"] is True


async def test_cancelled_change_returns_the_todo_to_its_original_status(
    conn: sqlite3.Connection,
) -> None:
    harness = await _with_dated_todo(conn)
    harness.service.set_status(todo_id(1), "finished")

    harness.service.set_status(todo_id(1), "pending")

    item = harness.service.panel_data()["today"][0]
    assert item["status"] == "pending"
    assert item["pending_sync"] is False


async def test_original_status_is_in_the_item_only_while_a_change_is_pending(
    conn: sqlite3.Connection,
) -> None:
    # The original status lets the dashboard return a TO-DO after a reload (D-062).
    harness = await _with_dated_todo(conn)
    assert "original_status" not in harness.service.panel_data()["today"][0]

    harness.service.set_status(todo_id(1), "finished")
    assert harness.service.panel_data()["today"][0]["original_status"] == "pending"

    harness.service.set_status(todo_id(1), "pending")
    assert "original_status" not in harness.service.panel_data()["today"][0]


# ---- sources not configured (F-02) ---------------------------------------------------------


@pytest.mark.parametrize("sources_kwargs", [{"todos": False}, {"projects": False}])
async def test_refresh_without_the_bases_does_not_read_notion(
    conn: sqlite3.Connection, sources_kwargs: dict[str, bool]
) -> None:
    harness = Harness(conn, FakeClock(), sources=sources(**sources_kwargs))

    outcome = await harness.service.refresh()

    assert outcome.ok is False
    assert outcome.reason == "not_configured"
    assert harness.exact.batches == []


async def test_panel_says_the_sources_are_not_configured_and_is_not_stale(
    conn: sqlite3.Connection,
) -> None:
    harness = Harness(conn, FakeClock(), sources=sources(todos=False))

    await harness.service.refresh()

    panel = harness.service.panel_data()
    assert panel["sources_configured"] is False
    assert panel["stale"] is False
    assert panel["updated_at"] is None


async def test_panel_with_sources_reports_them_as_configured(conn: sqlite3.Connection) -> None:
    harness = Harness(conn, FakeClock())

    assert harness.service.panel_data()["sources_configured"] is True


async def test_failed_first_read_is_stale_without_a_good_read(conn: sqlite3.Connection) -> None:
    _observe_all(conn)
    harness = Harness(conn, FakeClock(), respond=notion_script([todo_row(1, "Antes")]))
    harness.exact.respond = notion_script([{"Status": "Pending"}])  # an unreadable answer

    await harness.service.refresh()

    panel = harness.service.panel_data()
    assert panel["stale"] is True
    assert panel["updated_at"] is None
    assert panel["sources_configured"] is True


# ---- data source ids with dashes (phase 2 carry-over, plan § 5 step 8) -------------


def _dashed(hex_id: str) -> str:
    """The 8-4-4-4-12 form of a 32-digit id, as a config file may write it."""
    return f"{hex_id[:8]}-{hex_id[8:12]}-{hex_id[12:16]}-{hex_id[16:20]}-{hex_id[20:]}"


async def test_observed_bases_are_not_fetched_again_when_the_config_has_dashes(
    conn: sqlite3.Connection,
) -> None:
    _observe_all(conn)
    base = sources()
    assert base.todos is not None and base.projects is not None
    dashed_todos = base.todos.model_copy(update={"data_source_id": _dashed(TODO_DS)})
    dashed_projects = base.projects.model_copy(
        update={"database_id": _dashed(PROJECT_DB), "data_source_id": _dashed(PROJECT_DS)}
    )
    harness = Harness(
        conn,
        FakeClock(),
        sources=base.model_copy(update={"todos": dashed_todos, "projects": dashed_projects}),
    )

    await harness.service.refresh()

    assert [call.name for call in harness.exact.batches[0]] == [NOTION_QUERY_DATA_SOURCES] * 2
