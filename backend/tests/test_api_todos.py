"""TO-DO routes, the queue wiring and the production read-only rule (plan § 6, § 7, D-028).

The app runs its lifespan with a brain that answers the exact batches from scripted Notion rows.
No connector and no Agent SDK are involved.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_api import AUTH_HEADER, BASE_URL, make_settings
from support_todos import (
    SOURCES_YAML,
    ScriptedExact,
    notion_script,
    todo_id,
    todo_row,
)

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.brain.base import BrainEvent, BrainRequest, Done, ExactResult
from jarvis.events.bus import Subscription
from jarvis.events.schema import Event, PanelEvent
from jarvis.settings import Settings
from jarvis.tools.model import ToolCall


@dataclass
class NotionBrain:
    """A brain whose exact batches are answered by the scripted Notion rows. Orders are empty."""

    exact: ScriptedExact

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        yield Done(session_id=None)

    async def run_exact(self, calls: list[ToolCall], *, timeout: float = 60.0) -> list[ExactResult]:
        return await self.exact(calls)

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""


def _settings(tmp_path: Path, env: str = "staging") -> Settings:
    settings = make_settings(tmp_path)
    profile_dir = settings.config_dir / env
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "fuentes-notion.yaml").write_text(SOURCES_YAML, encoding="utf-8")
    return settings.model_copy(update={"env": env})


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    """Staging app with the TO-DO sources; the brain answers from ``notion_script``."""
    app = _app(_settings(tmp_path), notion_script([todo_row(1, "Llamar", "In progress")]))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _app(settings: Settings, respond: Any) -> FastAPI:
    exact = ScriptedExact(respond)
    return create_app(settings, brain_factory=lambda _f, _p, _e: NotionBrain(exact))


def _services(app: FastAPI) -> Services:
    services: Services = app.state.services
    return services


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


async def _refresh_and_wait(client: httpx.AsyncClient, app: FastAPI) -> None:
    """Subscribes before the order, so the panel of the read cannot be missed."""
    subscription = _services(app).bus.subscribe()
    try:
        await client.post("/todos/refresh", headers=_auth(app))
        await _next_panel(subscription, until=lambda data: bool(data["today"]))
    finally:
        _services(app).bus.unsubscribe(subscription)


async def _next_panel(subscription: Subscription, *, until: Any) -> dict[str, Any]:
    """Waits for a panel event whose data satisfies ``until`` (a timeout bounds the wait)."""
    while True:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=2)
        if isinstance(event, PanelEvent) and until(dict(event.payload.data)):
            return dict(event.payload.data)


async def test_get_todos_requires_the_token(running: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = running

    response = await client.get("/todos")

    assert response.status_code == 401


async def test_get_todos_answers_the_panel_shape_from_the_cache(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.get("/todos", headers=_auth(app))

    assert response.status_code == 200
    body = response.json()
    assert body == {
        "today": [],
        "tomorrow": [],
        "updated_at": None,
        "pending_sync": 0,
        "stale": False,
        "sources_configured": True,
    }


async def test_refresh_runs_in_the_queue_and_fills_the_panel(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()

    response = await client.post("/todos/refresh", headers=_auth(app))
    panel = await _next_panel(subscription, until=lambda data: bool(data["today"]))
    _services(app).bus.unsubscribe(subscription)

    assert response.status_code == 202
    assert panel["today"][0]["name"] == "Llamar"
    body = (await client.get("/todos", headers=_auth(app))).json()
    assert [item["name"] for item in body["today"]] == ["Llamar"]


async def test_status_route_queues_the_change_and_answers_the_todo(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    await _refresh_and_wait(client, app)

    response = await client.post(
        f"/todos/{todo_id(1)}/status", json={"status": "finished"}, headers=_auth(app)
    )

    assert response.status_code == 200
    assert response.json()["status"] == "finished"
    assert (await client.get("/todos", headers=_auth(app))).json()["pending_sync"] == 1


async def test_status_route_refuses_unknown_todo_and_bad_status(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    await _refresh_and_wait(client, app)

    unknown = await client.post(
        f"/todos/{todo_id(99)}/status", json={"status": "finished"}, headers=_auth(app)
    )
    bad = await client.post(
        f"/todos/{todo_id(1)}/status", json={"status": "archived"}, headers=_auth(app)
    )

    assert unknown.status_code == 404
    assert bad.status_code == 422


async def test_sync_route_uploads_the_queue_and_empties_pending(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    await _refresh_and_wait(client, app)
    await client.post(
        f"/todos/{todo_id(1)}/status", json={"status": "finished"}, headers=_auth(app)
    )
    subscription = _services(app).bus.subscribe()

    response = await client.post("/todos/sync", headers=_auth(app))
    panel = await _next_panel(subscription, until=lambda data: data["pending_sync"] == 0)

    assert response.status_code == 202
    assert panel["pending_sync"] == 0
    _services(app).bus.unsubscribe(subscription)


async def test_production_without_release_refuses_writes_with_a_fixed_code(
    tmp_path: Path,
) -> None:
    app = _app(_settings(tmp_path, env="production"), notion_script([todo_row(1, "Llamar")]))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            status = await client.post(
                f"/todos/{todo_id(1)}/status", json={"status": "finished"}, headers=_auth(app)
            )
            sync = await client.post("/todos/sync", headers=_auth(app))
            refresh = await client.post("/todos/refresh", headers=_auth(app))
            read = await client.get("/todos", headers=_auth(app))

    assert status.status_code == 403
    assert sync.status_code == 403
    expected = {
        "code": "todos_writes_blocked",
        "reason": "todos_notion is not released for production (D-028)",
    }
    assert status.json() == {"detail": expected}
    assert sync.json() == {"detail": expected}
    assert refresh.status_code == 202
    assert read.status_code == 200
    assert read.json()["pending_sync"] == 0
