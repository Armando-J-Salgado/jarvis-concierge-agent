"""The summary context (phase 5, D-095): the wording of the daily summary runs with no tool at
all, in both profiles. Connector reads and writes, web search, local tools and ToolSearch are all
rejected in ``summary`` (rule ``context``), while the same local read still passes in chat."""

import pytest
from support_mail import OBSERVED, call, chat, gate, open_pass

from jarvis.tools.catalog import CATALOG
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import (
    CALENDAR_LIST_EVENTS,
    NEWS_READ,
    NEWS_REFRESH,
    SUMMARY_RUN,
    TOOL_SEARCH,
    WEB_SEARCH,
)

PROFILES = ["staging", "production"]

SUMMARY_CALLS = [
    ToolCall(CALENDAR_LIST_EVENTS, {"calendarId": "primary"}),
    ToolCall(WEB_SEARCH, {"query": "tennis news"}),
    ToolCall(NEWS_READ, {}),
    ToolCall(NEWS_REFRESH, {}),
    ToolCall(SUMMARY_RUN, {}),
    ToolCall(TOOL_SEARCH, {"query": "select:mcp__jarvis__news_read"}),
    call("trash_message", messageId=OBSERVED),
]


@pytest.mark.parametrize("profile", PROFILES)
@pytest.mark.parametrize("tool_call", SUMMARY_CALLS, ids=lambda c: c.name)
def test_summary_context_rejects_every_tool(profile: str, tool_call: ToolCall) -> None:
    context = FilterContext(Context.SUMMARY, profile, None)  # type: ignore[arg-type]

    decision = gate(passes=open_pass()).decide(tool_call, context)

    assert decision.allow is False
    assert decision.rule == "context"


@pytest.mark.parametrize("profile", PROFILES)
def test_summary_context_rejects_a_connector_that_is_not_catalogued(profile: str) -> None:
    decision = gate().decide(
        ToolCall("mcp__claude_ai_Gmail__send_message", {}),
        FilterContext(Context.SUMMARY, profile, None),  # type: ignore[arg-type]
    )

    assert decision.allow is False


@pytest.mark.parametrize("profile", PROFILES)
def test_the_same_local_read_still_passes_in_chat(profile: str) -> None:
    """Control: the rejection comes from the summary context, not from the tool itself."""
    decision = gate().decide(ToolCall(NEWS_READ, {}), chat(profile))  # type: ignore[arg-type]

    assert decision.allow is True


def test_summary_run_is_a_catalogued_local_system_read() -> None:
    assert SUMMARY_RUN in CATALOG
    assert CATALOG[SUMMARY_RUN].kind.value == "read"
