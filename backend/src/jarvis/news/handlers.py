"""The handlers of the News local tools (plan phase 3, § 6 step 5). The brain calls them for
``mcp__jarvis__news_read`` and ``mcp__jarvis__news_refresh``.

``news_read`` answers from the cache and never searches. ``news_refresh`` only schedules the
Refresh: it runs after the order in progress (D-048, D-057), so the order never waits for the web.
A bad argument raises; the brain turns that into an error result for the model.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from jarvis.brain.local_tools import LocalHandler
from jarvis.news.service import NewsService


def news_handlers(
    service: NewsService,
    schedule: Callable[[Callable[[], Awaitable[object]]], None],
) -> dict[str, LocalHandler]:
    async def news_read(arguments: dict[str, Any]) -> Any:
        topic = arguments.get("topic")
        if topic is not None and not isinstance(topic, str):
            raise ValueError("topic must be text")
        return service.panel_data(topic)

    async def news_refresh(_arguments: dict[str, Any]) -> Any:
        schedule(service.refresh)
        return {"text": "news refresh scheduled"}

    handlers: dict[str, LocalHandler] = {
        "news_read": news_read,
        "news_refresh": news_refresh,
    }
    return handlers
