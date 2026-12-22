"""Dates end to end (phase 3, § 5): the real server (``create_app``) with FakeBrain.

Refresh reads the calendars through exact batches (fixtures of ``fixtures/calendar``). A create
adds its event to the cache at once, and its undo removes it; each change publishes a ``dates``
panel on the bus. The exclusion of ``calendario.yaml`` applies by exact name. Marked
``integration``; no connector and no Agent SDK.
"""

import asyncio
import json
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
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
from jarvis.events.schema import Event, PanelEvent
from jarvis.settings import Settings
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    CALENDAR_LIST_CALENDARS,
    CALENDAR_LIST_EVENTS,
)

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "calendar"
PRINCIPAL = "principal@example.com"
JARVIS = "jarvis-test@group.calendar.google.com"
HOLIDAY_NAME = "Festivos en El Salvador"
SECOND_PAGE = "page-2-placeholder"
CHAT_MATCH = "crea evento dates"
EXCLUDED_CALENDARS_YAML = f'exclude:\n  - "{HOLIDAY_NAME}"\n'


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _created_event() -> dict[str, Any]:
    """The event the write answers: tomorrow at 10:00 in El Salvador, so it is inside the window."""
    tomorrow = (datetime.now(timezone(timedelta(hours=-6))).date() + timedelta(days=1)).isoformat()
    created: dict[str, Any] = _json("create_event.json")
    created["start"] = {"dateTime": f"{tomorrow}T16:00:00Z", "timeZone": "America/El_Salvador"}
    created["end"] = {"dateTime": f"{tomorrow}T16:30:00Z", "timeZone": "America/El_Salvador"}
    return created


def _setup(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    profile = settings.config_dir / "staging"
    (profile / "sandbox.yaml").write_text(f'calendar_id: "{JARVIS}"\n', encoding="utf-8")
    (profile / "calendario.yaml").write_text(EXCLUDED_CALENDARS_YAML, encoding="utf-8")
    _write_cassettes(settings.cassette_dir)
    return settings


def _write_cassettes(directory: Path) -> None:
    created = _created_event()
    responses: dict[str, Any] = {
        CALENDAR_LIST_CALENDARS: _json("list_calendars.json"),
        f"{CALENDAR_LIST_EVENTS}|{PRINCIPAL}": _json("list_events_page1.json"),
        f"{CALENDAR_LIST_EVENTS}|{PRINCIPAL}|{SECOND_PAGE}": _json("list_events_page2.json"),
        CALENDAR_LIST_EVENTS: _json("list_events_empty.json"),
        CALENDAR_DELETE_EVENT: {"id": created["id"], "status": "cancelled"},
    }
    # JSON is YAML, so the fallback answers are written as one flow mapping.
    (directory / "exact.yaml").write_text(
        "profile: staging\nresponses: " + json.dumps(responses) + "\n", encoding="utf-8"
    )
    write_cassette(
        directory,
        "agenda.yaml",
        {
            "match": CHAT_MATCH,
            "steps": [
                {
                    "tool": {
                        "name": CALENDAR_CREATE_EVENT,
                        "input": {"calendarId": JARVIS, "summary": "Prueba"},
                        "response": created,
                    }
                },
                {"text": "Creado."},
            ],
        },
    )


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


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


async def _panel(subscription: Subscription, *, until: Any) -> dict[str, Any]:
    while True:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=3)
        if isinstance(event, PanelEvent) and event.payload.panel == "dates":
            data = dict(event.payload.data)
            if until(data):
                return data


async def test_refresh_fills_the_panel_and_honours_the_exclusion(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()

    accepted = await client.post("/dates/refresh", headers=_auth(app))
    panel = await _panel(subscription, until=lambda data: bool(data["events"]))
    _services(app).bus.unsubscribe(subscription)

    assert accepted.status_code == 202
    assert [calendar["id"] for calendar in panel["calendars"]] == [PRINCIPAL, JARVIS]
    assert "Festivos" not in json.dumps(panel["calendars"])
    assert (await client.get("/dates", headers=_auth(app))).json() == panel


async def test_create_then_undo_update_the_panel_at_once(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()
    await client.post("/dates/refresh", headers=_auth(app))
    await _panel(subscription, until=lambda data: bool(data["events"]))
    created_id = _created_event()["id"]

    await client.post("/command", json={"text": CHAT_MATCH}, headers=_auth(app))
    added = await _panel(
        subscription, until=lambda data: any(e["id"] == created_id for e in data["events"])
    )
    actions = (await client.get("/actions?status=done", headers=_auth(app))).json()
    calendar_action = next(action for action in actions if action["capability"] == "calendar")
    undo = await client.post(f"/actions/{calendar_action['id']}/undo", headers=_auth(app))
    removed = await _panel(
        subscription, until=lambda data: not any(e["id"] == created_id for e in data["events"])
    )
    _services(app).bus.unsubscribe(subscription)

    assert undo.status_code == 202
    added_event = next(e for e in added["events"] if e["id"] == created_id)
    assert added_event["calendar_id"] == JARVIS
    tomorrow = _created_event()["start"]["dateTime"][:10]
    assert added_event["start"] == f"{tomorrow}T10:00:00-06:00"
    assert all(e["id"] != created_id for e in removed["events"])
