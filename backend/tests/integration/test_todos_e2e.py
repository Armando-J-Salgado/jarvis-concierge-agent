"""TO-DOs end to end (plan § 6): the real server (``create_app``) with FakeBrain.

Every test runs in both profiles: staging (sandbox) and production with todos_notion released
(D-064). Marked ``integration``. The exact batches and the chat order replay cassettes written into
``tmp_path`` from the same call builders the backend uses (``jarvis.todos.calls``), so their inputs
are the real ones. The sandbox bases are observed beforehand in the store, as a fetch would do.
No connector and no Agent SDK.
"""

import asyncio
from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_actions import write_cassette
from support_api import AUTH_HEADER, BASE_URL, make_settings
from support_todos import (
    PROJECT_DB,
    PROJECT_DS,
    SOURCES_YAML,
    TODO_DB,
    TODO_DS,
    project_row,
    query_response,
    sources,
    todo_id,
    todo_row,
)

from jarvis.api.app import DB_FILE_NAME, create_app
from jarvis.api.state import Services
from jarvis.events.bus import Subscription
from jarvis.events.schema import Event, PanelEvent
from jarvis.settings import Settings
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import (
    ActionsRepository,
    ObservedResourcesRepository,
    ProductionObservedResourcesRepository,
    QueueRepository,
)
from jarvis.todos.calls import projects_query, todos_query, update_call
from jarvis.todos.model import Original, QueuedChange, change_to_json

pytestmark = pytest.mark.integration

TODAY_ISO = datetime.now().astimezone().date().isoformat()
ROWS = [
    todo_row(1, "Llamar", "In progress"),
    todo_row(2, "Pagar", "Pending", end=TODAY_ISO),
]
PAGES_OF_THE_BATCH = (ROWS, [project_row()])


RELEASED_TODOS_YAML = """
capabilities:
  todos_notion:
    released: true
    date: 2026-12-19
    decision: "D-064"
"""


def _setup(tmp_path: Path, env: str = "staging") -> Settings:
    settings = make_settings(tmp_path)
    if env == "production":
        settings = settings.model_copy(update={"env": "production"})
    profile_dir = settings.config_dir / env
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "fuentes-notion.yaml").write_text(SOURCES_YAML, encoding="utf-8")
    if env == "production":
        (profile_dir / "liberaciones.yaml").write_text(RELEASED_TODOS_YAML, encoding="utf-8")
    conn = connect(settings.data_dir / DB_FILE_NAME)
    migrate(conn)
    # Each profile observes its bases in its own store (D-043, D-064).
    observed: ObservedResourcesRepository | ProductionObservedResourcesRepository = (
        ObservedResourcesRepository(conn)
        if env == "staging"
        else ProductionObservedResourcesRepository(conn)
    )
    for resource in (TODO_DB, TODO_DS, PROJECT_DB, PROJECT_DS, todo_id(1), todo_id(2)):
        observed.add("notion", resource, "notion-fetch")
    conn.close()
    _write_cassettes(settings.cassette_dir, env)
    return settings


def _write_cassettes(directory: Path, profile: str) -> None:
    """One exact-batch turn that answers every call the backend dictates, and a chat order."""
    cfg = sources()
    assert cfg.todos is not None and cfg.projects is not None
    batch_steps: list[dict[str, Any]] = [
        _step(todos_query(cfg.todos, None), query_response(ROWS)),
        _step(projects_query(cfg.projects, None), query_response(PAGES_OF_THE_BATCH[1])),
    ]
    finish = {
        "Status": "Finished",
        "date:End (actual):start": TODAY_ISO,
        "date:End (actual):is_datetime": 0,
    }
    batch_steps.append(_step(update_call(todo_id(2), finish), {"page_id": todo_id(2)}))
    write_cassette(
        directory,
        "batch.yaml",
        {"match": "exact batch", "profile": profile, "steps": batch_steps},
    )
    chat_step = _step(update_call(todo_id(1), {"Status": "In progress"}), {"page_id": todo_id(1)})
    write_cassette(
        directory,
        "marca.yaml",
        {"match": "marca", "profile": profile, "steps": [chat_step, {"text": "Marcada."}]},
    )


def _step(call: Any, response: Any) -> dict[str, Any]:
    return {"tool": {"name": call.name, "input": dict(call.input), "response": response}}


@pytest.fixture(params=["staging", "production"])
async def running(
    request: pytest.FixtureRequest, tmp_path: Path
) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(_setup(tmp_path, str(request.param)))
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
        # The TO-DOs Refresh also schedules the mail triage (plan phase 4): its panel is skipped.
        if (
            isinstance(event, PanelEvent)
            and event.payload.panel == "todos"
            and until(dict(event.payload.data))
        ):
            return dict(event.payload.data)


async def test_refresh_mark_sync_and_the_done_action_with_its_inverse(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()

    await client.post("/todos/refresh", headers=_auth(app))
    panel = await _panel(subscription, until=lambda data: bool(data["today"]))
    assert [item["name"] for item in panel["today"]] == ["Pagar", "Llamar"]

    marked = await client.post(
        f"/todos/{todo_id(2)}/status", json={"status": "finished"}, headers=_auth(app)
    )
    assert marked.status_code == 200
    assert (await client.get("/todos", headers=_auth(app))).json()["pending_sync"] == 1

    await client.post("/todos/sync", headers=_auth(app))
    panel = await _panel(subscription, until=lambda data: data["pending_sync"] == 0)
    _services(app).bus.unsubscribe(subscription)

    assert panel["pending_sync"] == 0
    actions = (await client.get("/actions?status=done", headers=_auth(app))).json()
    assert len(actions) == 1
    assert actions[0]["capability"] == "todos_notion"
    assert actions[0]["undoable"] is True


async def test_a_chat_order_that_writes_a_cached_todo_schedules_a_refresh(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    subscription = _services(app).bus.subscribe()
    await client.post("/todos/refresh", headers=_auth(app))
    await _panel(subscription, until=lambda data: bool(data["today"]))
    before = (await client.get("/todos", headers=_auth(app))).json()["updated_at"]

    await client.post("/command", json={"text": "marca"}, headers=_auth(app))
    # Only a new Refresh changes ``updated_at``: the order itself never reads Notion.
    panel = await _panel(subscription, until=lambda data: data["updated_at"] != before)
    _services(app).bus.unsubscribe(subscription)

    assert panel["updated_at"] != before
    assert panel["stale"] is False


async def test_pending_changes_are_sent_when_the_app_closes(tmp_path: Path) -> None:
    settings = _setup(tmp_path)
    conn = connect(settings.data_dir / DB_FILE_NAME)
    QueueRepository(conn).enqueue(
        "todo_status",
        change_to_json(QueuedChange(todo_id(2), "finished", Original("pending", None, None))),
    )
    conn.close()
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        pass  # a start sync may run; whatever is left is sent when the app closes

    conn = connect(settings.data_dir / DB_FILE_NAME)
    try:
        assert QueueRepository(conn).list_open("todo_status") == []
        assert len(ActionsRepository(conn).list_by_status("done")) == 1
    finally:
        conn.close()
