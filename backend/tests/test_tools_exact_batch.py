"""Exact batch at the filter (D-055): each authorized call passes once, and only when it is allowed.

The budget is an object created per order. It is consumed inside ``ToolFilter.decide`` only
when the final decision is ``allow``, so a call rejected by a later layer keeps its quota.
"""

from collections.abc import Mapping
from datetime import date

from jarvis.config.schemas import Capabilities, CapabilityRelease, Releases, Sandbox
from jarvis.tools.catalog import CATALOG, ToolSpec
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import (
    Context,
    ExactBudget,
    FilterContext,
    Profile,
    ToolCall,
)
from jarvis.tools.names import GMAIL_LABEL_MESSAGE, NOTION_PREFIX
from jarvis.tools.provenance import Provenance

OBS_NOTION = "aaaaaaaabbbbccccddddeeeeeeeeeeee"
OTHER_NOTION = "fedcba9876543210fedcba9876543210"
SANDBOX = Sandbox(notion_root="01234567-89ab-cdef-0123-456789abcdef", gmail_label="jarvis-test")
FETCH = NOTION_PREFIX + "notion-fetch"
QUERY = NOTION_PREFIX + "notion-query-data-sources"
UPDATE = NOTION_PREFIX + "notion-update-page"


class _Observed:
    def __init__(self) -> None:
        self._known = {("notion", OBS_NOTION)}

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        if (resource_type, resource_id) in self._known:
            return False
        self._known.add((resource_type, resource_id))
        return True

    def has(self, resource_type: str, resource_id: str) -> bool:
        return (resource_type, resource_id) in self._known


def _filter(
    releases: Releases | None = None, catalog: Mapping[str, ToolSpec] = CATALOG
) -> ToolFilter:
    return ToolFilter(
        catalog=catalog,
        releases=releases or Releases(),
        # Production has its own root and store (D-064): it observes OBS_NOTION by itself.
        provenance=Provenance(
            SANDBOX,
            _Observed(),
            production_root=SANDBOX.notion_root,
            production_observed=_Observed(),
        ),
        jarvis_created_events=lambda _calendar, _event_id: False,
    )


def _exact(budget: ExactBudget, profile: Profile = "staging") -> FilterContext:
    return FilterContext(Context.EXACT, profile, budget)


def _notion_released() -> Releases:
    release = CapabilityRelease(released=True, date=date(2026, 12, 17), decision="D-028")
    return Releases(capabilities=Capabilities(todos_notion=release))


# ---- the budget itself --------------------------------------------------------


def test_budget_counts_identical_calls_apart() -> None:
    call = ToolCall(FETCH, {"id": OBS_NOTION})
    budget = ExactBudget([call, call])

    assert budget.consume(call) is True
    assert budget.consume(call) is True
    assert budget.consume(call) is False


def test_budget_refuses_a_call_that_was_not_authorized() -> None:
    budget = ExactBudget([ToolCall(FETCH, {"id": OBS_NOTION})])

    assert budget.has(ToolCall(FETCH, {"id": OTHER_NOTION})) is False
    assert budget.has(ToolCall(QUERY, {"id": OBS_NOTION})) is False


def test_budget_ignores_key_order_of_the_input() -> None:
    budget = ExactBudget([ToolCall(QUERY, {"a": 1, "b": 2})])

    assert budget.consume(ToolCall(QUERY, {"b": 2, "a": 1})) is True


def test_budget_never_authorizes_an_input_that_is_not_json() -> None:
    budget = ExactBudget([ToolCall(QUERY, {"a": object()})])

    assert budget.has(ToolCall(QUERY, {"a": object()})) is False


# ---- a batch of reads ---------------------------------------------------------


def test_batch_of_three_reads_is_allowed_in_order() -> None:
    calls = [
        ToolCall(FETCH, {"id": OBS_NOTION}),
        ToolCall(QUERY, {"data": {"mode": "rows", "data_source_url": "collection://x"}}),
        ToolCall(FETCH, {"id": OTHER_NOTION}),
    ]
    budget = ExactBudget(calls)
    tool_filter = _filter()

    decisions = [tool_filter.decide(call, _exact(budget)) for call in calls]

    assert [decision.allow for decision in decisions] == [True, True, True]


def test_a_call_repeated_beyond_its_quota_is_rejected_with_context() -> None:
    call = ToolCall(FETCH, {"id": OBS_NOTION})
    budget = ExactBudget([call])
    tool_filter = _filter()

    first = tool_filter.decide(call, _exact(budget))
    second = tool_filter.decide(call, _exact(budget))

    assert first.allow is True
    assert second.allow is False
    assert second.rule == "context"


def test_two_identical_calls_in_the_batch_are_two_quotas() -> None:
    call = ToolCall(FETCH, {"id": OBS_NOTION})
    budget = ExactBudget([call, call])
    tool_filter = _filter()

    decisions = [tool_filter.decide(call, _exact(budget)) for _ in range(3)]

    assert [decision.allow for decision in decisions] == [True, True, False]
    assert decisions[2].rule == "context"


def test_a_call_outside_the_batch_is_rejected_with_context() -> None:
    budget = ExactBudget([ToolCall(FETCH, {"id": OBS_NOTION})])

    decision = _filter().decide(ToolCall(FETCH, {"id": OTHER_NOTION}), _exact(budget))

    assert decision.allow is False
    assert decision.rule == "context"


def test_an_exact_context_without_a_budget_rejects_everything() -> None:
    decision = _filter().decide(
        ToolCall(FETCH, {"id": OBS_NOTION}), FilterContext(Context.EXACT, "staging", None)
    )

    assert decision.rule == "context"


# ---- quota consumed only by a final allow ------------------------------------


def test_a_profile_rejection_does_not_consume_the_quota() -> None:
    write = ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "obs-msg", "labelIds": ["Label_1"]})
    budget = ExactBudget([write])

    decision = _filter(releases=Releases()).decide(write, _exact(budget, "production"))

    assert decision.rule == "profile"
    assert budget.has(write) is True


def test_a_guard_rejection_does_not_consume_the_quota() -> None:
    update = ToolCall(UPDATE, {"page_id": OBS_NOTION, "is_skill": True})
    budget = ExactBudget([update])

    decision = _filter().decide(update, _exact(budget))

    assert decision.allow is False
    assert decision.rule == "guard"
    assert budget.has(update) is True


def test_a_prohibited_call_in_the_batch_does_not_consume_anything() -> None:
    prohibited = ToolCall("mcp__claude_ai_Gmail__send_message", {"to": "x"})
    budget = ExactBudget([prohibited])

    decision = _filter().decide(prohibited, _exact(budget))

    assert decision.rule == "global_prohibition"
    assert budget.has(prohibited) is True


def test_an_allowed_write_consumes_its_quota_once() -> None:
    update = ToolCall(UPDATE, {"page_id": OBS_NOTION, "command": "update_properties"})
    budget = ExactBudget([update])
    tool_filter = _filter()

    assert tool_filter.decide(update, _exact(budget)).allow is True
    assert tool_filter.decide(update, _exact(budget)).rule == "context"


def test_the_quota_survives_a_profile_rejection_in_production() -> None:
    update = ToolCall(UPDATE, {"page_id": OBS_NOTION, "command": "update_properties"})
    budget = ExactBudget([update])

    rejected = _filter().decide(update, _exact(budget, "production"))
    allowed = _filter(releases=_notion_released()).decide(update, _exact(budget, "production"))

    assert rejected.rule == "profile"
    assert allowed.allow is True


# ---- the authorized call that runs in place of the model's (D-059) -------------

_READ_A = ToolCall("mcp__claude_ai_Google_Calendar__list_events", {"calendarId": "a"})
_READ_B = ToolCall("mcp__claude_ai_Google_Calendar__list_events", {"calendarId": "b"})
_OTHER = ToolCall("mcp__claude_ai_Google_Calendar__get_event", {"calendarId": "a"})


def test_choose_returns_the_identical_authorized_call() -> None:
    budget = ExactBudget([_READ_A, _READ_B])

    assert budget.choose(_READ_B) == _READ_B


def test_choose_replaces_a_wrong_input_with_the_first_same_name_call_that_has_quota() -> None:
    budget = ExactBudget([_READ_A, _READ_B])
    wrapped = ToolCall(_READ_A.name, {"input": '{"calendarId": "z"}'})

    assert budget.choose(wrapped) == _READ_A
    budget.consume(_READ_A)
    assert budget.choose(wrapped) == _READ_B
    budget.consume(_READ_B)
    assert budget.choose(wrapped) is None


def test_choose_never_picks_a_call_with_another_name() -> None:
    budget = ExactBudget([_READ_A])

    assert budget.choose(_OTHER) is None


def test_choose_skips_an_exhausted_identical_call_for_the_same_name() -> None:
    budget = ExactBudget([_READ_A, _READ_B])
    budget.consume(_READ_B)

    assert budget.choose(_READ_B) == _READ_A
