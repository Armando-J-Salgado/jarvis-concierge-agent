"""TO-DO sync (plan § 6, D-003, D-049, D-055): batches of up to 5, real dates, partial failures.

The queue is filled through ``set_status`` (the same path as the dashboard click); the sync runs the
exact update batches against a scripted runner. Nothing here touches Notion.
"""

import json
import sqlite3
from collections.abc import Callable, Iterator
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


# ---- changes in flight (plan § 6: a batch is "syncing" until it settles) ---------


def _notion_status_writer(
    notion: dict[str, str], *, during_first_update: Callable[[], object] | None = None
) -> Responder:
    """Answers updates by writing their Status into ``notion``, the fake Notion of these tests.

    ``during_first_update`` runs once, while the first update of a batch is in flight.
    """
    pending_hook = [during_first_update]

    def respond(call: ToolCall) -> Answer:
        if call.name != UPDATE:
            return answer(query_response([]))
        hook = pending_hook[0]
        if hook is not None:
            pending_hook[0] = None
            hook()
        notion["status"] = str(call.input["properties"]["Status"])
        return answer({"page_id": call.input["page_id"]})

    return respond


async def test_revert_during_an_in_flight_batch_ends_with_notion_and_cache_on_the_original(
    conn: sqlite3.Connection,
) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Revertir")])
    harness.service.set_status(todo_id(1), "in_progress")
    notion = {"status": "Pending"}
    harness.exact.respond = _notion_status_writer(
        notion, during_first_update=lambda: harness.service.set_status(todo_id(1), "pending")
    )

    first = await harness.service.sync()

    # The batch in flight wrote "In progress"; the revert waits as a new pending change.
    assert first.uploaded == 1
    assert notion["status"] == "In progress"
    assert [t.status for t in harness.service.cached_todos()] == ["pending"]
    assert harness.panels()[-1]["pending_sync"] == 1

    second = await harness.service.sync()

    assert second.uploaded == 1
    assert notion["status"] == "Pending"
    assert [t.status for t in harness.service.cached_todos()] == ["pending"]
    assert QueueRepository(conn).list_open("todo_status", include_syncing=True) == []
    assert harness.panels()[-1]["pending_sync"] == 0


async def test_setting_the_in_flight_status_again_queues_nothing(
    conn: sqlite3.Connection,
) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Doble")])
    harness.service.set_status(todo_id(1), "in_progress")
    notion = {"status": "Pending"}
    harness.exact.respond = _notion_status_writer(
        notion,
        during_first_update=lambda: (
            harness.service.set_status(todo_id(1), "pending"),
            harness.service.set_status(todo_id(1), "in_progress"),
        ),
    )

    await harness.service.sync()

    assert notion["status"] == "In progress"
    assert QueueRepository(conn).list_open("todo_status", include_syncing=True) == []
    assert [t.status for t in harness.service.cached_todos()] == ["in_progress"]


async def test_a_batch_that_dies_mid_flight_leaves_its_rows_failed(
    conn: sqlite3.Connection,
) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Muere")])
    harness.service.set_status(todo_id(1), "finished")

    def crash(_call: ToolCall) -> Answer:
        raise RuntimeError("the batch was cut off")

    harness.exact.respond = crash
    with pytest.raises(RuntimeError):
        await harness.service.sync()

    rows = QueueRepository(conn).list_open("todo_status", include_syncing=True)
    assert [row.status for row in rows] == ["failed"]


async def test_rows_left_syncing_by_a_dead_process_are_sent_again_after_restart(
    conn: sqlite3.Connection,
) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Reinicio")])
    harness.service.set_status(todo_id(1), "finished")
    (row,) = QueueRepository(conn).list_open("todo_status")
    QueueRepository(conn).set_status(row.id, "syncing")  # the process died mid-batch

    restarted = Harness(conn, _clock(), respond=notion_script())
    assert restarted.service.recover_interrupted() == 1
    outcome = await restarted.service.sync()

    assert outcome.uploaded == 1
    assert len(_update_calls(restarted)) == 1
    assert QueueRepository(conn).list_open("todo_status", include_syncing=True) == []


async def test_a_synced_change_names_the_todo_in_its_record(conn: sqlite3.Connection) -> None:
    harness = await _refreshed(conn, [todo_row(1, "Terminar", "In progress")])
    harness.service.set_status(todo_id(1), "finished")

    await harness.service.sync()

    (action,) = _done(conn)
    assert action.description == "Marked Terminar as finished"
