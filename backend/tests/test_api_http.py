"""HTTP routes with httpx over ASGITransport: token, Host, Origin, validation, queue, reads."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_actions import SENTINEL
from support_api import AUTH_HEADER, BASE_URL, GatedBrain, make_settings

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.events.bus import Subscription
from jarvis.events.schema import Event
from jarvis.tools.model import ToolCall
from jarvis.tools.names import GMAIL_PREFIX

LABEL = GMAIL_PREFIX + "label_message"


def _services(app: FastAPI) -> Services:
    services: Services = app.state.services
    return services


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    """The app with its lifespan running (ASGITransport does not run it by itself)."""
    app = create_app(make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


async def _next_event(subscription: Subscription, kind: str) -> Event:
    """Wait for the next event of ``kind`` (a timeout, not a sleep, bounds the wait)."""
    while True:
        event = await asyncio.wait_for(subscription.queue.get(), timeout=2)
        assert event is not None
        if event.type == kind:
            return event


async def test_health_answers_without_a_token(running: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = running

    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"profile": "staging", "brain": "fake", "version": "0.0.1"}


async def test_health_refuses_a_foreign_host(running: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = running

    response = await client.get("/health", headers={"host": "evil.example"})

    assert response.status_code == 400


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/quota"),
        ("GET", "/actions"),
        ("POST", "/session/reset"),
        ("POST", "/command"),
    ],
)
async def test_protected_routes_need_the_token(
    running: tuple[FastAPI, httpx.AsyncClient], method: str, path: str
) -> None:
    _, client = running

    missing = await client.request(method, path, json={"text": "hola"})
    wrong = await client.request(
        method, path, json={"text": "hola"}, headers={AUTH_HEADER: "not-the-token"}
    )

    assert missing.status_code == 401
    assert wrong.status_code == 401


async def test_foreign_origin_is_refused_with_403(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    _, client = running

    response = await client.get("/health", headers={"origin": "https://evil.example"})

    assert response.status_code == 403


async def test_allowed_origin_passes(running: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = running

    response = await client.get("/health", headers={"origin": "http://localhost:5173"})

    assert response.status_code == 200


async def test_command_is_accepted_with_202_and_position(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.post("/command", json={"text": "hola"}, headers=_auth(app))

    assert response.status_code == 202
    body = response.json()
    assert set(body) == {"command_id", "position"}
    assert body["position"] == 1


@pytest.mark.parametrize(
    "body",
    [
        {"text": SENTINEL, "extra": True},
        {"text": ""},
        {"text": "x" * 3990 + SENTINEL},
        {"other": SENTINEL},
        {},
    ],
    ids=["extra-field", "empty", "too-long", "wrong-field", "missing"],
)
async def test_invalid_command_body_is_rejected_without_echoing_it(
    running: tuple[FastAPI, httpx.AsyncClient], body: dict[str, Any]
) -> None:
    app, client = running

    response = await client.post("/command", json=body, headers=_auth(app))

    assert response.status_code == 422
    assert SENTINEL not in response.text


async def test_command_of_4000_characters_is_accepted(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.post("/command", json={"text": "x" * 4000}, headers=_auth(app))

    assert response.status_code == 202


async def test_full_queue_answers_429(tmp_path: Path) -> None:
    brain = GatedBrain()
    settings = make_settings(tmp_path, queue_max=1)
    app = create_app(settings, brain_factory=lambda _filter, _prov, _exec: brain)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            subscription = _services(app).bus.subscribe()
            first = await client.post("/command", json={"text": "uno"}, headers=_auth(app))
            await _next_event(subscription, "status")  # queued: "uno" is taken by the worker
            await _next_event(subscription, "status")  # thinking: "uno" is running now
            second = await client.post("/command", json={"text": "dos"}, headers=_auth(app))
            third = await client.post("/command", json={"text": "tres"}, headers=_auth(app))
            brain.gate.set()

    assert first.status_code == 202
    assert second.status_code == 202
    assert third.status_code == 429
    assert third.json() == {"detail": "the command queue is full"}


async def test_quota_is_unknown_before_any_quota(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.get("/quota", headers=_auth(app))

    assert response.json() == {"status": "unknown"}


async def test_quota_after_an_order_is_the_last_quota(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()

    await client.post("/command", json={"text": "cuota"}, headers=_auth(app))
    await _next_event(subscription, "quota")
    response = await client.get("/quota", headers=_auth(app))

    assert response.json() == {
        "five_hour_pct": 16.0,
        "seven_day_pct": 4.0,
        "five_hour_resets_at": 1797221400,
        "seven_day_resets_at": 1797642000,
    }


async def test_actions_lists_proposals_without_the_call(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    services = _services(app)
    services.registry.propose(
        ToolCall(name=LABEL, input={"messageId": SENTINEL, "labelId": "l1"}),
        "Added a label to a message",
    )

    listed = await client.get("/actions", headers=_auth(app))
    pending = await client.get("/actions", params={"status": "pending"}, headers=_auth(app))
    done = await client.get("/actions", params={"status": "done"}, headers=_auth(app))

    assert listed.status_code == 200
    assert [item["status"] for item in listed.json()] == ["pending"]
    assert pending.json()[0]["undoable"] is False
    assert pending.json()[0]["expires_at"] is not None
    assert done.json() == []
    assert SENTINEL not in listed.text
    assert "call_json" not in listed.text
    assert "inverse_json" not in listed.text


async def test_actions_rejects_an_unknown_status(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.get("/actions", params={"status": "vanished"}, headers=_auth(app))

    assert response.status_code == 422


async def test_undo_accept_reject_and_reset_answer_202_through_the_queue(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    undo = await client.post("/actions/7/undo", headers=_auth(app))
    accept = await client.post("/actions/7/accept", headers=_auth(app))
    reject = await client.post("/actions/7/reject", headers=_auth(app))
    reset = await client.post("/session/reset", headers=_auth(app))

    assert [r.status_code for r in (undo, accept, reject, reset)] == [202, 202, 202, 202]
    assert undo.json()["position"] == 1
