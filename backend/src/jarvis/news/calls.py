"""The exact calls of the News Refresh (plan phase 3, § 6 step 2, D-055, D-069).

One ``WebSearch`` per topic. The brain runs them as one batch in the ``news`` context: web tools
only, and each call once. The model may add fields such as ``mode``; the batch runs the call as
it was authorized here (D-059), so the input below is the one that counts.
"""

from datetime import date
from typing import Any

from jarvis.config.schemas import InterestTopic
from jarvis.news.model import search_query
from jarvis.tools.model import ToolCall
from jarvis.tools.names import WEB_SEARCH


def web_search_call(topic: InterestTopic, today: date) -> ToolCall:
    """The search of one topic. ``allowed_domains`` is set only when the topic lists sites."""
    tool_input: dict[str, Any] = {"query": search_query(topic, today)}
    if topic.sites:
        tool_input["allowed_domains"] = list(topic.sites)
    return ToolCall(WEB_SEARCH, tool_input)
