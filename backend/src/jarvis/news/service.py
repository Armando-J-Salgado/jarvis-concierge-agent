"""NewsService: the Refresh of the interest topics, the cache of News and its panel (phase 3, § 6).

The Refresh is one exact batch in the ``news`` context (D-042, D-055): a ``WebSearch`` per topic,
in the order of the file. A topic whose call did not run keeps ``read_failed``; a response of
unexpected shape keeps ``unreadable``. The others are still shown. Headlines come only from the
structured results of the search (D-069): the generated summary is never read.

Nothing here logs titles or links (D-050): counts and codes only.
"""

import logging
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

from jarvis.actions.registry import is_connector_error
from jarvis.brain.base import ExactResult
from jarvis.config.schemas import InterestTopic
from jarvis.events.schema import Clock, Event, PanelEvent, PanelPayload
from jarvis.news.calls import web_search_call
from jarvis.news.model import (
    ERROR_READ_FAILED,
    ERROR_UNREADABLE,
    Headline,
    NewsSnapshot,
    TopicReading,
    panel_json,
    snapshot_from_json,
    snapshot_to_json,
)
from jarvis.store.repositories import CacheRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.responses import web_search_results

NEWS_LOGGER = "jarvis.news"
NEWS_KEY = "news"
PANEL_NAME = "news"

ExactRunner = Callable[[Sequence[ToolCall]], Awaitable[list[ExactResult]]]


class NewsService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        run_exact: ExactRunner,
        publish: Callable[[Event], object],
        clock: Clock,
        topics: Sequence[InterestTopic],
    ) -> None:
        """``run_exact`` runs a news batch (``news`` context); ``topics`` keeps the file order."""
        self._exact = run_exact
        self._publish = publish
        self._clock = clock
        self._topics = tuple(topics)
        self._cache = CacheRepository(conn)
        self._logger = logging.getLogger(NEWS_LOGGER)

    # ---- reads -------------------------------------------------------------

    def panel_data(self, topic: str | None = None) -> dict[str, Any]:
        """The contract of ``GET /news`` and of the ``news`` panel. With ``topic``, only the topic
        whose name matches (exact, case-insensitive); used by the ``news_read`` local tool."""
        data = panel_json(self._load())
        if topic is not None:
            wanted = topic.casefold()
            data["topics"] = [t for t in data["topics"] if str(t["name"]).casefold() == wanted]
        return data

    # ---- Refresh -----------------------------------------------------------

    async def refresh(self) -> None:
        """One batch of searches, then the cache and the panel (D-071)."""
        today = self._clock().astimezone().date()
        readings: list[TopicReading] = []
        if self._topics:
            calls = [web_search_call(topic, today) for topic in self._topics]
            results = await self._exact(calls)
            readings = [
                _reading(topic, result) for topic, result in zip(self._topics, results, strict=True)
            ]
        snapshot = NewsSnapshot(updated_at=self._clock().isoformat(), topics=tuple(readings))
        self._cache.put(NEWS_KEY, snapshot_to_json(snapshot))
        self._logger.info(
            "news refreshed",
            extra={
                "event": "news",
                "reason": f"topics={len(readings)} "
                f"failed={sum(1 for r in readings if r.error is not None)} "
                f"headlines={sum(len(r.headlines) for r in readings)}",
            },
        )
        self._emit_panel()

    # ---- storage and publishing --------------------------------------------

    def _load(self) -> NewsSnapshot | None:
        entry = self._cache.get(NEWS_KEY)
        if entry is None:
            return None
        try:
            return snapshot_from_json(entry.value_json)
        except (ValueError, KeyError, TypeError):
            self._logger.error("news cache is damaged", extra={"event": "news", "reason": "cache"})
            return None

    def _emit_panel(self) -> None:
        event = PanelEvent(
            command_id=None,
            ts=self._clock(),
            payload=PanelPayload(panel=PANEL_NAME, data=self.panel_data()),
        )
        try:
            self._publish(event)
        except Exception as exc:
            self._logger.error(
                "could not publish the news panel",
                extra={"event": "news", "reason": type(exc).__name__},
            )


def _reading(topic: InterestTopic, result: ExactResult) -> TopicReading:
    """What one search gave. Anything but an executed call with a readable answer is an error of
    this topic only (plan phase 3, § 6 step 4)."""
    if result.status != "executed" or is_connector_error(result.response):
        return TopicReading(name=topic.name, error=ERROR_READ_FAILED, headlines=())
    found = web_search_results(result.response, limit=topic.max_headlines)
    if found is None:
        return TopicReading(name=topic.name, error=ERROR_UNREADABLE, headlines=())
    headlines = tuple(
        Headline(title=item.title, url=item.url, source=item.source) for item in found
    )
    return TopicReading(name=topic.name, error=None, headlines=headlines)
