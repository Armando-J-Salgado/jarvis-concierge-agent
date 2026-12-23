"""The inbox cleanup routes (plan phase 4, § 7): ``/mail/cleanup`` and its operations. A request the
state of the run does not allow answers 409 with a fixed code, before anything is queued; in
production the execution answers ``mail_not_released`` and nothing runs (D-028)."""

import asyncio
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
from jarvis.events.schema import Event, PanelEvent
from jarvis.settings import Settings
from jarvis.store.repositories import ActionsRepository

BLOCKED = {"code": "mail_not_released", "reason": "mail is not released for this profile"}
INVALID = {"code": "invalid_state", "reason": "the cleanup run is not in a state that allows this"}
NOT_FOUND = {"code": "not_found", "reason": "the cleanup run or batch does not exist"}


def _production(tmp_path: Path) -> Settings:
    config = tmp_path / "config"
    (config / "production").mkdir(parents=True)
    settings = Settings(
        env="production",
        brain="fake",
        data_dir=tmp_path / "data",
        config_dir=config,
        cassette_dir=tmp_path / "cassettes",
    )
    # An empty answer to the reads of the exact batches: the simulation finds no mail.
    write_cassette(settings.cassette_dir, "exact.yaml", {"profile": "production", "response": {}})
    return settings


@pytest.fixture
async def staging(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    settings = make_settings(tmp_path)
    write_cassette(settings.cassette_dir, "exact.yaml", {"profile": "staging", "response": {}})
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


@pytest.fixture
async def production(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(_production(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _services(app: FastAPI) -> Services:
    services: Services = app.state.services
    return services


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


async def _cleanup_panel(subscription: Subscription, status: str) -> dict[str, Any]:
    """Waits for a ``mail_cleanup`` panel whose promotions run has the given status."""
    while True:
        event: Event | None = await asyncio.wait_for(subscription.queue.get(), timeout=5)
        if isinstance(event, PanelEvent) and event.payload.panel == "mail_cleanup":
            runs = event.payload.data["runs"]
            if runs[0]["status"] == status:
                return dict(event.payload.data)


async def test_the_panel_lists_four_runs_none_started(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging

    response = await client.get("/mail/cleanup", headers=_auth(app))

    assert response.status_code == 200
    runs = response.json()["runs"]
    assert [run["category"] for run in runs] == ["promotions", "social", "updates", "primary"]
    assert {run["status"] for run in runs} == {"none"}


async def test_executing_before_approval_answers_409_and_queues_nothing(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging

    response = await client.post("/mail/cleanup/promotions/execute", headers=_auth(app))

    assert response.status_code == 409
    assert response.json() == {"detail": INVALID}


async def test_approving_a_run_that_is_not_simulated_answers_409(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging

    response = await client.post("/mail/cleanup/promotions/approve", headers=_auth(app))
    excluded = await client.post(
        "/mail/cleanup/promotions/exclude",
        json={"ids": ["msg1"], "excluded": True},
        headers=_auth(app),
    )

    assert response.status_code == 409
    assert response.json() == {"detail": INVALID}
    assert excluded.status_code == 409


async def test_undoing_an_unknown_batch_answers_404(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging

    response = await client.post("/mail/cleanup/batches/nope/undo", headers=_auth(app))

    assert response.status_code == 404
    assert response.json() == {"detail": NOT_FOUND}


async def test_an_unknown_category_is_refused_by_validation(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging

    response = await client.post(
        "/mail/cleanup/simulate", json={"category": "spam"}, headers=_auth(app)
    )

    assert response.status_code == 422


async def test_a_simulation_answers_202_and_publishes_the_panel(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    services = _services(app)
    subscription = services.bus.subscribe()

    accepted = await client.post(
        "/mail/cleanup/simulate", json={"category": "promotions"}, headers=_auth(app)
    )
    panel = await _cleanup_panel(subscription, "simulated")
    services.bus.unsubscribe(subscription)

    assert accepted.status_code == 202
    assert panel["runs"][0]["counts"] == {"trash": 0, "read": 0, "label": 0, "none": 0}


async def test_production_simulates_without_mail_released_but_never_executes(
    production: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = production
    services = _services(app)
    subscription = services.bus.subscribe()

    simulated = await client.post(
        "/mail/cleanup/simulate", json={"category": "promotions"}, headers=_auth(app)
    )
    await _cleanup_panel(subscription, "simulated")
    services.bus.unsubscribe(subscription)
    refused = await client.post("/mail/cleanup/promotions/execute", headers=_auth(app))

    assert simulated.status_code == 202
    assert refused.status_code == 409
    assert refused.json() == {"detail": BLOCKED}


async def test_the_actions_panel_leaves_out_the_actions_of_a_cleanup_batch(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    repo: ActionsRepository = _services(app).actions_repo
    kept = repo.add(
        action_type="executed",
        capability="mail",
        description="Moved a message to the trash",
        call_json="{}",
        inverse_json=None,
        status="done",
    )
    repo.add(
        action_type="executed",
        capability="mail",
        description="Moved a message to the trash",
        call_json="{}",
        inverse_json=None,
        status="done",
        batch_id="batch-1",
    )

    response = await client.get("/actions", headers=_auth(app))

    assert [item["id"] for item in response.json()] == [kept.id]
