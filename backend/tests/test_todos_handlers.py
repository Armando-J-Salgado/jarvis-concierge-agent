"""Local tools of the TO-DOs (plan § 6, D-056): the handlers the brain calls for ``mcp__jarvis__``.

They answer from the cache, queue the same changes as the dashboard, and only schedule a Refresh.
"""

import sqlite3
from collections.abc import Awaitable, Callable, Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from support_actions import FakeClock, open_store
from support_todos import (
    PROJECT_DB,
    PROJECT_DS,
    TODO_DB,
    TODO_DS,
    Harness,
    notion_script,
    todo_id,
    todo_row,
)

from jarvis.brain.local_tools import ReadFailedError
from jarvis.store.repositories import ObservedResourcesRepository, QueueRepository
from jarvis.todos.handlers import todo_handlers
from jarvis.todos.service import RefreshOutcome, TodosService, WritesBlockedError
from jarvis.tools.model import ToolCall
from jarvis.tools.names import NOTION_PREFIX

Handler = Callable[[dict[str, Any]], Awaitable[Any]]
ReadWork = Callable[[], Awaitable[object]]


def _no_defer(key: str, work: ReadWork, *, cancellable: bool) -> str:
    raise AssertionError("this test does not ask for a read")


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


async def _harness_with_one_todo(conn: sqlite3.Connection) -> tuple[Harness, dict[str, Handler]]:
    observed = ObservedResourcesRepository(conn)
    for resource in (TODO_DB, TODO_DS, PROJECT_DB, PROJECT_DS):
        observed.add("notion", resource, "notion-fetch")
    harness = Harness(
        conn, FakeClock(), respond=notion_script([todo_row(1, "Llamar", "In progress")])
    )
    await harness.service.refresh()
    harness.exact.batches.clear()
    handlers = todo_handlers(harness.service, _no_defer)
    return harness, handlers


async def test_todos_list_answers_from_the_cache_without_calling_notion(
    conn: sqlite3.Connection,
) -> None:
    harness, handlers = await _harness_with_one_todo(conn)

    result = await handlers["todos_list"]({})

    assert "Llamar" in result["text"]
    assert harness.exact.batches == []


async def test_todos_list_says_so_when_there_is_no_cache(conn: sqlite3.Connection) -> None:
    harness = Harness(conn, FakeClock())
    handlers = todo_handlers(harness.service, _no_defer)

    result = await handlers["todos_list"]({})

    assert "refresh" in result["text"]


async def test_todo_set_status_queues_the_same_change_as_the_click(
    conn: sqlite3.Connection,
) -> None:
    harness, handlers = await _harness_with_one_todo(conn)

    result = await handlers["todo_set_status"]({"todo_id": todo_id(1), "status": "finished"})

    assert result == {"text": "status queued"}
    assert harness.service.cached_todos()[0].status == "finished"
    assert len(QueueRepository(conn).list_open("todo_status")) == 1
    assert harness.exact.batches == []


async def test_todo_set_status_with_a_bad_argument_raises(conn: sqlite3.Connection) -> None:
    _, handlers = await _harness_with_one_todo(conn)

    with pytest.raises(ValueError):
        await handlers["todo_set_status"]({"todo_id": 7, "status": "finished"})


async def test_todos_refresh_asks_the_order_to_wait_and_runs_nothing_now(
    conn: sqlite3.Connection,
) -> None:
    harness, _ = await _harness_with_one_todo(conn)
    asked: list[tuple[str, ReadWork, bool]] = []

    def defer(key: str, work: ReadWork, *, cancellable: bool) -> str:
        asked.append((key, work, cancellable))
        return "started"

    handlers = todo_handlers(harness.service, defer)

    result = await handlers["todos_refresh"]({})

    assert result == {"text": "started"}
    assert [(key, cancellable) for key, _, cancellable in asked] == [("todos_refresh", True)]
    assert harness.scheduled == []
    assert harness.exact.batches == []
    await asked[0][1]()
    assert len(harness.exact.batches) == 1


class _RefreshThatFails:
    async def refresh(self) -> RefreshOutcome:
        return RefreshOutcome(ok=False, reason="failed")


async def test_a_todos_refresh_that_reads_nothing_is_a_failed_read() -> None:
    asked: list[ReadWork] = []

    def defer(key: str, work: ReadWork, *, cancellable: bool) -> str:
        asked.append(work)
        return "started"

    handlers = todo_handlers(cast(TodosService, _RefreshThatFails()), defer)
    await handlers["todos_refresh"]({})

    with pytest.raises(ReadFailedError):
        await asked[0]()


def _notion_update(page: str) -> ToolCall:
    return ToolCall(
        name=f"{NOTION_PREFIX}notion-update-page",
        input={"page_id": page, "command": "update_properties", "properties": {}},
    )


async def test_order_write_on_a_cached_todo_schedules_one_refresh(
    conn: sqlite3.Connection,
) -> None:
    harness, _ = await _harness_with_one_todo(conn)
    harness.scheduled.clear()

    harness.service.note_order_write(_notion_update(todo_id(1)))

    assert harness.scheduled == ["refresh"]


async def test_order_write_elsewhere_or_a_read_does_not_schedule(
    conn: sqlite3.Connection,
) -> None:
    harness, _ = await _harness_with_one_todo(conn)
    harness.scheduled.clear()

    harness.service.note_order_write(_notion_update("9" * 32))
    harness.service.note_order_write(
        ToolCall(name=f"{NOTION_PREFIX}notion-fetch", input={"id": todo_id(1)})
    )

    assert harness.scheduled == []


async def test_order_write_on_a_base_of_fuentes_notion_schedules(
    conn: sqlite3.Connection,
) -> None:
    harness, _ = await _harness_with_one_todo(conn)
    harness.scheduled.clear()

    harness.service.note_order_write(_notion_update(TODO_DS))

    assert harness.scheduled == ["refresh"]


async def test_todo_set_status_in_production_without_release_queues_nothing(
    conn: sqlite3.Connection,
) -> None:
    harness = Harness(conn, FakeClock(), writes_allowed=False, respond=notion_script([]))
    handlers = todo_handlers(harness.service, _no_defer)

    with pytest.raises(WritesBlockedError):
        await handlers["todo_set_status"]({"todo_id": todo_id(1), "status": "finished"})

    assert QueueRepository(conn).list_open("todo_status") == []
