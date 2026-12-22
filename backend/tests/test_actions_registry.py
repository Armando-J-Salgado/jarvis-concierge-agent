"""ActionsRegistry: hook records, proposals and the Jarvis-event check (D-037, D-049, D-050)."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path

import pytest
from support_actions import (
    SANDBOX_PAGE,
    SENTINEL,
    FakeClock,
    chat_cassette,
    make_brain,
    make_observed,
    make_registry,
    open_store,
)
from support_mail import mail_message

from jarvis.actions.registry import ActionsRegistry, canonical_call_json, is_connector_error
from jarvis.brain.base import BrainEvent, BrainRequest, ToolUse
from jarvis.mail.passes import MailPasses
from jarvis.store.repositories import ActionRecord, ActionsRepository
from jarvis.tools.model import Context, ExactBudget, FilterContext, ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    GMAIL_PREFIX,
    NOTION_DELETE_PAGES,
)
from jarvis.tools.photos import EventPhoto

CREATE = CALENDAR_CREATE_EVENT
DELETE = CALENDAR_DELETE_EVENT
TRASH = GMAIL_PREFIX + "trash_message"
LIST_EVENTS = "mcp__claude_ai_Google_Calendar__list_events"
UPDATE_EVENT = "mcp__claude_ai_Google_Calendar__update_event"


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def all_actions(conn: sqlite3.Connection) -> list[ActionRecord]:
    repo = ActionsRepository(conn)
    ids = [int(row[0]) for row in conn.execute("SELECT id FROM actions ORDER BY id")]
    records = [repo.get(action_id) for action_id in ids]
    return [record for record in records if record is not None]


def run_chat(
    cassettes: Path,
    registry: ActionsRegistry,
    conn: sqlite3.Connection,
    text: str,
) -> list[BrainEvent]:
    """Run one chat order through the FakeBrain wired like the runtime."""
    brain = make_brain(cassettes, registry, make_observed(conn))

    async def collect() -> list[BrainEvent]:
        return [event async for event in brain.run(BrainRequest(text=text))]

    return asyncio.run(collect())


# ---- record_executed (the PostToolUse hook) -----------------------------------


def test_allowed_write_is_recorded_as_done_with_its_inverse(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(
        cassettes,
        "create.yaml",
        "create",
        CREATE,
        {"calendarId": "sandbox-cal", "summary": SENTINEL},
        {"id": "evt_1"},
    )

    events = run_chat(cassettes, registry, conn, "create")

    verdicts = [event for event in events if isinstance(event, ToolUse)]
    assert [(event.name, event.allowed) for event in verdicts] == [(CREATE, True)]
    rows = all_actions(conn)
    assert len(rows) == 1
    row = rows[0]
    assert row.action_type == "executed"
    assert row.status == "done"
    assert row.capability == "calendar"
    assert json.loads(row.call_json)["name"] == CREATE
    assert json.loads(row.inverse_json or "null") == {
        "name": DELETE,
        "input": {"calendarId": "sandbox-cal", "eventId": "evt_1"},
    }
    assert row.description == "Created a calendar event"
    assert SENTINEL not in row.description


def test_read_is_not_recorded(tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock) -> None:
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(cassettes, "read.yaml", "read", LIST_EVENTS, {"calendarId": "sandbox-cal"}, {})

    run_chat(cassettes, registry, conn, "read")

    assert all_actions(conn) == []


def test_write_without_inverse_is_done_and_not_undoable(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(
        cassettes,
        "update.yaml",
        "update",
        UPDATE_EVENT,
        {"calendarId": "sandbox-cal", "eventId": "evt_9", "summary": SENTINEL},
        {"id": "evt_9"},
    )

    run_chat(cassettes, registry, conn, "update")

    rows = all_actions(conn)
    assert len(rows) == 1
    assert rows[0].status == "done"
    assert rows[0].inverse_json is None
    assert rows[0].description == "Updated a calendar event"


@pytest.mark.parametrize(
    "response",
    [
        {"isError": True, "content": [{"type": "text", "text": "boom"}]},
        {"error": "connector failed"},
    ],
)
def test_connector_error_response_is_not_recorded(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock, response: dict[str, object]
) -> None:
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(cassettes, "trash.yaml", "trash", TRASH, {"messageId": "msg_1"}, response)
    observed = make_observed(conn)
    observed.add("gmail_message", "msg_1", "test")

    run_chat(cassettes, registry, conn, "trash")

    assert all_actions(conn) == []


def test_record_executed_never_raises_on_bad_input(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    call = ToolCall(name=CREATE, input={"calendarId": "sandbox-cal", "summary": object()})
    ctx = FilterContext(context=Context.CHAT, profile="staging", exact_budget=None)

    registry.record_executed(call, {"id": "evt_2"}, ctx)

    assert all_actions(conn) == []


def test_exact_context_creates_no_action_but_keeps_the_response(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    call = ToolCall(name=DELETE, input={"calendarId": "sandbox-cal", "eventId": "evt_1"})
    ctx = FilterContext(context=Context.EXACT, profile="staging", exact_budget=ExactBudget([call]))

    registry.record_executed(call, {"ok": True}, ctx)

    assert all_actions(conn) == []
    [kept] = registry.take_exact()
    assert kept.call == call
    assert kept.response == {"ok": True}
    assert registry.take_exact() == []


def test_exact_context_keeps_no_response_on_connector_error(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    call = ToolCall(name=DELETE, input={"calendarId": "sandbox-cal", "eventId": "evt_1"})
    ctx = FilterContext(context=Context.EXACT, profile="staging", exact_budget=ExactBudget([call]))

    registry.record_executed(call, {"isError": True}, ctx)

    assert registry.take_exact() == []


# ---- is_jarvis_event and the delete guard -------------------------------------


def test_is_jarvis_event_is_true_only_for_events_jarvis_created(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    assert registry.is_jarvis_event("sandbox-cal", "evt_1") is False
    cassettes = tmp_path / "cassettes"
    chat_cassette(
        cassettes,
        "create.yaml",
        "create",
        CREATE,
        {"calendarId": "sandbox-cal", "summary": "Prueba"},
        {"id": "evt_1"},
    )

    run_chat(cassettes, registry, conn, "create")

    assert registry.is_jarvis_event("sandbox-cal", "evt_1") is True
    assert registry.is_jarvis_event("sandbox-cal", "evt_other") is False


def test_delete_passes_the_guard_only_for_an_event_jarvis_created(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    creations = tmp_path / "creations"
    chat_cassette(
        creations,
        "create.yaml",
        "create",
        CREATE,
        {"calendarId": "sandbox-cal", "summary": "Prueba"},
        {"id": "evt_1"},
    )
    run_chat(creations, registry, conn, "create")

    deletions = tmp_path / "deletions"
    chat_cassette(
        deletions,
        "own.yaml",
        "own",
        DELETE,
        {"calendarId": "sandbox-cal", "eventId": "evt_1"},
        {},
    )
    chat_cassette(
        deletions,
        "foreign.yaml",
        "foreign",
        DELETE,
        {"calendarId": "sandbox-cal", "eventId": "evt_ajeno"},
        {},
    )

    own = [e for e in run_chat(deletions, registry, conn, "own") if isinstance(e, ToolUse)]
    foreign = [e for e in run_chat(deletions, registry, conn, "foreign") if isinstance(e, ToolUse)]

    assert [event.allowed for event in own] == [True]
    assert [event.allowed for event in foreign] == [False]
    assert foreign[0].rule == "guard"


# ---- propose ------------------------------------------------------------------


def test_propose_creates_pending_proposal_that_expires_in_24_hours(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    call = ToolCall(name=NOTION_DELETE_PAGES, input={"page_ids": [SANDBOX_PAGE]})

    record = registry.propose(call, "Deleted Notion pages")

    assert record.action_type == "proposed"
    assert record.status == "pending"
    assert record.capability == "todos_notion"
    assert record.expires_at == clock.now + timedelta(hours=24)
    assert record.call_json == canonical_call_json(call)


def test_propose_rejects_reads_and_unknown_tools(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    with pytest.raises(ValueError, match="catalogued"):
        registry.propose(ToolCall(name=LIST_EVENTS, input={}), "Read events")
    with pytest.raises(ValueError, match="catalogued"):
        registry.propose(ToolCall(name="NoSuchTool", input={}), "Unknown")


# ---- transitions -------------------------------------------------------------


def test_registry_refuses_a_transition_outside_the_state_machine(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    call = ToolCall(name=DELETE, input={"calendarId": "sandbox-cal", "eventId": "evt_1"})
    record = registry.propose(call, "Deleted a calendar event")

    assert registry.transition(record.id, "pending", "undone") is False
    current = registry.get(record.id)
    assert current is not None
    assert current.status == "pending"
    assert registry.transition(record.id, "pending", "rejected") is True


def test_same_write_with_a_successful_response_is_recorded(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    """Control for the connector-error case: the same call, with success, is recorded."""
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(cassettes, "trash.yaml", "trash", TRASH, {"messageId": "msg_1"}, {"id": "msg_1"})
    make_observed(conn).add("gmail_message", "msg_1", "test")

    run_chat(cassettes, registry, conn, "trash")

    rows = all_actions(conn)
    assert len(rows) == 1
    assert rows[0].status == "done"
    assert rows[0].description == "Moved a message to the trash"


def test_staging_trash_inside_the_sandbox_is_undone_by_restore_and_inbox_from_the_pass_photo(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    """D-085: the inverse of a trash is untrash, plus INBOX when the pass read the message in it."""
    passes = MailPasses()
    passes.open([]).observe([mail_message("msg_1", ("INBOX", "UNREAD"))])
    registry = ActionsRegistry(
        ActionsRepository(conn), clock=clock, previous_labels=passes.labels_before
    )
    make_observed(conn).add("gmail_message", "msg_1", "test")
    cassettes = tmp_path / "cassettes"
    chat_cassette(cassettes, "trash.yaml", "trash", TRASH, {"messageId": "msg_1"}, {"id": "msg_1"})

    run_chat(cassettes, registry, conn, "trash")

    rows = all_actions(conn)
    assert len(rows) == 1
    assert rows[0].status == "done"
    assert json.loads(rows[0].inverse_json or "null") == [
        {"name": GMAIL_PREFIX + "untrash_message", "input": {"messageId": "msg_1"}},
        {
            "name": GMAIL_PREFIX + "update_message_labels",
            "input": {"messageId": "msg_1", "addLabelIds": ["INBOX"]},
        },
    ]


def test_a_staging_trash_with_no_pass_read_is_not_undoable(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    """D-085: without the labels of a pass reading there is no photo: the trash is not undoable."""
    registry = make_registry(conn, clock)
    make_observed(conn).add("gmail_message", "msg_1", "test")
    cassettes = tmp_path / "cassettes"
    chat_cassette(cassettes, "trash.yaml", "trash", TRASH, {"messageId": "msg_1"}, {"id": "msg_1"})

    run_chat(cassettes, registry, conn, "trash")

    rows = all_actions(conn)
    assert len(rows) == 1
    assert rows[0].inverse_json is None


def test_is_connector_error_recognizes_code_and_message() -> None:
    error = {"code": "validation_error", "message": "Invalid value", "request_id": "req_1"}

    assert is_connector_error(error) is True
    assert is_connector_error({"isError": True}) is True
    assert is_connector_error({"error": "boom"}) is True
    assert is_connector_error({"result": "ok"}) is False
    assert is_connector_error({"code": "only-code"}) is False


def test_a_chat_write_is_named_by_the_describer_and_the_generic_phrase_is_kept_otherwise(
    conn: sqlite3.Connection,
) -> None:
    clock = FakeClock()
    named: list[str | None] = [None]
    registry = ActionsRegistry(
        ActionsRepository(conn),
        clock=clock,
        describe_write=lambda _call: named[0],
    )
    call = ToolCall(name=CREATE, input={"calendarId": "sandbox-cal"})
    ctx = FilterContext(context=Context.CHAT, profile="staging", exact_budget=None)

    registry.record_executed(call, {"id": "evt_1"}, ctx)
    named[0] = "Added TO-DO Check smoke output"
    registry.record_executed(call, {"id": "evt_2"}, ctx)

    descriptions = [row.description for row in all_actions(conn)]
    assert descriptions == ["Created a calendar event", "Added TO-DO Check smoke output"]


def test_record_done_uses_the_description_it_is_given(conn: sqlite3.Connection) -> None:
    registry = ActionsRegistry(ActionsRepository(conn), clock=FakeClock())
    call = ToolCall(name=CREATE, input={"calendarId": "sandbox-cal"})

    registry.record_done(call, None, description="Finished project Review Smoke")
    registry.record_done(call, None)

    descriptions = [row.description for row in all_actions(conn)]
    assert descriptions == ["Finished project Review Smoke", "Created a calendar event"]


# ---- D-072: the pair (calendar, event) of a created event --------------------

PRINCIPAL = "principal@example.com"


ORGANIZER = {"email": PRINCIPAL, "self": True}


def _record_create(
    registry: ActionsRegistry, tool_input: dict[str, object], response: object
) -> None:
    """Records a create as a done action (the path of a sync or a project write, which takes the
    inverse the caller builds). Staging chat writes never create without a calendar."""
    call = ToolCall(CREATE, tool_input)
    registry.record_done(call, registry.inverse_for(call, response))


def _principal_registry(conn: sqlite3.Connection, clock: FakeClock) -> ActionsRegistry:
    return ActionsRegistry(ActionsRepository(conn), clock=clock, principal=lambda: PRINCIPAL)


def test_event_of_another_calendar_with_the_same_id_is_not_owned(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(
        cassettes,
        "create.yaml",
        "create",
        CREATE,
        {"calendarId": "sandbox-cal", "summary": "Prueba"},
        {"id": "evt_1"},
    )

    run_chat(cassettes, registry, conn, "create")

    assert registry.is_jarvis_event("sandbox-cal", "evt_1") is True
    assert registry.is_jarvis_event("other-cal", "evt_1") is False


def test_created_pair_is_stored_on_the_record(
    tmp_path: Path, conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    cassettes = tmp_path / "cassettes"
    chat_cassette(
        cassettes, "create.yaml", "create", CREATE, {"calendarId": "sandbox-cal"}, {"id": "evt_1"}
    )

    run_chat(cassettes, registry, conn, "create")

    [record] = all_actions(conn)
    assert record.calendar_id == "sandbox-cal"
    assert record.event_id == "evt_1"


def test_primary_absent_and_resolved_id_are_the_same_calendar(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = _principal_registry(conn, clock)

    _record_create(registry, {"summary": "Prueba"}, {"id": "evt_1", "organizer": ORGANIZER})

    assert registry.is_jarvis_event(PRINCIPAL, "evt_1") is True
    assert registry.is_jarvis_event("primary", "evt_1") is True
    assert registry.is_jarvis_event(None, "evt_1") is True


def test_primary_create_matches_primary_but_not_the_email_without_a_known_principal(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)

    _record_create(registry, {"summary": "Prueba"}, {"id": "evt_1", "organizer": ORGANIZER})

    # The create was made on "primary" (D-070). Without a known principal the email is not that
    # calendar, so it does not match (fail closed); "primary" and no calendar do.
    assert registry.is_jarvis_event(PRINCIPAL, "evt_1") is False
    assert registry.is_jarvis_event(None, "evt_1") is True


# ---- edits: the inverse comes from the photo taken before the edit (D-068) ----

UPDATE = "mcp__claude_ai_Google_Calendar__update_event"
BEFORE_PHOTO = EventPhoto(
    fields={
        "summary": "Team sync",
        "startTime": "2026-12-23T10:00:00-06:00",
        "endTime": "2026-12-23T10:30:00-06:00",
        "allDay": False,
        "location": None,
        "description": "Agenda placeholder",
    }
)


def _registry_with_photo(
    conn: sqlite3.Connection, clock: FakeClock, photo: EventPhoto | None
) -> ActionsRegistry:
    return ActionsRegistry(
        ActionsRepository(conn),
        clock=clock,
        previous_photo=lambda _calendar, _event_id: photo,
        describe_write=lambda call: None,
    )


def _chat_context() -> FilterContext:
    return FilterContext(Context.CHAT, "staging", None)


def test_recorded_edit_gets_the_inverse_from_the_photo_before_it(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = _registry_with_photo(conn, clock, BEFORE_PHOTO)
    call = ToolCall(UPDATE, {"calendarId": "sandbox-cal", "eventId": "evt_9", "summary": "Renamed"})

    registry.record_executed(call, {"id": "evt_9", "summary": "Renamed"}, _chat_context())

    [record] = ActionsRepository(conn).list_by_status("done")
    assert record.inverse_json is not None
    assert json.loads(record.inverse_json) == {
        "name": UPDATE,
        "input": {"calendarId": "sandbox-cal", "eventId": "evt_9", "summary": "Team sync"},
    }


def test_recorded_edit_without_a_photo_is_done_and_not_undoable(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = _registry_with_photo(conn, clock, None)
    call = ToolCall(UPDATE, {"eventId": "evt_9", "summary": "Renamed"})

    registry.record_executed(call, {"id": "evt_9"}, _chat_context())

    [record] = ActionsRepository(conn).list_by_status("done")
    assert record.inverse_json is None


def test_edit_in_exact_context_gets_no_inverse_from_a_photo_read_after_the_write(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    # The inverse of an edit is built before the write; a photo read after it would restore the
    # new values. The service asks for inverses after an exact run, so it gets none (fail closed).
    registry = _registry_with_photo(conn, clock, BEFORE_PHOTO)
    call = ToolCall(UPDATE, {"eventId": "evt_9", "summary": "Renamed"})

    assert registry.inverse_for(call, {"id": "evt_9"}) is None


def test_edit_description_is_named_for_the_action_without_its_text(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = ActionsRegistry(
        ActionsRepository(conn),
        clock=clock,
        previous_photo=lambda _c, _e: BEFORE_PHOTO,
        describe_write=lambda call: "Renamed Team sync to Standup",
    )
    call = ToolCall(UPDATE, {"eventId": "evt_9", "summary": "Standup"})

    registry.record_executed(call, {"id": "evt_9"}, _chat_context())

    [record] = ActionsRepository(conn).list_by_status("done")
    assert record.description == "Renamed Team sync to Standup"


def test_a_create_whose_undo_failed_is_still_an_event_of_jarvis(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = _principal_registry(conn, clock)
    _record_create(registry, {"summary": "Prueba"}, {"id": "evt_1", "organizer": ORGANIZER})
    [record] = ActionsRepository(conn).list_by_status("done")

    assert registry.transition(record.id, "done", "undo_failed", "guard") is True

    # The event is still in the calendar, so Jarvis still owns it and the undo can be retried.
    assert registry.is_jarvis_event("primary", "evt_1") is True


def test_a_create_that_was_undone_is_no_longer_an_event_of_jarvis(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = _principal_registry(conn, clock)
    _record_create(registry, {"summary": "Prueba"}, {"id": "evt_1", "organizer": ORGANIZER})
    [record] = ActionsRepository(conn).list_by_status("done")
    registry.transition(record.id, "done", "undone", None)

    assert registry.is_jarvis_event("primary", "evt_1") is False
