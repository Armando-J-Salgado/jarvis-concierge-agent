"""An event proposal (D-052) in the actions service: proposing records nothing executed; accepting
runs the exact create once and keeps its undo; rejecting runs nothing; a connector failure leaves
the proposal failed with no event recorded (plan § 5, the § 8 review)."""

from pathlib import Path
from typing import Any

from support_actions import (
    STAGING_SANDBOX,
    FakeClock,
    RecordingBrain,
    exact_cassette,
    make_brain,
    make_observed,
    make_registry,
    make_service,
    open_store,
)

from jarvis.actions.changes import ActionChange
from jarvis.dates.proposals import event_handlers
from jarvis.store.repositories import ActionsRepository
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import CALENDAR_CREATE_EVENT, EVENT_PROPOSE

EVENT = {
    "summary": "Team sync",
    "startTime": "2026-12-23T10:00:00-06:00",
    "endTime": "2026-12-23T10:30:00-06:00",
    "attendees": [{"email": "ana@example.com"}],
    "calendarId": "sandbox-cal",
}
CHAT = FilterContext(Context.CHAT, "staging", None)
CREATED: dict[str, Any] = {"id": "evt-new", "status": "confirmed", "summary": "Team sync"}


async def test_proposing_records_no_executed_write(tmp_path: Path) -> None:
    conn = open_store(tmp_path / "store.db")
    clock = FakeClock()
    registry = make_registry(conn, clock)

    registry.record_executed(ToolCall(EVENT_PROPOSE, dict(EVENT)), {"text": "ok"}, CHAT)

    assert ActionsRepository(conn).list_by_status("done") == []
    assert ActionsRepository(conn).list_by_status("pending") == []


async def test_accepting_runs_the_create_once_and_keeps_its_undo(tmp_path: Path) -> None:
    conn = open_store(tmp_path / "store.db")
    clock = FakeClock()
    cassettes = tmp_path / "cassettes"
    cassettes.mkdir()
    exact_cassette(cassettes, response=CREATED)
    registry = make_registry(conn, clock)
    observed = make_observed(conn)
    brain = RecordingBrain(make_brain(cassettes, registry, observed, sandbox=STAGING_SANDBOX))
    changes: list[ActionChange] = []
    service = make_service(registry, brain, clock, changes)
    proposal = event_handlers(registry)["event_propose"]
    await proposal(dict(EVENT))
    action_id = ActionsRepository(conn).list_by_status("pending")[0].id

    first = await service.accept(action_id)
    second = await service.accept(action_id)

    assert first.ok is True
    assert first.status == "accepted"
    assert second.ok is False
    assert second.reason == "invalid_state"
    assert len(brain.requests) == 1  # the second accept never reached the brain
    record = ActionsRepository(conn).get(action_id)
    assert record is not None
    assert record.event_id == "evt-new"
    assert record.inverse_json is not None
    assert CALENDAR_CREATE_EVENT in record.call_json
    assert len(ActionsRepository(conn).list_by_status("accepted")) == 1
    # D-072: an accepted creation counts as Jarvis's own event, so it can be deleted by undo.
    assert registry.is_jarvis_event("sandbox-cal", "evt-new") is True


async def test_rejecting_runs_nothing(tmp_path: Path) -> None:
    conn = open_store(tmp_path / "store.db")
    clock = FakeClock()
    cassettes = tmp_path / "cassettes"
    cassettes.mkdir()
    exact_cassette(cassettes, response=CREATED)
    registry = make_registry(conn, clock)
    brain = make_brain(cassettes, registry, make_observed(conn), sandbox=STAGING_SANDBOX)
    service = make_service(registry, brain, clock, [])
    await event_handlers(registry)["event_propose"](dict(EVENT))
    action_id = ActionsRepository(conn).list_by_status("pending")[0].id

    outcome = await service.reject(action_id)

    assert outcome.status == "rejected"
    assert ActionsRepository(conn).list_by_status("accepted") == []
    assert ActionsRepository(conn).list_by_status("done") == []


async def test_a_connector_failure_leaves_the_proposal_failed_and_no_event(tmp_path: Path) -> None:
    conn = open_store(tmp_path / "store.db")
    clock = FakeClock()
    cassettes = tmp_path / "cassettes"
    cassettes.mkdir()
    exact_cassette(cassettes, response={"isError": True})
    registry = make_registry(conn, clock)
    brain = make_brain(cassettes, registry, make_observed(conn), sandbox=STAGING_SANDBOX)
    service = make_service(registry, brain, clock, [])
    await event_handlers(registry)["event_propose"](dict(EVENT))
    action_id = ActionsRepository(conn).list_by_status("pending")[0].id

    outcome = await service.accept(action_id)

    assert outcome.ok is False
    assert outcome.status == "failed"
    assert ActionsRepository(conn).list_by_status("accepted") == []
    assert ActionsRepository(conn).list_by_status("done") == []
