"""An order that asks for fresh news waits for them (D-118): the real server (``create_app``) with
FakeBrain and an empty news cache. ``POST /command`` with "What's in the news?" runs the first turn,
which asks for ``news_refresh``; the Refresh runs after that turn; a second turn answers from the
cache. The text of the first turn after the request is not published, and there is one ``done``.
Marked ``integration``; no connector and no Agent SDK.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_actions import write_cassette
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.events.bus import Subscription
from jarvis.events.schema import DoneEvent, Event, PanelEvent, StatusEvent, TextEvent, ToolEvent
from jarvis.settings import Settings
from jarvis.tools.names import LOCAL_PREFIX, WEB_SEARCH

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "news"
ORDER = "What's in the news?"
TOPICS_YAML = """\
topics:
  - name: "Tennis"
    query: "tennis Grand Slam"
    max_headlines: 3
"""


def _fixture() -> Any:
    return json.loads((FIXTURES / "web_search_tennis.json").read_text(encoding="utf-8"))


def _setup(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    (settings.config_dir / "staging" / "intereses-noticias.yaml").write_text(
        TOPICS_YAML, encoding="utf-8"
    )
    write_cassette(
        settings.cassette_dir,
        "news.yaml",
        {
            "match": "news batch",
            "steps": [{"tool": {"name": WEB_SEARCH, "response": _fixture()}}],
        },
    )
    # The first turn: a text before the read (shown), the read itself, and a text after it (hidden).
    write_cassette(
        settings.cassette_dir,
        "order.yaml",
        {
            "match": ORDER,
            "steps": [
                {"text": "Checking the news. "},
                {"tool": {"name": LOCAL_PREFIX + "news_refresh", "input": {}}},
                {"text": "Let me see what came back. "},
            ],
        },
    )
    # The second turn, which the queue opens with a fixed internal text (D-118).
    write_cassette(
        settings.cassette_dir,
        "answer.yaml",
        {
            "match": {"regex": "reads of this order have ended"},
            "steps": [
                {"tool": {"name": LOCAL_PREFIX + "news_read", "input": {}}},
                {"text": "Tennis: placeholder headline"},
            ],
        },
    )
    return settings


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(_setup(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _services(app: FastAPI) -> Services:
    services: Services = app.state.services
    return services


async def _until_idle(subscription: Subscription) -> list[Event]:
    events: list[Event] = []
    while True:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=10)
        assert event is not None, "the bus dropped this subscriber"
        events.append(event)
        if isinstance(event, StatusEvent) and event.payload.state == "idle":
            return events


async def test_news_order_waits_for_the_refresh_and_answers_with_it(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()

    accepted = await client.post(
        "/command", headers={AUTH_HEADER: _services(app).token}, json={"text": ORDER}
    )
    events = await _until_idle(subscription)
    _services(app).bus.unsubscribe(subscription)

    assert accepted.status_code == 202
    command_id = accepted.json()["command_id"]
    order_events = [event for event in events if event.command_id == command_id]
    assert [event.payload.state for event in order_events if isinstance(event, StatusEvent)] == [
        "queued",
        "thinking",
        "acting",
        "acting",
        "thinking",
        "acting",
    ]
    # The idle status closes the queue; it names no order.
    assert isinstance(events[-1], StatusEvent)
    assert (events[-1].payload.state, events[-1].command_id) == ("idle", None)
    # Only the text before the read and the text of the second turn reach the transcript.
    texts = [event.payload.delta for event in order_events if isinstance(event, TextEvent)]
    # The second turn's text is spaced from the text the first turn showed (no run-together turns).
    assert texts == ["Checking the news. ", " Tennis: placeholder headline"]
    assert [event.payload.name for event in order_events if isinstance(event, ToolEvent)] == [
        LOCAL_PREFIX + "news_refresh",
        LOCAL_PREFIX + "news_read",
    ]
    assert len([event for event in order_events if isinstance(event, DoneEvent)]) == 1
    # The panel updates with the Refresh, before the answer that reads it.
    panels = [
        event for event in events if isinstance(event, PanelEvent) and event.payload.panel == "news"
    ]
    assert len(panels) == 1
    assert [topic["name"] for topic in panels[0].payload.data["topics"]] == ["Tennis"]
