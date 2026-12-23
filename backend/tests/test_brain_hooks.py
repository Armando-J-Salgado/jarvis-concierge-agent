import logging
from collections.abc import AsyncIterator, Callable
from typing import Any

import pytest
from support_brain import FilterKit, build_filter_kit

from jarvis.brain.base import ExactResult
from jarvis.brain.hooks import ExactCollector, ToolGate, drain_exact
from jarvis.config.schemas import Sandbox
from jarvis.tools.model import Context, ExactBudget, FilterContext, ToolCall
from jarvis.tools.names import CALENDAR_CREATE_EVENT, CALENDAR_PREFIX, GMAIL_PREFIX

SENTINEL = "SENTINEL-4c1e7a"
STAGING = FilterContext(context=Context.CHAT, profile="staging", exact_budget=None)
PRODUCTION = FilterContext(context=Context.CHAT, profile="production", exact_budget=None)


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


# ---- exact batch collector (D-055) -------------------------------------------

READ_A = ToolCall(f"{CALENDAR_PREFIX}list_events", {"calendarId": "a"})
READ_B = ToolCall(f"{CALENDAR_PREFIX}list_events", {"calendarId": "b"})
READ_C = ToolCall(f"{CALENDAR_PREFIX}get_event", {"eventId": "c"})


def test_collector_returns_responses_in_the_batch_order_not_the_arrival_order() -> None:
    collector = ExactCollector([READ_A, READ_B, READ_C])

    collector.record(READ_C, {"c": 1})
    collector.record(READ_A, {"a": 1})
    collector.record(READ_B, {"b": 1})

    assert collector.results() == [
        ExactResult(READ_A, "executed", {"a": 1}),
        ExactResult(READ_B, "executed", {"b": 1}),
        ExactResult(READ_C, "executed", {"c": 1}),
    ]


def test_collector_marks_the_calls_that_never_arrived_as_not_executed() -> None:
    collector = ExactCollector([READ_A, READ_B])

    collector.record(READ_B, {"b": 1})

    assert collector.results() == [
        ExactResult(READ_A, "not_executed", None),
        ExactResult(READ_B, "executed", {"b": 1}),
    ]


def test_collector_fills_two_identical_calls_one_slot_each() -> None:
    collector = ExactCollector([READ_A, READ_A])

    collector.record(READ_A, "first")
    collector.record(READ_A, "second")
    collector.record(READ_A, "third")

    assert collector.results() == [
        ExactResult(READ_A, "executed", "first"),
        ExactResult(READ_A, "executed", "second"),
    ]


def test_collector_ignores_a_call_that_is_not_in_the_batch() -> None:
    collector = ExactCollector([READ_A])

    collector.record(READ_B, {"b": 1})

    assert collector.results() == [ExactResult(READ_A, "not_executed", None)]


def test_collector_never_raises_on_a_call_it_cannot_compare() -> None:
    collector = ExactCollector([READ_A])

    collector.record(ToolCall(READ_A.name, {"calendarId": object()}), {})

    assert collector.results() == [ExactResult(READ_A, "not_executed", None)]


def test_post_tool_use_feeds_the_collector_of_an_exact_order(kit: FilterKit) -> None:
    gate = ToolGate(kit.tool_filter, kit.provenance)
    collector = ExactCollector([READ_A])
    budget = ExactBudget([READ_A])
    ctx = FilterContext(context=Context.EXACT, profile="staging", exact_budget=budget)

    gate.post_tool_use(READ_A, {"events": []}, ctx, collector=collector)

    assert collector.results() == [ExactResult(READ_A, "executed", {"events": []})]


async def test_drain_exact_consumes_the_whole_turn() -> None:
    seen: list[str] = []

    async def turn() -> AsyncIterator[str]:
        for name in ("one", "two"):
            seen.append(name)
            yield name

    await drain_exact(turn(), timeout=5)

    assert seen == ["one", "two"]


async def test_drain_exact_gives_up_after_the_timeout_without_raising() -> None:
    import asyncio

    async def stalled() -> AsyncIterator[None]:
        await asyncio.sleep(10)
        yield None

    await drain_exact(stalled(), timeout=0.05)


# ---- the hook sees the normalized response (SDK wraps MCP results as text) -----


def test_post_tool_use_hands_the_normalized_response_to_every_consumer(kit: FilterKit) -> None:
    seen: list[Any] = []

    def on_executed(call: ToolCall, response: Any, context: FilterContext) -> None:
        seen.append(response)

    gate = ToolGate(kit.tool_filter, kit.provenance, on_executed=on_executed)
    collector = ExactCollector([CALENDAR_CREATE_EVENT_CALL])
    budget = ExactBudget([CALENDAR_CREATE_EVENT_CALL])
    ctx = FilterContext(context=Context.EXACT, profile="staging", exact_budget=budget)

    gate.post_tool_use(CALENDAR_CREATE_EVENT_CALL, '{"id": "evt_1"}', ctx, collector=collector)

    assert seen == [{"id": "evt_1"}]
    assert collector.results() == [
        ExactResult(CALENDAR_CREATE_EVENT_CALL, "executed", {"id": "evt_1"})
    ]
    assert kit.observed.has("calendar_event", "evt_1")


def test_post_tool_use_of_a_connector_error_text_reaches_on_executed_as_an_error(
    kit: FilterKit,
) -> None:
    seen: list[Any] = []

    gate = ToolGate(
        kit.tool_filter,
        kit.provenance,
        on_executed=lambda _call, response, _ctx: seen.append(response),
    )
    text = '{"isError": true, "message": "bad"}'

    gate.post_tool_use(CALENDAR_CREATE_EVENT_CALL, text, STAGING)

    assert seen == [{"isError": True, "message": "bad"}]


CALENDAR_CREATE_EVENT_CALL = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"})


# ---- a failed call of an exact batch (D-060) -------------------------------------


def test_collector_marks_the_first_open_slot_of_a_failed_call() -> None:
    collector = ExactCollector([READ_A, READ_B])

    collector.fail(READ_A)

    assert collector.results() == [
        ExactResult(READ_A, "failed", None),
        ExactResult(READ_B, "not_executed", None),
    ]


def test_collector_fills_a_later_slot_after_a_failed_one_with_the_same_call() -> None:
    collector = ExactCollector([READ_A, READ_A])

    collector.fail(READ_A)
    collector.record(READ_A, {"n": 2})

    assert [result.status for result in collector.results()] == ["failed", "executed"]


def test_failed_call_is_logged_by_tool_name_only(caplog: pytest.LogCaptureFixture) -> None:
    kit = build_filter_kit()
    gate = ToolGate(kit.tool_filter, kit.provenance)

    with caplog.at_level(logging.WARNING, logger="jarvis.brain"):
        gate.tool_failed(READ_A, None)

    records = [r for r in caplog.records if r.name == "jarvis.brain"]
    assert [(getattr(r, "tool", None), getattr(r, "reason", None)) for r in records] == [
        (READ_A.name, "failed")
    ]
    assert "calendarId" not in caplog.text


def test_exact_tool_search_is_never_replaced_by_an_authorized_call(kit: FilterKit) -> None:
    """D-061: the D-059 replacement does not apply to ToolSearch; it is decided as it is."""
    gate = ToolGate(kit.tool_filter, kit.provenance)
    listed = ToolCall(GMAIL_PREFIX + "trash_message", {"messageId": "m1"})
    search = ToolCall("ToolSearch", {"query": f"select:{listed.name}"})
    context = FilterContext(Context.EXACT, "staging", ExactBudget([listed]))

    chosen, decision = gate.decide(search, context)

    assert chosen == search
    assert decision.allow is True
    assert context.exact_budget is not None and context.exact_budget.has(listed)


async def test_drain_exact_hands_each_quota_event_to_on_quota() -> None:
    from jarvis.brain.base import Quota, QuotaInfo, Text

    seen: list[QuotaInfo] = []
    info = QuotaInfo(
        five_hour_pct=91.0, seven_day_pct=4.0, five_hour_resets_at=1, seven_day_resets_at=2
    )

    async def turn() -> AsyncIterator[object]:
        yield Text(delta="hola")
        yield Quota(info=info)

    await drain_exact(turn(), timeout=5, on_quota=seen.append)

    assert seen == [info]
