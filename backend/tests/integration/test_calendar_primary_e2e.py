"""Calendar on the principal's own calendar in production (D-070, D-072, D-074), with FakeBrain.

A new data folder with no Dates Refresh: create without ``calendarId``, edit without it (its photo
comes from the answer of the create), undo the edit, undo the creation. Every answer names the
user's calendar as its organizer, with a placeholder address. The connector is scripted from the
fixtures and nothing reaches a connector. Marked ``integration``.
"""

import asyncio
import json
import shutil
from collections.abc import AsyncIterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_actions import write_cassette
from support_api import AUTH_HEADER, BASE_URL

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.settings import REPO_ROOT, Settings
from jarvis.tools.names import CALENDAR_CREATE_EVENT, CALENDAR_DELETE_EVENT, CALENDAR_UPDATE_EVENT

pytestmark = pytest.mark.integration

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "calendar"
EXAMPLES = REPO_ROOT / "config" / "examples"
EXAMPLE_FILES = (
    "calendario.yaml",
    "fuentes-notion.yaml",
    "reglas-correo.yaml",
    "intereses-noticias.yaml",
)
# D-074: the calendar capability is released in production, and nothing else is.
RELEASES = """capabilities:
  todos_notion:
    released: false
  calendar:
    released: true
    date: 2026-12-22
    decision: "D-074"
  mail:
    released: false
  daily_summary:
    released: false
"""
PRINCIPAL = "principal@example.com"
CREATE_ORDER = "crea evento principal"
EDIT_ORDER = "mueve evento principal"


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _tomorrow() -> str:
    return (datetime.now(timezone(timedelta(hours=-6))).date() + timedelta(days=1)).isoformat()


def _created() -> dict[str, Any]:
    """The event the create answers: tomorrow 10:00 in El Salvador, organized by the principal."""
    day = _tomorrow()
    created: dict[str, Any] = _json("create_event.json")
    created["start"] = {"dateTime": f"{day}T16:00:00Z", "timeZone": "America/El_Salvador"}
    created["end"] = {"dateTime": f"{day}T16:30:00Z", "timeZone": "America/El_Salvador"}
    created["organizer"] = {"email": PRINCIPAL, "self": True}
    return created


def _moved() -> dict[str, Any]:
    """The event the edit answers: the same event at 11:00, same length."""
    moved = _created()
    day = _tomorrow()
    moved["start"] = {"dateTime": f"{day}T17:00:00Z", "timeZone": "America/El_Salvador"}
    moved["end"] = {"dateTime": f"{day}T17:30:00Z", "timeZone": "America/El_Salvador"}
    return moved


def _settings(tmp_path: Path) -> Settings:
    config = tmp_path / "config" / "production"
    config.mkdir(parents=True)
    for name in EXAMPLE_FILES:
        shutil.copy(EXAMPLES / name, config / name)
    (config / "liberaciones.yaml").write_text(RELEASES, encoding="utf-8")

    cassettes = tmp_path / "cassettes"
    created_id = _created()["id"]
    day = _tomorrow()
    write_cassette(
        cassettes,
        "crear.yaml",
        {
            "profile": "production",
            "match": CREATE_ORDER,
            "steps": [
                {
                    "tool": {
                        "name": CALENDAR_CREATE_EVENT,
                        "input": {"summary": "Prueba release"},
                        "response": _created(),
                    }
                },
                {"text": "Creado."},
            ],
        },
    )
    write_cassette(
        cassettes,
        "mover.yaml",
        {
            "profile": "production",
            "match": EDIT_ORDER,
            "steps": [
                {
                    "tool": {
                        "name": CALENDAR_UPDATE_EVENT,
                        "input": {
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
    # The undos of the edit and of the creation: the answers the connector would give.
    responses: dict[str, Any] = {
        CALENDAR_UPDATE_EVENT: _created(),
        CALENDAR_DELETE_EVENT: {"id": created_id, "status": "cancelled"},
    }
    # JSON is YAML, so the fallback answers are written as one flow mapping.
    (cassettes / "exact.yaml").write_text(
        "profile: production\nresponses: " + json.dumps(responses) + "\n", encoding="utf-8"
    )
    return Settings(
        env="production",
        brain="fake",
        data_dir=tmp_path / "data",
        config_dir=tmp_path / "config",
        cassette_dir=cassettes,
        queue_max=20,
    )


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(_settings(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _auth(app: FastAPI) -> dict[str, str]:
    services: Services = app.state.services
    return {AUTH_HEADER: services.token}


async def _actions(client: httpx.AsyncClient, app: FastAPI, status: str) -> list[dict[str, Any]]:
    response = await client.get(f"/actions?status={status}", headers=_auth(app))
    rows: list[dict[str, Any]] = response.json()
    return rows


async def _until(client: httpx.AsyncClient, app: FastAPI, status: str, count: int) -> list[int]:
    """Poll the actions with ``status`` until there are ``count`` of them (the orders run in the
    queue, so their outcome comes a little later). Fails after five seconds."""
    for _ in range(100):
        rows = await _actions(client, app, status)
        if len(rows) >= count:
            return sorted(int(row["id"]) for row in rows)
        await asyncio.sleep(0.05)
    raise AssertionError(f"fewer than {count} actions with status {status}")


async def test_create_edit_and_both_undos_on_the_principal_calendar_without_a_refresh(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    await client.post("/command", json={"text": CREATE_ORDER}, headers=_auth(app))
    await _until(client, app, "done", 1)
    await client.post("/command", json={"text": EDIT_ORDER}, headers=_auth(app))
    created_action, edit_action = await _until(client, app, "done", 2)

    undo_edit = await client.post(f"/actions/{edit_action}/undo", headers=_auth(app))
    assert undo_edit.status_code == 202
    assert edit_action in await _until(client, app, "undone", 1)

    undo_create = await client.post(f"/actions/{created_action}/undo", headers=_auth(app))
    assert undo_create.status_code == 202
    assert created_action in await _until(client, app, "undone", 2)
    assert await _actions(client, app, "undo_failed") == []
