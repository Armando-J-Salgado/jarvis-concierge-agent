"""Calendar end to end, in staging, with FakeBrain (phase 3, § 5 step 9; D-068, D-071).

Refresh, create, panel, edit, panel, undo the edit, panel, undo the creation, panel. Every edit
and undo goes through the real filter and the exact batch; the connector is scripted from the
fixtures, and nothing reaches a connector. Marked ``integration``.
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
    CALENDAR_UPDATE_EVENT,
)

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "calendar"
PRINCIPAL = "principal@example.com"
JARVIS = "jarvis-test@group.calendar.google.com"
CREATE_ORDER = "crea evento flujo"
EDIT_ORDER = "mueve evento flujo"
MOVED_NAME = "Moved Creado placeholder to 11:00"


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _tomorrow() -> str:
    return (datetime.now(timezone(timedelta(hours=-6))).date() + timedelta(days=1)).isoformat()


def _created() -> dict[str, Any]:
    """The event the create answers: tomorrow 10:00 in El Salvador (16:00 UTC), in the window."""
    day = _tomorrow()
    created: dict[str, Any] = _json("create_event.json")
    created["start"] = {"dateTime": f"{day}T16:00:00Z", "timeZone": "America/El_Salvador"}
    created["end"] = {"dateTime": f"{day}T16:30:00Z", "timeZone": "America/El_Salvador"}
    return created


def _moved() -> dict[str, Any]:
    """The event the edit answers: the same event at 11:00 (17:00 UTC), same length."""
    day = _tomorrow()
    moved = _created()
    moved["start"] = {"dateTime": f"{day}T17:00:00Z", "timeZone": "America/El_Salvador"}
    moved["end"] = {"dateTime": f"{day}T17:30:00Z", "timeZone": "America/El_Salvador"}
    return moved


def _setup(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    profile = settings.config_dir / "staging"
    (profile / "sandbox.yaml").write_text(f'calendar_id: "{JARVIS}"\n', encoding="utf-8")
    created_id = _created()["id"]
    responses: dict[str, Any] = {
        CALENDAR_LIST_CALENDARS: _json("list_calendars.json"),
        CALENDAR_LIST_EVENTS: _json("list_events_empty.json"),
        # The undo of the edit restores the start and the end: the answer is the original event.
        CALENDAR_UPDATE_EVENT: _created(),
        CALENDAR_DELETE_EVENT: {"id": created_id, "status": "cancelled"},
    }
    # JSON is YAML, so the fallback answers are written as one flow mapping.
    (settings.cassette_dir / "exact.yaml").write_text(
        "profile: staging\nresponses: " + json.dumps(responses) + "\n", encoding="utf-8"
    )
    write_cassette(
        settings.cassette_dir,
        "crear.yaml",
        {
            "match": CREATE_ORDER,
            "steps": [
                {
                    "tool": {
                        "name": CALENDAR_CREATE_EVENT,
                        "input": {"calendarId": JARVIS, "summary": "Prueba"},
                        "response": _created(),
                    }
                },
                {"text": "Creado."},
            ],
        },
    )
    day = _tomorrow()
    write_cassette(
        settings.cassette_dir,
        "mover.yaml",
        {
            "match": EDIT_ORDER,
            "steps": [
                {
                    "tool": {
                        "name": CALENDAR_UPDATE_EVENT,
                        "input": {
                            "calendarId": JARVIS,
                            "eventId": created_id,
                            "startTime": f"{day}T11:00:00-06:00",
                            "endTime": f"{day}T11:30:00-06:00",
                        },
                        "response": _moved(),
                    }
                },
                {"text": "Movido."},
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


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


async def _panel(subscription: Subscription, *, until: Any) -> dict[str, Any]:
    while True:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=3)
        if isinstance(event, PanelEvent) and event.payload.panel == "dates":
            data = dict(event.payload.data)
            if until(data):
                return data


def _event(panel: dict[str, Any], event_id: str) -> dict[str, Any] | None:
    return next((e for e in panel["events"] if e["id"] == event_id), None)


def _required(panel: dict[str, Any], event_id: str) -> dict[str, Any]:
    event = _event(panel, event_id)
    assert event is not None, f"the panel has no event {event_id}"
    return event


async def _action_id(client: httpx.AsyncClient, app: FastAPI, description: str) -> int:
    actions = (await client.get("/actions?status=done", headers=_auth(app))).json()
    return int(next(a["id"] for a in actions if a["description"] == description))


async def test_refresh_create_edit_and_both_undos_keep_the_panel_in_step(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()
    created_id = _created()["id"]
    day = _tomorrow()

    await client.post("/dates/refresh", headers=_auth(app))
    await _panel(subscription, until=lambda data: "updated_at" in data and data["updated_at"])

    await client.post("/command", json={"text": CREATE_ORDER}, headers=_auth(app))
    created = await _panel(subscription, until=lambda data: _event(data, created_id) is not None)

    await client.post("/command", json={"text": EDIT_ORDER}, headers=_auth(app))
    edited = await _panel(
        subscription,
        until=lambda data: (_event(data, created_id) or {}).get("start") == f"{day}T11:00:00-06:00",
    )

    edit_undo = await _action_id(client, app, MOVED_NAME)
    undo_edit = await client.post(f"/actions/{edit_undo}/undo", headers=_auth(app))
    restored = await _panel(
        subscription,
        until=lambda data: (_event(data, created_id) or {}).get("start") == f"{day}T10:00:00-06:00",
    )

    create_undo = await _action_id(client, app, "Created a calendar event")
    undo_create = await client.post(f"/actions/{create_undo}/undo", headers=_auth(app))
    removed = await _panel(subscription, until=lambda data: _event(data, created_id) is None)
    _services(app).bus.unsubscribe(subscription)

    assert _required(created, created_id)["calendar_id"] == JARVIS
    assert _required(edited, created_id)["title"] == "Creado placeholder"
    assert _required(edited, created_id)["start"] == f"{day}T11:00:00-06:00"
    assert undo_edit.status_code == 202
    assert _required(restored, created_id)["start"] == f"{day}T10:00:00-06:00"
    assert _required(restored, created_id)["end"] == f"{day}T10:30:00-06:00"
    assert undo_create.status_code == 202
    assert _event(removed, created_id) is None
