"""TO-DO sync (plan § 6, D-003, D-049, D-055): batches of up to 5, real dates, partial failures.

The queue is filled through ``set_status`` (the same path as the dashboard click); the sync runs the
exact update batches against a scripted runner. Nothing here touches Notion.
"""

import json
import sqlite3
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from support_actions import FakeClock, open_store
from support_todos import (
    TODAY,
    Answer,
    Harness,
    Responder,
    answer,
    notion_script,
    query_response,
    todo_id,
    todo_row,
)

from jarvis.store.repositories import ActionsRepository, QueueRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.names import NOTION_PREFIX

UPDATE = f"{NOTION_PREFIX}notion-update-page"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


def _clock() -> FakeClock:
    return FakeClock(datetime(TODAY.year, TODAY.month, TODAY.day, 12, 0).astimezone())


def _update_calls(harness: Harness) -> list[ToolCall]:
    return [call for batch in harness.exact.batches for call in batch if call.name == UPDATE]


def _done(conn: sqlite3.Connection) -> list[Any]:
    return ActionsRepository(conn).list_by_status("done")


async def _refreshed(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> Harness:
    harness = Harness(conn, _clock(), respond=notion_script(rows))
    await harness.service.refresh()
    # The first refresh fetched the bases; the sync tests start from observed sources.
    harness.exact.batches.clear()
    harness.events.clear()
    return harness


async def test_start_actual_is_set_when_a_todo_starts_and_the_inverse_clears_it(
    conn: sqlite3.Connection,
) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Empezar")])
    harness.service.set_status(todo_id(1), "in_progress")

    outcome = await harness.service.sync()

    assert (outcome.uploaded, outcome.failed, outcome.blocked) == (1, 0, False)
    (call,) = _update_calls(harness)
    assert call.input["page_id"] == todo_id(1)
    assert call.input["command"] == "update_properties"
    assert dict(call.input["properties"]) == {
        "Status": "In progress",
        "date:Start (actual):start": TODAY.isoformat(),
        "date:Start (actual):is_datetime": 0,
    }
    assert QueueRepository(conn).list_open("todo_status") == []
    (action,) = _done(conn)
    inverse = json.loads(action.inverse_json)
    assert inverse["name"] == UPDATE
    assert inverse["input"]["properties"] == {
        "Status": "Pending",
        "date:Start (actual):start": None,
        "date:Start (actual):is_datetime": 0,
    }


async def test_end_actual_is_set_when_a_todo_finishes(conn: sqlite3.Connection) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Terminar", "In progress")])
    harness.service.set_status(todo_id(1), "finished")

    await harness.service.sync()

    (call,) = _update_calls(harness)
    assert dict(call.input["properties"]) == {
        "Status": "Finished",
        "date:End (actual):start": TODAY.isoformat(),
        "date:End (actual):is_datetime": 0,
    }


async def test_a_real_date_already_in_notion_is_never_overwritten(conn: sqlite3.Connection) -> None:
    harness = await _refreshed(
        conn, [todo_row(1, "Ya empezada", "Pending", start_actual="2026-12-01")]
    )
    harness.service.set_status(todo_id(1), "in_progress")

    await harness.service.sync()

    (call,) = _update_calls(harness)
    assert dict(call.input["properties"]) == {"Status": "In progress"}


async def test_sync_sends_at_most_five_calls_per_batch(conn: sqlite3.Connection) -> None:
    rows = [todo_row(number, f"Tarea {number}") for number in range(1, 8)]
    harness = await _refreshed(conn, rows)
    for number in range(1, 8):
        harness.service.set_status(todo_id(number), "in_progress")

    outcome = await harness.service.sync()

    assert outcome.uploaded == 7
    assert [len(batch) for batch in harness.exact.batches] == [5, 2]


async def test_a_partial_failure_keeps_the_others_uploaded_and_the_failed_for_retry(
    conn: sqlite3.Connection,
) -> None:
    rows = [todo_row(number, f"Tarea {number}") for number in range(1, 4)]
    harness = await _refreshed(conn, rows)
    for number in range(1, 4):
        harness.service.set_status(todo_id(number), "in_progress")
    harness.exact.respond = _update_outcomes(
        {todo_id(2): ("not_executed", None), todo_id(3): ("executed", {"isError": True})}
    )

    outcome = await harness.service.sync()

    assert (outcome.uploaded, outcome.failed) == (1, 2)
    open_items = QueueRepository(conn).list_open("todo_status")
    assert [item.status for item in open_items] == ["failed", "failed"]
    assert len(_done(conn)) == 1
    assert harness.panels()[-1]["pending_sync"] == 2


async def test_failed_changes_are_retried_on_the_next_sync(conn: sqlite3.Connection) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Reintento")])
    harness.service.set_status(todo_id(1), "finished")
    harness.exact.respond = _update_outcomes({todo_id(1): ("not_executed", None)})
    await harness.service.sync()
    harness.exact.batches.clear()
    harness.exact.respond = notion_script()

    outcome = await harness.service.sync()

    assert outcome.uploaded == 1
    assert len(_update_calls(harness)) == 1
    assert QueueRepository(conn).list_open("todo_status") == []


async def test_each_uploaded_change_is_recorded_once(conn: sqlite3.Connection) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Una vez")])
    harness.service.set_status(todo_id(1), "in_progress")
    harness.service.set_status(todo_id(1), "finished")

    await harness.service.sync()

    assert len(_done(conn)) == 1


async def test_production_without_release_syncs_nothing(conn: sqlite3.Connection) -> None:
    harness = Harness(conn, _clock(), writes_allowed=False, respond=notion_script([]))

    outcome = await harness.service.sync()

    assert outcome.blocked is True
    assert harness.exact.batches == []


def _update_outcomes(outcomes: dict[str, Answer]) -> Responder:
    """Answers updates by TO-DO id; every other update is executed."""

    def respond(call: ToolCall) -> Answer:
        if call.name == UPDATE:
            page = str(call.input["page_id"])
            if page in outcomes:
                return outcomes[page]
            return answer({"page_id": page})
        return answer(query_response([]))

    return respond
