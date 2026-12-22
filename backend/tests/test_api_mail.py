"""The mail routes (plan phase 4, § 5 step 6): ``GET /mail`` and ``POST /mail/triage``.

In production, before ``mail`` is released (D-028), the triage refuses with a fixed code and reads
nothing; the TO-DOs Refresh still answers 202 and schedules no mail pass.
"""

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.settings import Settings

MAIL_BLOCKED = {"code": "mail_not_released", "reason": "mail is not released for this profile"}


def _production(tmp_path: Path) -> Settings:
    config = tmp_path / "config"
    (config / "production").mkdir(parents=True)
    return Settings(
        env="production",
        brain="fake",
        data_dir=tmp_path / "data",
        config_dir=config,
        cassette_dir=tmp_path / "cassettes",
    )


@pytest.fixture
async def production(tmp_path: Path) -> Any:
    app = create_app(_production(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


@pytest.fixture
async def staging(tmp_path: Path) -> Any:
    app = create_app(make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _auth(app: FastAPI) -> dict[str, str]:
    services: Services = app.state.services
    return {AUTH_HEADER: services.token}


async def test_production_without_release_refuses_the_triage_with_a_fixed_code(
    production: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = production

    response = await client.post("/mail/triage", json={"days": 7}, headers=_auth(app))

    assert response.status_code == 409
    assert response.json() == {"detail": MAIL_BLOCKED}


async def test_production_refresh_of_the_todos_answers_and_schedules_no_mail(
    production: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = production

    refresh = await client.post("/todos/refresh", headers=_auth(app))
    state = await client.get("/mail", headers=_auth(app))

    assert refresh.status_code == 202
    assert state.status_code == 200
    assert state.json() == {
        "updated_at": None,
        "status": "none",
        "counts": {"read": 0, "trashed": 0, "labeled": 0, "doubtful": 0, "important": 0},
        "more": False,
        "missing_labels": [],
    }


async def test_the_triage_route_checks_the_days(staging: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = staging

    too_many = await client.post("/mail/triage", json={"days": 61}, headers=_auth(app))
    zero = await client.post("/mail/triage", json={"days": 0}, headers=_auth(app))
    extra = await client.post("/mail/triage", json={"when": "now"}, headers=_auth(app))

    assert too_many.status_code == 422
    assert zero.status_code == 422
    assert extra.status_code == 422


async def test_staging_accepts_a_triage_without_a_body(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging

    response = await client.post("/mail/triage", headers=_auth(app))

    assert response.status_code == 202
    assert "command_id" in response.json()
