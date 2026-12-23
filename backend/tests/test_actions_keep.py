"""Mail actions with their context, and Keep (plan phase 4, D-091).

A mail write records the sender, the subject and the reason of its decision, and the bus carries
them too. Keep moves a done, undoable, non-batch action to ``kept``: it leaves the panel, it cannot
be undone any more, and no connector runs. Keep all does the same for every visible one."""

import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import pytest
from support_actions import FakeClock, ScriptedBrain, open_store
from support_mail import mail_message

from jarvis.actions.changes import ActionChange
from jarvis.actions.mail_context import MailContext
from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import ActionsService
from jarvis.mail.passes import MailPasses
from jarvis.store.repositories import ActionRecord, ActionsRepository, ActionStatus, ActionType
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import GMAIL_PREFIX

TRASH = GMAIL_PREFIX + "trash_message"
INVERSE = '{"name": "x", "input": {}}'
MAIL_CONTEXT = MailContext(
    verb="Moved to trash",
    sender="PedidosYa",
    subject="¿Regalo de último momento?",
    reason="Promotions",
)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@dataclass
class Bus:
    changes: list[ActionChange] = field(default_factory=list)

    def __call__(self, change: ActionChange) -> None:
        self.changes.append(change)


def _chat() -> FilterContext:
    return FilterContext(Context.CHAT, "staging", None)


def _registry(
    conn: sqlite3.Connection,
    clock: FakeClock,
    bus: Bus,
    passes: MailPasses | None = None,
) -> ActionsRegistry:
    return ActionsRegistry(
        ActionsRepository(conn),
        clock=clock,
        publish=bus,
        previous_labels=passes.labels_before if passes is not None else None,
        observed_message=passes.message_of if passes is not None else None,
    )


def _add(
    repo: ActionsRepository,
    *,
    status: ActionStatus = "done",
    action_type: ActionType = "executed",
    inverse: str | None = INVERSE,
    batch_id: str | None = None,
) -> ActionRecord:
    return repo.add(
        action_type=action_type,
        capability="mail",
        description="Moved to trash",
        call_json='{"input":{"messageId":"m1"},"name":"' + TRASH + '"}',
        inverse_json=inverse,
        status=status,
        batch_id=batch_id,
    )


def _status_of(repo: ActionsRepository, action_id: int) -> str:
    record = repo.get(action_id)
    assert record is not None
    return record.status


# ---- the mail context of a recorded write -----------------------------------


def test_a_mail_write_records_its_verb_sender_subject_and_reason(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    bus = Bus()
    registry = _registry(conn, clock, bus)

    registry.record_executed(
        ToolCall(TRASH, {"messageId": "m1"}), {"id": "m1"}, _chat(), mail=MAIL_CONTEXT
    )

    record = ActionsRepository(conn).list_by_status("done")[0]
    assert record.description == "Moved to trash"
    assert (record.sender, record.subject, record.mail_reason) == (
        "PedidosYa",
        "¿Regalo de último momento?",
        "Promotions",
    )
    assert [(c.description, c.sender, c.mail_reason) for c in bus.changes] == [
        ("Moved to trash", "PedidosYa", "Promotions")
    ]


def test_a_chat_trash_takes_sender_and_subject_from_the_pass_read(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    passes = MailPasses()
    passes.open([]).observe([mail_message("m1", ("INBOX", "UNREAD"))])
    registry = _registry(conn, clock, Bus(), passes)

    registry.record_executed(ToolCall(TRASH, {"messageId": "m1"}), {"id": "m1"}, _chat())

    record = ActionsRepository(conn).list_by_status("done")[0]
    assert record.description == "Moved to trash"
    assert (record.sender, record.subject, record.mail_reason) == ("a@example.edu", "Hola", None)


def test_a_non_mail_write_keeps_its_generic_description_and_no_mail_fields(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = _registry(conn, clock, Bus())

    registry.record_executed(
        ToolCall("mcp__claude_ai_Notion__notion-update-page", {"pageId": "p"}), {"id": "p"}, _chat()
    )

    record = ActionsRepository(conn).list_by_status("done")[0]
    assert record.description == "Updated a Notion page"
    assert (record.sender, record.subject, record.mail_reason) == (None, None, None)


# ---- Keep ---------------------------------------------------------------------


def _service(
    conn: sqlite3.Connection, clock: FakeClock
) -> tuple[ActionsService, Bus, ScriptedBrain, ActionsRepository]:
    bus = Bus()
    brain = ScriptedBrain()
    service = ActionsService(_registry(conn, clock, bus), brain, bus, clock=clock)
    return service, bus, brain, ActionsRepository(conn)


async def test_keep_moves_a_done_undoable_action_to_kept_and_publishes_it(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    service, bus, brain, repo = _service(conn, clock)
    record = _add(repo)

    outcome = await service.keep(record.id)

    assert (outcome.ok, outcome.status, outcome.reason) == (True, "kept", None)
    assert _status_of(repo, record.id) == "kept"
    assert [(c.action_id, c.status) for c in bus.changes] == [(record.id, "kept")]
    assert brain.requests == []


async def test_a_kept_action_cannot_be_undone_and_runs_nothing(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    service, _, brain, repo = _service(conn, clock)
    record = _add(repo)
    await service.keep(record.id)

    outcome = await service.undo(record.id)

    assert (outcome.ok, outcome.reason) == (False, "invalid_state")
    assert brain.requests == []
    assert _status_of(repo, record.id) == "kept"


@pytest.mark.parametrize(
    ("status", "action_type", "inverse"),
    [
        ("undone", "executed", INVERSE),
        ("undo_failed", "executed", INVERSE),
        ("failed", "executed", INVERSE),
        ("accepted", "executed", INVERSE),
        ("pending", "proposed", None),
        ("pending", "question", None),
        ("kept", "executed", INVERSE),
    ],
)
async def test_keep_refuses_every_state_that_is_not_a_done_executed_action(
    conn: sqlite3.Connection,
    clock: FakeClock,
    status: ActionStatus,
    action_type: ActionType,
    inverse: str | None,
) -> None:
    service, bus, _, repo = _service(conn, clock)
    record = _add(repo, status=status, action_type=action_type, inverse=inverse)

    outcome = await service.keep(record.id)

    assert (outcome.ok, outcome.reason) == (False, "invalid_state")
    assert _status_of(repo, record.id) == status
    assert bus.changes == []


async def test_keep_refuses_a_done_action_that_cannot_be_undone(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    service, _, _, repo = _service(conn, clock)
    record = _add(repo, inverse=None)

    outcome = await service.keep(record.id)

    assert (outcome.ok, outcome.reason) == (False, "not_undoable")


async def test_keep_refuses_an_action_of_a_cleanup_batch(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    service, _, _, repo = _service(conn, clock)
    record = _add(repo, batch_id="batch-1")

    outcome = await service.keep(record.id)

    assert (outcome.ok, outcome.reason) == (False, "batch")
    assert _status_of(repo, record.id) == "done"


async def test_keep_of_an_unknown_action_is_not_found(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    service, _, _, _ = _service(conn, clock)

    outcome = await service.keep(999)

    assert (outcome.ok, outcome.reason) == (False, "not_found")


async def test_keep_all_keeps_the_visible_undoable_executed_actions_only(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    service, bus, brain, repo = _service(conn, clock)
    kept = [_add(repo).id for _ in range(3)]
    question = _add(repo, status="pending", action_type="question", inverse=None)
    batch = _add(repo, batch_id="batch-1")
    not_undoable = _add(repo, inverse=None)

    count = await service.keep_all()

    assert count == 3
    assert [(c.action_id, c.status) for c in bus.changes] == [(i, "kept") for i in kept]
    assert _status_of(repo, question.id) == "pending"
    assert _status_of(repo, batch.id) == "done"
    assert _status_of(repo, not_undoable.id) == "done"
    assert brain.requests == []


async def test_keep_all_with_nothing_to_keep_returns_zero(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    service, bus, _, _ = _service(conn, clock)

    assert await service.keep_all() == 0
    assert bus.changes == []
