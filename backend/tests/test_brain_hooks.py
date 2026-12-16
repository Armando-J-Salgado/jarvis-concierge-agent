import logging
from collections.abc import Callable
from typing import Any

import pytest
from support_brain import FilterKit

from jarvis.brain.hooks import ToolGate
from jarvis.config.schemas import Sandbox
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import CALENDAR_CREATE_EVENT, CALENDAR_PREFIX, GMAIL_PREFIX

SENTINEL = "SENTINEL-4c1e7a"
STAGING = FilterContext(context=Context.CHAT, profile="staging", exact_call=None)
PRODUCTION = FilterContext(context=Context.CHAT, profile="production", exact_call=None)


@pytest.fixture
def kit(
    make_filter_kit: Callable[[Sandbox | None], FilterKit],
) -> FilterKit:
    return make_filter_kit(Sandbox(calendar_id="sandbox-cal", gmail_label="jarvis-test"))


def test_pre_tool_use_denies_a_prohibited_tool(kit: FilterKit) -> None:
    gate = ToolGate(kit.tool_filter, kit.provenance)

    decision = gate.pre_tool_use(ToolCall(f"{GMAIL_PREFIX}send_message", {}), STAGING)

    assert decision.allow is False
    assert decision.rule == "global_prohibition"


def test_pre_tool_use_allows_a_read(kit: FilterKit) -> None:
    gate = ToolGate(kit.tool_filter, kit.provenance)

    decision = gate.pre_tool_use(ToolCall(f"{CALENDAR_PREFIX}list_events", {}), STAGING)

    assert decision.allow is True


def test_pre_tool_use_logs_decision_without_input(
    kit: FilterKit, caplog: pytest.LogCaptureFixture
) -> None:
    gate = ToolGate(kit.tool_filter, kit.provenance)
    call = ToolCall(f"{GMAIL_PREFIX}send_message", {"body": SENTINEL})

    with caplog.at_level(logging.INFO, logger="jarvis.brain"):
        gate.pre_tool_use(call, STAGING)

    records = [r for r in caplog.records if r.name == "jarvis.brain"]
    assert len(records) == 1
    assert vars(records[0])["decision"] == "deny"
    assert vars(records[0])["tool"] == f"{GMAIL_PREFIX}send_message"
    assert SENTINEL not in caplog.text


def test_post_tool_use_registers_provenance_in_staging(kit: FilterKit) -> None:
    gate = ToolGate(kit.tool_filter, kit.provenance)
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"})

    gate.post_tool_use(call, {"id": "evt_1"}, STAGING)

    assert kit.observed.has("calendar_event", "evt_1")


def test_post_tool_use_does_not_register_in_production(kit: FilterKit) -> None:
    gate = ToolGate(kit.tool_filter, kit.provenance)
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"})

    gate.post_tool_use(call, {"id": "evt_1"}, PRODUCTION)

    assert kit.observed.rows == set()


def test_post_tool_use_calls_the_extension_point(kit: FilterKit) -> None:
    seen: list[tuple[ToolCall, Any, FilterContext]] = []

    def on_executed(call: ToolCall, response: Any, context: FilterContext) -> None:
        seen.append((call, response, context))

    gate = ToolGate(kit.tool_filter, kit.provenance, on_executed=on_executed)
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"})

    gate.post_tool_use(call, {"id": "evt_1"}, STAGING)

    assert seen == [(call, {"id": "evt_1"}, STAGING)]


def test_post_tool_use_without_callback_is_a_no_op(kit: FilterKit) -> None:
    gate = ToolGate(kit.tool_filter, kit.provenance)

    gate.post_tool_use(ToolCall("x", {}), None, STAGING)
