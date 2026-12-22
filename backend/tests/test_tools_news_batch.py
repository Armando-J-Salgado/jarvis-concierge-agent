"""The news batch (plan phase 3, § 6 step 2; D-042, D-055, D-061).

The Refresh of Noticias is an exact batch that runs in the ``news`` context: each listed call
passes once, web and system tools only, and no connector tool at all, even when it is listed.
"""

import pytest

from jarvis.brain.base import BrainRequest
from jarvis.config.schemas import Releases
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, ExactBudget, FilterContext, ToolCall
from jarvis.tools.names import (
    CALENDAR_LIST_EVENTS,
    GMAIL_PREFIX,
    NEWS_READ,
    NEWS_REFRESH,
    NOTION_PREFIX,
    TOOL_SEARCH,
)
from jarvis.tools.provenance import Provenance

SEARCH = ToolCall("WebSearch", {"query": "tennis latest news December 2026"})
SEARCH_OTHER = ToolCall("WebSearch", {"query": "movies latest news December 2026"})


class _Observed:
    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        return True

    def has(self, resource_type: str, resource_id: str) -> bool:
        return False


def _filter() -> ToolFilter:
    return ToolFilter(
        catalog=CATALOG,
        releases=Releases(),
        provenance=Provenance(None, _Observed()),
        jarvis_created_events=lambda calendar, event_id: False,
    )


def _news(*calls: ToolCall) -> FilterContext:
    return FilterContext(Context.NEWS, "staging", ExactBudget(calls))


def test_the_listed_web_search_is_allowed_in_the_news_batch() -> None:
    assert _filter().decide(SEARCH, _news(SEARCH)).allow is True


def test_a_web_search_that_is_not_listed_is_rejected_in_the_news_batch() -> None:
    decision = _filter().decide(SEARCH_OTHER, _news(SEARCH))

    assert decision.allow is False
    assert decision.rule == "context"


def test_each_listed_web_search_passes_once() -> None:
    context = _news(SEARCH)
    tool_filter = _filter()

    first = tool_filter.decide(SEARCH, context)
    second = tool_filter.decide(SEARCH, context)

    assert first.allow is True
    assert second.allow is False


@pytest.mark.parametrize(
    "call",
    [
        ToolCall(GMAIL_PREFIX + "search_threads", {"query": "newer_than:1d"}),
        ToolCall(CALENDAR_LIST_EVENTS, {"calendarId": "primary"}),
        ToolCall(NOTION_PREFIX + "notion-fetch", {"id": "aaaa"}),
    ],
)
def test_a_listed_connector_tool_is_rejected_in_the_news_batch(call: ToolCall) -> None:
    decision = _filter().decide(call, _news(call))

    assert decision.allow is False
    assert decision.rule == "context"


def test_tool_search_for_the_listed_web_search_is_allowed_in_the_news_batch() -> None:
    search = ToolCall(TOOL_SEARCH, {"query": "select:WebSearch"})

    assert _filter().decide(search, _news(SEARCH)).allow is True


def test_tool_search_for_an_unlisted_name_is_rejected_in_the_news_batch() -> None:
    search = ToolCall(TOOL_SEARCH, {"query": "select:WebFetch"})

    assert _filter().decide(search, _news(SEARCH)).allow is False


@pytest.mark.parametrize("name", [NEWS_READ, NEWS_REFRESH])
def test_the_news_local_tools_are_allowed_in_chat(name: str) -> None:
    decision = _filter().decide(ToolCall(name, {}), FilterContext(Context.CHAT, "staging", None))

    assert decision.allow is True


def test_web_search_is_still_rejected_in_chat() -> None:
    decision = _filter().decide(SEARCH, FilterContext(Context.CHAT, "staging", None))

    assert decision.allow is False


def test_a_news_batch_request_needs_its_calls() -> None:
    with pytest.raises(ValueError):
        BrainRequest(text="news batch", context=Context.NEWS)


def test_a_news_batch_request_carries_its_calls() -> None:
    request = BrainRequest(text="news batch", context=Context.NEWS, exact_calls=(SEARCH,))

    assert request.exact_calls == (SEARCH,)


def test_a_chat_request_cannot_carry_calls() -> None:
    with pytest.raises(ValueError):
        BrainRequest(text="hola", context=Context.CHAT, exact_calls=(SEARCH,))
