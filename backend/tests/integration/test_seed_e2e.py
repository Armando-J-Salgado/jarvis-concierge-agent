"""The e2e data folder drives the real server (phase 3, § 7 step 5): Dates, the chat order that
creates a Meet event, its undo, and the News refresh. FakeBrain only; the folder comes from
``tests/seed_e2e.py``, the same one ``tools/qa-analysis/run-e2e.ps1`` uses. Marked ``integration``.
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi import FastAPI
from seed_e2e import CREATE_ORDER, CREATED_TITLE, SEEDED_MEET, ZONE, seed
from support_api import AUTH_HEADER, BASE_URL

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.events.bus import Subscription
from jarvis.events.schema import Event, PanelEvent

pytestmark = pytest.mark.integration


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(seed(tmp_path / "e2e"))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _services(app: FastAPI) -> Services:
    services: Services = app.state.services
    return services


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


async def _panel(subscription: Subscription, name: str, *, until: Any) -> dict[str, Any]:
    while True:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=5)
        if isinstance(event, PanelEvent) and event.payload.panel == name:
            data = dict(event.payload.data)
            if until(data):
                return data


def _tomorrow() -> date:
    return datetime.now(ZoneInfo(ZONE)).date() + timedelta(days=1)


def _has_event(data: dict[str, Any], title: str) -> bool:
    return any(e["title"] == title for e in data["events"])


async def test_seeded_folder_refreshes_dates_creates_undoes_and_reads_news(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()

    await client.post("/dates/refresh", headers=_auth(app))
    dates = await _panel(subscription, "dates", until=lambda d: bool(d["updated_at"]))
    titles = {e["title"] for e in dates["events"]}
    assert {"Revision de presupuesto", "Dia libre placeholder", "Bloque de prueba"} <= titles
    review = next(e for e in dates["events"] if e["title"] == "Revision de presupuesto")
    assert review["meet_url"] == SEEDED_MEET
    # The seeded events and the order are for tomorrow, in the zone of the principal calendar.
    assert review["start"].startswith(_tomorrow().isoformat())

    await client.post("/command", json={"text": CREATE_ORDER}, headers=_auth(app))
    created = await _panel(subscription, "dates", until=lambda d: _has_event(d, CREATED_TITLE))
    meeting = next(e for e in created["events"] if e["title"] == CREATED_TITLE)
    assert meeting["meet_url"] == "https://meet.google.com/ddd-eeee-fff"
    assert meeting["calendar_id"] == "jarvis-test@group.calendar.google.com"
    assert meeting["start"].startswith(_tomorrow().isoformat())

    actions = (await client.get("/actions?status=done", headers=_auth(app))).json()
    action_id = next(a["id"] for a in actions if a["description"] == "Created a calendar event")
    undo = await client.post(f"/actions/{action_id}/undo", headers=_auth(app))
    removed = await _panel(subscription, "dates", until=lambda d: not _has_event(d, CREATED_TITLE))
    _services(app).bus.unsubscribe(subscription)

    assert undo.status_code == 202
    assert not _has_event(removed, CREATED_TITLE)


async def test_seeded_folder_reads_each_news_topic(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()

    await client.post("/news/refresh", headers=_auth(app))
    panel = await _panel(subscription, "news", until=lambda d: bool(d["updated_at"]))
    _services(app).bus.unsubscribe(subscription)

    assert [topic["name"] for topic in panel["topics"]] == ["Tennis", "Technology"]
    assert all(topic["error"] is None for topic in panel["topics"])
    assert panel["topics"][1]["headlines"][0]["source"] == "example.com"
