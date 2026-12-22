"""``POST /actions/{id}/answer`` and the question fields of ``GET /actions`` (plan phase 4, D-082,
D-087). The route checks what it can at once (the action, its state, the profile) and answers 202
only for a valid answer; the answer itself runs in the queue. A refused answer never calls the
connector."""

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.config.loader import MAIL_RULES_FILE
from jarvis.mail.rule_proposals import change_json
from jarvis.settings import Settings

PROFILE_BLOCKED = {"code": "mail_not_released", "reason": "mail is not released for this profile"}


def _production(tmp_path: Path) -> Settings:
    config = tmp_path / "config"
    (config / "production").mkdir(parents=True)
    (config / "production" / MAIL_RULES_FILE).write_text("junk: []\n", encoding="utf-8")
    return Settings(
        env="production",
        brain="fake",
        data_dir=tmp_path / "data",
        config_dir=config,
        cassette_dir=tmp_path / "cassettes",
    )


@pytest.fixture
async def staging(tmp_path: Path) -> Any:
    app = create_app(make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


@pytest.fixture
async def production(tmp_path: Path) -> Any:
    app = create_app(_production(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _auth(app: FastAPI) -> dict[str, str]:
    services: Services = app.state.services
    return {AUTH_HEADER: services.token}


def _ask(app: FastAPI) -> int:
    services: Services = app.state.services
    question = services.registry.ask(
        message_id="msg0000000000001",
        sender="shop@shop.example.net",
        subject="Una consulta rápida",
        snippet="Texto <script>alert(1)</script>",
    )
    return question.id


async def test_a_pending_question_is_listed_with_its_text_as_data(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    question_id = _ask(app)

    response = await client.get("/actions", headers=_auth(app))

    item = next(entry for entry in response.json() if entry["id"] == question_id)
    assert item["type"] == "question"
    assert item["status"] == "pending"
    assert item["sender"] == "shop@shop.example.net"
    assert item["subject"] == "Una consulta rápida"
    assert item["snippet"] == "Texto <script>alert(1)</script>"
    assert item["options"] == ["important", "informational", "junk"]
    assert "call_json" not in item
    assert "inverse_json" not in item


async def test_a_valid_answer_is_accepted_and_queued(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    question_id = _ask(app)

    response = await client.post(
        f"/actions/{question_id}/answer", json={"answer": "important"}, headers=_auth(app)
    )

    assert response.status_code == 202
    assert set(response.json()) == {"command_id", "position"}


async def test_an_unknown_answer_is_refused_before_anything_runs(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    question_id = _ask(app)

    response = await client.post(
        f"/actions/{question_id}/answer", json={"answer": "maybe"}, headers=_auth(app)
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "the request is not valid"}


async def test_an_unknown_action_is_not_found(staging: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = staging

    response = await client.post(
        "/actions/999999/answer", json={"answer": "junk"}, headers=_auth(app)
    )

    assert response.status_code == 404


async def test_an_answer_to_something_that_is_not_a_question_is_a_conflict(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    services: Services = app.state.services
    proposal = services.registry.propose_rule(
        '{"rule_change":{"list":"junk","rule":{"sender":"@a.example"}}}', "Add to junk"
    )

    response = await client.post(
        f"/actions/{proposal.id}/answer", json={"answer": "junk"}, headers=_auth(app)
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": {"code": "invalid_state", "reason": "the action is not a pending question"}
    }


async def test_a_second_answer_is_a_conflict(staging: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = staging
    services: Services = app.state.services
    question_id = _ask(app)
    services.registry.transition(question_id, "pending", "dismissed", "message_gone")

    response = await client.post(
        f"/actions/{question_id}/answer", json={"answer": "junk"}, headers=_auth(app)
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_state"


async def test_production_without_mail_refuses_the_answer_with_the_profile_code(
    production: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = production
    question_id = _ask(app)

    response = await client.post(
        f"/actions/{question_id}/answer", json={"answer": "junk"}, headers=_auth(app)
    )

    assert response.status_code == 409
    assert response.json() == {"detail": PROFILE_BLOCKED}
    services: Services = app.state.services
    record = services.registry.get(question_id)
    assert record is not None
    assert record.status == "pending"


async def test_an_accepted_rule_is_written_and_the_triage_uses_it(
    tmp_path: Path, staging: tuple[FastAPI, httpx.AsyncClient]
) -> None:
    """The round trip of D-087 through the queue: accept writes the file and reloads the rules, so
    the next triage applies the rule. Nothing here calls the model or a connector."""
    app, client = staging
    services: Services = app.state.services
    rules_file = tmp_path / "config" / "staging" / MAIL_RULES_FILE
    rules_file.write_text("# my rules\njunk: []\n", encoding="utf-8")
    proposal = services.registry.propose_rule(
        change_json("junk", {"sender": "@shop.example.net"}),
        'Add to junk: sender "@shop.example.net"',
    )

    response = await client.post(f"/actions/{proposal.id}/accept", headers=_auth(app))
    assert response.status_code == 202
    for _ in range(200):
        if _status_of(services, proposal.id) == "accepted":
            break
        await asyncio.sleep(0.01)

    assert _status_of(services, proposal.id) == "accepted"
    text = rules_file.read_text(encoding="utf-8")
    assert text.startswith("# my rules\n")
    assert '  - sender: "@shop.example.net"' in text
    assert services.mail.rules.junk[0].sender == "@shop.example.net"


def _status_of(services: Services, action_id: int) -> str | None:
    record = services.registry.get(action_id)
    return None if record is None else record.status
