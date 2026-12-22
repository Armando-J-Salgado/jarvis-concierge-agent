"""ActionsService: undo, accept, reject and expiry through the FakeBrain and the real filter.

Covers D-048 (serialized operations), D-049 (undo and accept run the exact call through every
filter layer) and D-050 (state changes publish identifiers and status only).
"""

import asyncio
import logging
import sqlite3
from collections.abc import Iterator
from datetime import date, timedelta
from pathlib import Path

import pytest
from support_actions import (
    SANDBOX_PAGE,
    SENTINEL,
    FakeClock,
    RecordingBrain,
    ScriptedBrain,
    chat_cassette,
    exact_cassette,
    make_brain,
    make_observed,
    make_registry,
    make_service,
    open_store,
    write_cassette,
)
from support_mail import mail_message

from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import ActionChange, ActionOutcome, ActionsService
from jarvis.brain.base import BrainRequest, Error, ToolUse
from jarvis.config.schemas import Capabilities, CapabilityRelease, Releases
from jarvis.mail.passes import MailPasses
from jarvis.store.repositories import ActionRecord, ActionsRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    GMAIL_PREFIX,
    NOTION_DELETE_PAGES,
    NOTION_RESTORE_PAGES,
)

CREATE = CALENDAR_CREATE_EVENT
DELETE = CALENDAR_DELETE_EVENT
TRASH = GMAIL_PREFIX + "trash_message"
UPDATE_EVENT = "mcp__claude_ai_Google_Calendar__update_event"
MAIL_RELEASED = Releases(
    capabilities=Capabilities(
        mail=CapabilityRelease(released=True, date=date(2026, 12, 1), decision="D-028")
    )
)


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def changes() -> list[ActionChange]:
    return []


# ---- helpers ------------------------------------------------------------------


def all_actions(conn: sqlite3.Connection) -> list[ActionRecord]:
    repo = ActionsRepository(conn)
    ids = [int(row[0]) for row in conn.execute("SELECT id FROM actions ORDER BY id")]
    return [record for record in (repo.get(i) for i in ids) if record is not None]


def record_of(conn: sqlite3.Connection, action_id: int) -> ActionRecord:
    record = ActionsRepository(conn).get(action_id)
    assert record is not None
    return record


def service_for(
    conn: sqlite3.Connection,
    registry: ActionsRegistry,
    cassettes: Path,
    clock: FakeClock,
    changes: list[ActionChange],
    *,
    releases: Releases | None = None,
    passes: MailPasses | None = None,
) -> tuple[ActionsService, RecordingBrain]:
    brain = RecordingBrain(
        make_brain(cassettes, registry, make_observed(conn), releases=releases, passes=passes)
    )
    return make_service(registry, brain, clock, changes), brain


async def run_order(
    conn: sqlite3.Connection,
    registry: ActionsRegistry,
    cassettes: Path,
    text: str,
    *,
    profile_releases: Releases | None = None,
) -> None:
    """Run a chat order through the FakeBrain so that its writes are recorded."""
    brain = make_brain(cassettes, registry, make_observed(conn), releases=profile_releases)
    async for _ in brain.run(BrainRequest(text=text)):
        pass


async def create_sandbox_event(
    conn: sqlite3.Connection, registry: ActionsRegistry, tmp_path: Path
) -> int:
    cassettes = tmp_path / "create_cassettes"
    chat_cassette(
        cassettes,
        "create.yaml",
        "create",
        CREATE,
        {"calendarId": "sandbox-cal", "summary": "Prueba"},
        {"id": "evt_1"},
    )
    await run_order(conn, registry, cassettes, "create")
    created = [record for record in all_actions(conn) if CREATE in record.call_json]
    assert len(created) == 1
    return created[0].id


async def trashed_message_in_production(
    conn: sqlite3.Connection, registry: ActionsRegistry, tmp_path: Path, passes: MailPasses
) -> int:
    """A Gmail trash done in production with the capability released, inside a mail pass that read
    the message (D-079, D-085): it has an inverse."""
    passes.open([]).observe([mail_message("msg_p", ("INBOX", "UNREAD"))])
    cassettes = tmp_path / "prod_cassettes"
    write_cassette(
        cassettes,
        "trash.yaml",
        {
            "match": "trash",
            "profile": "production",
            "steps": [
                {
                    "tool": {
                        "name": TRASH,
                        "input": {"messageId": "msg_p"},
                        "response": {"id": "msg_p"},
                    }
                },
                {"text": "done"},
            ],
        },
    )
    brain = make_brain(
        cassettes, registry, make_observed(conn), releases=MAIL_RELEASED, passes=passes
    )
    async for _ in brain.run(BrainRequest(text="trash")):
        pass
    trashed = [record for record in all_actions(conn) if TRASH in record.call_json]
    assert len(trashed) == 1
    return trashed[0].id


def update_call() -> ToolCall:
    return ToolCall(
        name=UPDATE_EVENT,
        input={"calendarId": "sandbox-cal", "eventId": "evt_9", "summary": "x"},
    )


# ---- undo ---------------------------------------------------------------------


async def test_undo_runs_the_inverse_and_marks_the_action_undone(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    service, brain = service_for(conn, registry, cassettes, clock, changes)

    outcome = await service.undo(action_id)

    assert outcome == ActionOutcome(ok=True, status="undone", reason=None)
    assert record_of(conn, action_id).status == "undone"
    assert [request.exact_calls for request in brain.requests] == [
        (ToolCall(name=DELETE, input={"calendarId": "sandbox-cal", "eventId": "evt_1"}),)
    ]
    assert [(c.action_id, c.status, c.reason) for c in changes] == [(action_id, "undone", None)]


async def test_undo_of_an_action_without_inverse_is_refused_without_running_the_brain(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(
        cassettes,
        "update.yaml",
        "update",
        UPDATE_EVENT,
        {"calendarId": "sandbox-cal", "eventId": "evt_9", "summary": "x"},
        {},
    )
    await run_order(conn, registry, cassettes, "update")
    action_id = all_actions(conn)[-1].id
    service, brain = service_for(conn, registry, cassettes, clock, changes)

    outcome = await service.undo(action_id)

    assert outcome == ActionOutcome(ok=False, status="done", reason="not_undoable")
    assert brain.requests == []
    assert record_of(conn, action_id).status == "done"
    assert changes == []


async def test_second_undo_does_not_run_the_brain_nor_change_the_state(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    service, brain = service_for(conn, registry, cassettes, clock, changes)
    await service.undo(action_id)

    outcome = await service.undo(action_id)

    assert outcome == ActionOutcome(ok=False, status="undone", reason="invalid_state")
    assert len(brain.requests) == 1
    assert record_of(conn, action_id).status == "undone"
    assert len(changes) == 1


async def test_undo_refused_by_the_filter_is_undo_failed_and_can_be_retried(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    passes = MailPasses()
    registry = make_registry(conn, clock, passes=passes)
    action_id = await trashed_message_in_production(conn, registry, tmp_path, passes)
    passes.close()
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, profile="production", response={})

    # No triage pass is open (D-079): the filter refuses the inverse.
    refused, _ = service_for(conn, registry, cassettes, clock, changes, releases=MAIL_RELEASED)
    outcome = await refused.undo(action_id)
    assert outcome == ActionOutcome(ok=False, status="undo_failed", reason="profile")
    assert record_of(conn, action_id).status == "undo_failed"

    # Retry inside a pass that read the message: undo_failed can go to undone.
    passes.open([]).observe([mail_message("msg_p", ("INBOX", "UNREAD"))])
    retried, _ = service_for(
        conn, registry, cassettes, clock, changes, releases=MAIL_RELEASED, passes=passes
    )
    outcome = await retried.undo(action_id)
    assert outcome == ActionOutcome(ok=True, status="undone", reason=None)
    assert [(c.status, c.reason) for c in changes] == [
        ("undo_failed", "profile"),
        ("undone", None),
    ]


async def test_undo_with_a_brain_error_is_undo_failed(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    brain = ScriptedBrain(events=[Error(kind="sdk_error", message="x")])
    service = make_service(registry, brain, clock, changes)

    outcome = await service.undo(action_id)

    assert outcome == ActionOutcome(ok=False, status="undo_failed", reason="brain_error")


async def test_undo_when_the_brain_crashes_is_undo_failed_not_an_exception(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    service = make_service(registry, ScriptedBrain(raises=True), clock, changes)

    outcome = await service.undo(action_id)

    assert outcome == ActionOutcome(ok=False, status="undo_failed", reason="brain_error")


async def test_undo_when_the_call_did_not_run_is_undo_failed_not_executed(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    service = make_service(registry, ScriptedBrain(), clock, changes)

    outcome = await service.undo(action_id)

    assert outcome == ActionOutcome(ok=False, status="undo_failed", reason="not_executed")


async def test_undo_of_an_unknown_action_reports_not_found(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange]
) -> None:
    registry = make_registry(conn, clock)
    service = make_service(registry, ScriptedBrain(), clock, changes)

    outcome = await service.undo(999)

    assert outcome == ActionOutcome(ok=False, status=None, reason="not_found")


# ---- proposals: accept, reject, expiry ----------------------------------------


async def test_notion_delete_proposal_is_refused_outside_exact_and_accepted_inside(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    make_observed(conn).add("notion", SANDBOX_PAGE, "test")
    cassettes = tmp_path / "cassettes"
    confirmed = {
        "results": [
            {"id": SANDBOX_PAGE, "url": f"https://app.notion.com/p/{SANDBOX_PAGE}", "title": "P"}
        ],
        "note": "Moved to Trash.",
    }
    exact_cassette(cassettes, response=confirmed)
    chat_cassette(
        cassettes,
        "delete.yaml",
        "delete",
        NOTION_DELETE_PAGES,
        {"page_ids": [SANDBOX_PAGE]},
        {},
    )
    brain = make_brain(cassettes, registry, make_observed(conn))
    verdicts = [
        event
        async for event in brain.run(BrainRequest(text="delete"))
        if isinstance(event, ToolUse)
    ]
    assert [(v.allowed, v.rule) for v in verdicts] == [(False, "guard")]

    proposal = registry.propose(
        ToolCall(name=NOTION_DELETE_PAGES, input={"page_ids": [SANDBOX_PAGE]}),
        "Deleted Notion pages",
    )
    service, exact_brain = service_for(conn, registry, cassettes, clock, changes)

    outcome = await service.accept(proposal.id)

    assert outcome == ActionOutcome(ok=True, status="accepted", reason=None)
    stored = record_of(conn, proposal.id)
    assert stored.status == "accepted"
    assert stored.inverse_json is not None
    assert NOTION_RESTORE_PAGES in stored.inverse_json
    assert len(exact_brain.requests) == 1

    undone = await service.undo(proposal.id)
    assert undone == ActionOutcome(ok=True, status="undone", reason=None)
    assert record_of(conn, proposal.id).status == "undone"


async def test_accept_after_expiry_expires_without_running(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(update_call(), "Updated a calendar event")
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes)
    service, brain = service_for(conn, registry, cassettes, clock, changes)
    clock.advance(timedelta(hours=25))

    outcome = await service.accept(proposal.id)

    assert outcome == ActionOutcome(ok=False, status="expired", reason="expired")
    assert brain.requests == []
    assert record_of(conn, proposal.id).status == "expired"
    assert [(c.status, c.reason) for c in changes] == [("expired", "expired")]


async def test_reject_closes_the_proposal_and_it_cannot_be_accepted_afterwards(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(update_call(), "Updated a calendar event")
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    service, brain = service_for(conn, registry, cassettes, clock, changes)

    rejected = await service.reject(proposal.id)
    accepted = await service.accept(proposal.id)

    assert rejected == ActionOutcome(ok=True, status="rejected", reason=None)
    assert accepted == ActionOutcome(ok=False, status="rejected", reason="invalid_state")
    assert brain.requests == []


async def test_accepting_twice_executes_once(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(update_call(), "Updated a calendar event")
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    service, brain = service_for(conn, registry, cassettes, clock, changes)

    first = await service.accept(proposal.id)
    second = await service.accept(proposal.id)

    assert first.ok is True
    assert second == ActionOutcome(ok=False, status="accepted", reason="invalid_state")
    assert len(brain.requests) == 1


async def test_concurrent_accepts_run_the_proposal_once(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(update_call(), "Updated a calendar event")
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    service, brain = service_for(conn, registry, cassettes, clock, changes)

    results = await asyncio.gather(service.accept(proposal.id), service.accept(proposal.id))

    assert sorted(result.ok for result in results) == [False, True]
    assert len(brain.requests) == 1


async def test_proposal_refused_by_the_filter_is_failed(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(
        ToolCall(name=DELETE, input={"calendarId": "sandbox-cal", "eventId": "evt_ajeno"}),
        "Deleted a calendar event",
    )
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes)
    service, brain = service_for(conn, registry, cassettes, clock, changes)

    outcome = await service.accept(proposal.id)

    assert outcome == ActionOutcome(ok=False, status="failed", reason="guard")
    assert len(brain.requests) == 1
    stored = record_of(conn, proposal.id)
    assert stored.status == "failed"
    assert stored.inverse_json is None


async def test_accept_with_a_brain_error_is_failed(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange]
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(update_call(), "Updated a calendar event")
    service = make_service(registry, ScriptedBrain(raises=True), clock, changes)

    outcome = await service.accept(proposal.id)

    assert outcome == ActionOutcome(ok=False, status="failed", reason="brain_error")


async def test_expire_stale_expires_only_the_overdue_pending_proposals(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange]
) -> None:
    registry = make_registry(conn, clock)
    old = registry.propose(update_call(), "Updated a calendar event")
    clock.advance(timedelta(hours=25))
    fresh = registry.propose(update_call(), "Updated a calendar event")
    service = make_service(registry, ScriptedBrain(), clock, changes)

    expired = await service.expire_stale()
    again = await service.expire_stale()

    assert expired == 1
    assert again == 0
    assert record_of(conn, old.id).status == "expired"
    assert record_of(conn, fresh.id).status == "pending"
    assert [(c.action_id, c.status) for c in changes] == [(old.id, "expired")]


# ---- publish ------------------------------------------------------------------


async def test_every_transition_publishes_one_event_without_input_values(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(
        ToolCall(
            name=UPDATE_EVENT,
            input={"calendarId": "sandbox-cal", "eventId": "evt_9", "summary": SENTINEL},
        ),
        "Updated a calendar event",
    )
    other = registry.propose(update_call(), "Updated a calendar event")
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    service, _ = service_for(conn, registry, cassettes, clock, changes)

    await service.accept(proposal.id)
    await service.reject(other.id)

    assert [(c.action_id, c.action_type, c.status) for c in changes] == [
        (proposal.id, "proposed", "accepted"),
        (other.id, "proposed", "rejected"),
    ]
    assert all(SENTINEL not in repr(change) for change in changes)
    assert all(change.capability == "calendar" for change in changes)


async def test_an_async_publisher_is_awaited(conn: sqlite3.Connection, clock: FakeClock) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(update_call(), "Updated a calendar event")
    received: list[ActionChange] = []

    async def publish(change: ActionChange) -> None:
        received.append(change)

    service = ActionsService(registry, ScriptedBrain(), publish, clock=clock)

    await service.reject(proposal.id)

    assert [c.status for c in received] == ["rejected"]


async def test_a_failing_publisher_does_not_undo_the_state_change(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    proposal = registry.propose(update_call(), "Updated a calendar event")

    def broken(change: ActionChange) -> None:
        raise RuntimeError("bus down")

    service = ActionsService(registry, ScriptedBrain(), broken, clock=clock)

    outcome = await service.reject(proposal.id)

    assert outcome == ActionOutcome(ok=True, status="rejected", reason=None)
    assert record_of(conn, proposal.id).status == "rejected"


async def test_the_brain_can_be_given_as_a_factory_and_is_built_once(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    built: list[RecordingBrain] = []

    def factory() -> RecordingBrain:
        brain = RecordingBrain(make_brain(cassettes, registry, make_observed(conn)))
        built.append(brain)
        return brain

    service = make_service(registry, factory, clock, changes)
    await service.undo(action_id)
    await service.undo(action_id)

    assert len(built) == 1


async def test_a_failed_undo_of_a_created_event_is_retried_and_deletes_it(
    conn: sqlite3.Connection, clock: FakeClock, changes: list[ActionChange], tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    cassettes = tmp_path / "cassettes"
    exact_cassette(cassettes, response={})
    # The first undo runs nothing: undo_failed, and the event stays in the calendar.
    first = make_service(registry, ScriptedBrain(), clock, changes)
    assert (await first.undo(action_id)).status == "undo_failed"

    # The retry still owns the event, so the delete runs and the action is undone.
    retried, brain = service_for(conn, registry, cassettes, clock, changes)
    outcome = await retried.undo(action_id)

    assert outcome == ActionOutcome(ok=True, status="undone", reason=None)
    assert [request.exact_calls for request in brain.requests] == [
        (ToolCall(name=DELETE, input={"calendarId": "sandbox-cal", "eventId": "evt_1"}),)
    ]


async def test_an_exact_order_that_runs_nothing_logs_counts_only(
    conn: sqlite3.Connection,
    clock: FakeClock,
    changes: list[ActionChange],
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    registry = make_registry(conn, clock)
    action_id = await create_sandbox_event(conn, registry, tmp_path)
    service = make_service(registry, ScriptedBrain(), clock, changes)

    with caplog.at_level(logging.WARNING, logger="jarvis.actions"):
        await service.undo(action_id)

    reasons = [getattr(record, "reason", None) for record in caplog.records]
    assert "planned=1 executed=0 tool_uses=0" in reasons
    assert "Prueba" not in caplog.text
