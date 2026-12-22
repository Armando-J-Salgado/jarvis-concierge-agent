"""A meeting with guests, end to end, in staging with FakeBrain (D-052, plan § 5 step 7).

The order becomes a proposal and creates nothing. Accepting it creates the event (exact batch,
through the filter), the Dates panel shows it at once, and undoing it removes it again. A second
proposal that is rejected runs nothing. The connector is scripted from the fixtures; marked
``integration``.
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
from jarvis.events.schema import ActionEvent, Event, PanelEvent
from jarvis.settings import Settings
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    CALENDAR_LIST_CALENDARS,
    CALENDAR_LIST_EVENTS,
    EVENT_PROPOSE,
)

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "calendar"
JARVIS = "jarvis-test@group.calendar.google.com"
PROPOSE_ORDER = "schedule a meeting tomorrow at 10 with ana@example.com"
REJECT_ORDER = "schedule a meeting tomorrow at 11 with luis@example.com"
PING_ORDER = "estado"
TIMEOUT = 5.0


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _tomorrow() -> str:
    return (datetime.now(timezone(timedelta(hours=-6))).date() + timedelta(days=1)).isoformat()


def _created() -> dict[str, Any]:
    """The event the accepted create answers: tomorrow 10:00 in El Salvador, inside the window."""
    day = _tomorrow()
    created: dict[str, Any] = _json("create_event.json")
    created["start"] = {"dateTime": f"{day}T16:00:00Z", "timeZone": "America/El_Salvador"}
    created["end"] = {"dateTime": f"{day}T16:30:00Z", "timeZone": "America/El_Salvador"}
    return created


def _proposal_input(start_hour: int, guest: str) -> dict[str, Any]:
    day = _tomorrow()
    return {
        "calendarId": JARVIS,
        "summary": "Team sync",
        "startTime": f"{day}T{start_hour:02d}:00:00-06:00",
        "endTime": f"{day}T{start_hour:02d}:30:00-06:00",
        "attendees": [{"email": guest}],
    }


def _setup(tmp_path: Path) -> Settings:
    settings = make_settings(tmp_path)
    profile = settings.config_dir / "staging"
    (profile / "sandbox.yaml").write_text(f'calendar_id: "{JARVIS}"\n', encoding="utf-8")
    responses: dict[str, Any] = {
        CALENDAR_LIST_CALENDARS: _json("list_calendars.json"),
        CALENDAR_LIST_EVENTS: _json("list_events_empty.json"),
        CALENDAR_CREATE_EVENT: _created(),
        CALENDAR_DELETE_EVENT: {"id": _created()["id"], "status": "cancelled"},
    }
    (settings.cassette_dir / "exact.yaml").write_text(
        "profile: staging\nresponses: " + json.dumps(responses) + "\n", encoding="utf-8"
    )
    for name, order, hour, guest in (
        ("propone.yaml", PROPOSE_ORDER, 10, "ana@example.com"),
        ("rechaza.yaml", REJECT_ORDER, 11, "luis@example.com"),
    ):
        write_cassette(
            settings.cassette_dir,
            name,
            {
                "match": order,
                "steps": [
                    {"tool": {"name": EVENT_PROPOSE, "input": _proposal_input(hour, guest)}},
                    {"text": "Propuesta lista."},
                ],
            },
        )
    write_cassette(
        settings.cassette_dir, "estado.yaml", {"match": PING_ORDER, "steps": [{"text": "ok"}]}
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


async def _until(subscription: Subscription, wanted: Any) -> Event:
    """The first event that ``wanted`` accepts (a predicate on the event)."""
    while True:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=TIMEOUT)
        if event is not None and wanted(event):
            return event


async def _until_all(subscription: Subscription, *wanted: Any) -> None:
    """Waits until every predicate has matched some event, in any order. The panel of a write can
    come before its action event, so one wait per event would miss it."""
    pending = list(wanted)
    while pending:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=TIMEOUT)
        if event is not None:
            pending = [predicate for predicate in pending if not predicate(event)]


def _is_action(status: str) -> Any:
    return lambda event: isinstance(event, ActionEvent) and event.payload.status == status


def _is_panel_with(event_id: str, present: bool) -> Any:
    def wanted(event: Event) -> bool:
        if not isinstance(event, PanelEvent) or event.payload.panel != "dates":
            return False
        found = any(item["id"] == event_id for item in event.payload.data.get("events", []))
        return found is present

    return wanted


async def _settled(app: FastAPI, client: httpx.AsyncClient, subscription: Subscription) -> None:
    """Waits until the queue has run every order sent before this call (a ping ends last)."""
    await client.post("/command", json={"text": PING_ORDER}, headers=_auth(app))
    await _until(subscription, lambda e: getattr(e, "type", None) == "done")


async def test_a_meeting_with_guests_is_proposed_accepted_undone_and_rejected(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()
    created_id = _created()["id"]
    await client.post("/dates/refresh", headers=_auth(app))
    await _until(subscription, _is_panel_with(created_id, False))

    await client.post("/command", json={"text": PROPOSE_ORDER}, headers=_auth(app))
    proposal = await _until(subscription, _is_action("pending"))
    assert isinstance(proposal, ActionEvent)
    action_id = proposal.payload.action_id
    assert proposal.payload.description.startswith("Create Team sync with 1 guest,")
    assert "ana@" not in proposal.payload.description
    await _settled(app, client, subscription)
    done_before_accept = await client.get("/actions?status=done", headers=_auth(app))
    assert done_before_accept.json() == []

    await client.post(f"/actions/{action_id}/accept", headers=_auth(app))
    await _until_all(subscription, _is_action("accepted"), _is_panel_with(created_id, True))

    await client.post(f"/actions/{action_id}/undo", headers=_auth(app))
    await _until_all(subscription, _is_action("undone"), _is_panel_with(created_id, False))

    await client.post("/command", json={"text": REJECT_ORDER}, headers=_auth(app))
    second = await _until(subscription, _is_action("pending"))
    assert isinstance(second, ActionEvent)
    await client.post(f"/actions/{second.payload.action_id}/reject", headers=_auth(app))
    await _until(subscription, _is_action("rejected"))
    await _settled(app, client, subscription)
    _services(app).bus.unsubscribe(subscription)

    statuses = {
        record["id"]: record["status"]
        for record in (await client.get("/actions", headers=_auth(app))).json()
    }
    assert statuses[action_id] == "undone"
    assert statuses[second.payload.action_id] == "rejected"
