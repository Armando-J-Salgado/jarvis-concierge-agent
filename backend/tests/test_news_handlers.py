"""The news local tools (plan phase 3, § 6 step 5): ``news_read`` reads the cache and
``news_refresh`` schedules the Refresh. Both only answer or schedule; no search runs in the order.
"""

import sqlite3
from collections.abc import Awaitable, Callable, Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from jarvis.config.schemas import InterestTopic
from jarvis.news.handlers import news_handlers
from jarvis.news.service import NewsService
from jarvis.store.db import connect
from jarvis.store.migrations import migrate

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=timezone(timedelta(hours=-6)))


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def _service(conn: sqlite3.Connection) -> NewsService:
    return NewsService(
        conn,
        run_exact=_no_run,
        publish=lambda _event: None,
        clock=lambda: NOW,
        topics=(InterestTopic(name="Tennis"),),
    )


async def _no_run(_calls: Any) -> list[Any]:
    raise AssertionError("a local news tool must not run a search")


def _no_defer(key: str, work: Callable[[], Awaitable[object]], *, cancellable: bool) -> str:
    raise AssertionError("news_read must not ask for a read")


async def test_news_read_answers_the_cache_as_it_is(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    cached = {"updated_at": NOW.isoformat(), "topics": []}
    service = _service(conn)
    monkeypatch.setattr(service, "panel_data", lambda _topic=None: cached)
    handlers = news_handlers(service, _no_defer)

    assert await handlers["news_read"]({}) == cached
    assert await handlers["news_read"]({"topic": "Tennis"}) == cached


async def test_news_never_read_starts_the_search_without_being_asked(
    conn: sqlite3.Connection,
) -> None:
    asked: list[tuple[str, bool]] = []

    def defer(key: str, work: Callable[[], Awaitable[object]], *, cancellable: bool) -> str:
        asked.append((key, cancellable))
        return "started"

    handlers = news_handlers(_service(conn), defer)

    answer = await handlers["news_read"]({"topic": "Tennis"})

    assert asked == [("news_refresh", True)]
    assert answer == {"updated_at": None, "topics": [], "text": "started"}


async def test_news_read_rejects_a_topic_that_is_not_text(conn: sqlite3.Connection) -> None:
    handlers = news_handlers(_service(conn), _no_defer)

    with pytest.raises(ValueError):
        await handlers["news_read"]({"topic": 7})


async def test_news_refresh_asks_the_order_to_wait_and_runs_nothing_now(
    conn: sqlite3.Connection,
) -> None:
    asked: list[tuple[str, bool]] = []

    def defer(key: str, work: Callable[[], Awaitable[object]], *, cancellable: bool) -> str:
        asked.append((key, cancellable))
        return "started"

    handlers = news_handlers(_service(conn), defer)

    answer = await handlers["news_refresh"]({})

    assert asked == [("news_refresh", True)]
    assert answer == {"text": "started"}
