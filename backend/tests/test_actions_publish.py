"""ActionsRegistry publishes the creation of done and pending actions (D-050).

A failing publisher never undoes the record and never raises into the hook.
"""

import logging
import sqlite3
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from support_actions import SENTINEL, FakeClock, make_registry, open_store

from jarvis.actions.changes import ActionChange
from jarvis.actions.registry import ActionsRegistry
from jarvis.store.repositories import ActionsRepository
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import GMAIL_PREFIX

LABEL = GMAIL_PREFIX + "label_message"
CHAT = FilterContext(context=Context.CHAT, profile="staging", exact_budget=None)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


def _registry_with(
    conn: sqlite3.Connection, clock: FakeClock, publish: Callable[[ActionChange], object]
) -> ActionsRegistry:
    return ActionsRegistry(ActionsRepository(conn), clock=clock, publish=publish)


def test_executed_write_publishes_a_done_change(conn: sqlite3.Connection) -> None:
    changes: list[ActionChange] = []
    registry = _registry_with(conn, FakeClock(), changes.append)
    call = ToolCall(name=LABEL, input={"messageId": "m1", "labelId": "l1"})

    registry.record_executed(call, {"id": "m1"}, CHAT)

    assert len(changes) == 1
    change = changes[0]
    assert change.status == "done"
    assert change.action_type == "executed"
    assert change.reason is None
    assert change.action_id == 1


def test_proposal_publishes_a_pending_change(conn: sqlite3.Connection) -> None:
    changes: list[ActionChange] = []
    registry = _registry_with(conn, FakeClock(), changes.append)
    call = ToolCall(name=LABEL, input={"messageId": "m2", "labelId": "l2"})

    record = registry.propose(call, "Added a label to a message")

    assert [change.status for change in changes] == ["pending"]
    assert changes[0].action_type == "proposed"
    assert changes[0].action_id == record.id


def test_change_never_carries_the_call_or_its_values(conn: sqlite3.Connection) -> None:
    changes: list[ActionChange] = []
    registry = _registry_with(conn, FakeClock(), changes.append)
    call = ToolCall(name=LABEL, input={"messageId": SENTINEL, "labelId": "l3"})

    registry.record_executed(call, {"id": SENTINEL}, CHAT)

    assert SENTINEL not in repr(changes[0])


def test_failing_publisher_keeps_the_record_and_does_not_raise(
    conn: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(_change: ActionChange) -> None:
        raise RuntimeError(SENTINEL)

    registry = _registry_with(conn, FakeClock(), broken)
    call = ToolCall(name=LABEL, input={"messageId": "m4", "labelId": "l4"})

    with caplog.at_level(logging.ERROR):
        registry.record_executed(call, {"id": "m4"}, CHAT)

    assert [record.status for record in ActionsRepository(conn).list_by_status("done")] == ["done"]
    assert [getattr(record, "reason", None) for record in caplog.records] == ["RuntimeError"]
    assert SENTINEL not in caplog.text


def test_failing_publisher_does_not_undo_a_proposal(conn: sqlite3.Connection) -> None:
    def broken(_change: ActionChange) -> None:
        raise RuntimeError("boom")

    clock = FakeClock()
    registry = _registry_with(conn, clock, broken)
    call = ToolCall(name=LABEL, input={"messageId": "m5", "labelId": "l5"})

    record = registry.propose(call, "Added a label to a message")

    assert record.status == "pending"
    assert record.expires_at == clock.now + timedelta(hours=24)


def test_registry_without_publisher_behaves_as_before(conn: sqlite3.Connection) -> None:
    registry = make_registry(conn, FakeClock())
    call = ToolCall(name=LABEL, input={"messageId": "m6", "labelId": "l6"})

    registry.record_executed(call, {"id": "m6"}, CHAT)

    assert len(ActionsRepository(conn).list_by_status("done")) == 1
