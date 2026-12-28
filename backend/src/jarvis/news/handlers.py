"""The handlers of the News local tools (plan phase 3, § 6 step 5). The brain calls them for
``mcp__jarvis__news_read`` and ``mcp__jarvis__news_refresh``.

``news_read`` answers from the cache; if the news was never read, it asks for the Refresh itself.
``news_refresh`` asks the order in
progress to wait for the Refresh (D-118): the order runs it after its first turn and then answers
with the new headlines. The Refresh only writes the cache at its end, so it can be cut short.
A bad argument raises; the brain turns that into an error result for the model.
"""

from typing import Any

from jarvis.brain.local_tools import LocalHandler, ReadDefer
from jarvis.news.service import NewsService


def news_handlers(service: NewsService, defer: ReadDefer) -> dict[str, LocalHandler]:
    async def news_read(arguments: dict[str, Any]) -> Any:
        topic = arguments.get("topic")
        if topic is not None and not isinstance(topic, str):
            raise ValueError("topic must be text")
        data = service.panel_data(topic)
        if data.get("updated_at") is None:
            # Never read: the order waits for the search instead of saying there is no news (D-118).
            return {**data, "text": defer("news_refresh", service.refresh, cancellable=True)}
        return data

    async def news_refresh(_arguments: dict[str, Any]) -> Any:
        text = defer("news_refresh", service.refresh, cancellable=True)
        return {"text": text}

    handlers: dict[str, LocalHandler] = {
        "news_read": news_read,
        "news_refresh": news_refresh,
    }
    return handlers
