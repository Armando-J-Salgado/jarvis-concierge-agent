"""Event envelope: shape, version, timestamps and the rule that tool events carry no arguments."""

import json
from datetime import UTC, datetime
from typing import Any

import pydantic
import pytest
from pydantic import TypeAdapter

from jarvis.events.schema import (
    ActionEvent,
    ActionPayload,
    DoneEvent,
    DonePayload,
    ErrorEvent,
    ErrorPayload,
    Event,
    PanelEvent,
    PanelPayload,
    QuotaEvent,
    QuotaPayload,
    StatusEvent,
    StatusPayload,
    TextEvent,
    TextPayload,
    ToolEvent,
    ToolPayload,
)

TS = datetime(2026, 12, 16, 10, 30, tzinfo=UTC)
LEAK_MARKER = "SENTINEL-2c9d41"


def _wire(event: pydantic.BaseModel) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(event.model_dump_json())
    return data


def test_status_event_has_the_envelope_and_the_queued_position() -> None:
    event = StatusEvent(command_id="abc", ts=TS, payload=StatusPayload(state="queued", position=2))

    assert _wire(event) == {
        "v": 1,
        "type": "status",
        "command_id": "abc",
        "ts": "2026-12-16T10:30:00Z",
        "payload": {"state": "queued", "position": 2},
    }


def test_idle_status_has_no_command_and_no_position() -> None:
    event = StatusEvent(command_id=None, ts=TS, payload=StatusPayload(state="idle", position=None))

    assert _wire(event)["command_id"] is None
    assert _wire(event)["payload"] == {"state": "idle", "position": None}


def test_acting_status_names_its_step_and_other_statuses_have_no_step_key() -> None:
    acting = StatusEvent(
        command_id="abc", ts=TS, payload=StatusPayload(state="acting", position=None, step="news")
    )
    thinking = StatusEvent(
        command_id="abc", ts=TS, payload=StatusPayload(state="thinking", position=None)
    )

    assert _wire(acting)["payload"] == {"state": "acting", "position": None, "step": "news"}
    assert _wire(thinking)["payload"] == {"state": "thinking", "position": None}


def test_a_step_outside_the_fixed_list_is_rejected() -> None:
    with pytest.raises(pydantic.ValidationError):
        StatusPayload.model_validate(
            {"state": "acting", "position": None, "step": "Refreshing my inbox"}
        )


def test_unknown_status_state_is_rejected() -> None:
    with pytest.raises(pydantic.ValidationError):
        StatusPayload.model_validate({"state": "sleeping", "position": None})


def test_naive_timestamp_is_rejected() -> None:
    with pytest.raises(pydantic.ValidationError):
        StatusEvent(
            command_id=None,
            ts=datetime(2026, 12, 16, 10, 30),
            payload=StatusPayload(state="idle", position=None),
        )


def test_tool_event_has_name_verdict_and_reason_only() -> None:
    event = ToolEvent(
        command_id="abc",
        ts=TS,
        payload=ToolPayload(
            name="mcp__claude_ai_Gmail__send_message",
            allowed=False,
            reason="tool is globally prohibited",
            rule="global_prohibition",
        ),
    )

    payload = _wire(event)["payload"]
    assert isinstance(payload, dict)
    assert set(payload) == {"name", "allowed", "reason", "rule"}


def test_tool_payload_refuses_extra_fields_such_as_arguments() -> None:
    with pytest.raises(pydantic.ValidationError):
        ToolPayload.model_validate(
            {"name": "x", "allowed": True, "reason": "r", "rule": "r", "input": {"to": LEAK_MARKER}}
        )


def test_every_event_type_round_trips_through_the_union() -> None:
    events: list[Event] = [
        TextEvent(command_id="c", ts=TS, payload=TextPayload(delta="Hola")),
        ActionEvent(
            command_id=None,
            ts=TS,
            payload=ActionPayload(
                action_id=1,
                action_type="proposed",
                status="pending",
                capability="mail",
                description="Moved a message to the trash",
                reason=None,
            ),
        ),
        QuotaEvent(
            command_id=None,
            ts=TS,
            payload=QuotaPayload(
                five_hour_pct=12.5,
                seven_day_pct=40.0,
                five_hour_resets_at=1,
                seven_day_resets_at=2,
            ),
        ),
        ErrorEvent(command_id="c", ts=TS, payload=ErrorPayload(kind="internal_error", message="m")),
        DoneEvent(command_id="c", ts=TS, payload=DonePayload(session_id=None)),
        PanelEvent(command_id=None, ts=TS, payload=PanelPayload(panel="mail", data={})),
    ]
    adapter: TypeAdapter[Event] = TypeAdapter(Event)

    for event in events:
        parsed = adapter.validate_json(event.model_dump_json())
        assert parsed == event
        assert _wire(event)["v"] == 1


def test_action_event_never_has_the_call_or_its_values() -> None:
    event = ActionEvent(
        command_id=None,
        ts=TS,
        payload=ActionPayload(
            action_id=7,
            action_type="executed",
            status="done",
            capability="calendar",
            description="Created a calendar event",
            reason=None,
        ),
    )

    assert "call_json" not in event.model_dump_json()
    assert LEAK_MARKER not in event.model_dump_json()
