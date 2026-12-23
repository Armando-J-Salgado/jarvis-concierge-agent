"""``POST /actions/{id}/keep``, ``POST /actions/keep-all`` and the mail fields of ``GET /actions``
(plan phase 4, D-091). Keep answers at once and runs no connector: the staging profile here has
no connector at all, and a kept action is not undone afterwards."""

from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.actions.mail_context import MailContext
from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import GMAIL_PREFIX

TRASH = GMAIL_PREFIX + "trash_message"
UNTRASH = GMAIL_PREFIX + "untrash_message"
LABEL = GMAIL_PREFIX + "label_message"
MAIL = MailContext(
    verb="Moved to trash",
    sender="PedidosYa",
    subject="¿Regalo de último momento?",
    reason="Promotions",
)


@pytest.fixture
async def staging(tmp_path: Path) -> Any:
    app = create_app(make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def _services(app: FastAPI) -> Services:
    services: Services = app.state.services
    return services


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


def _executed(app: FastAPI, *, batch_id: str | None = None) -> int:
    """A mail write that ran and is done: undoable outside a batch (its inverse is the restore),
    and a batch's write when ``batch_id`` is given."""
    services = _services(app)
    trash = ToolCall(TRASH, {"messageId": "m1"})
    if batch_id is None:
        services.registry.record_done(trash, ToolCall(UNTRASH, {"messageId": "m1"}), mail=MAIL)
    else:
        services.registry.record_executed(
            trash,
            {"id": "m1"},
            FilterContext(Context.CHAT, "staging", None),
            batch_id=batch_id,
            mail=MAIL,
        )
    return _last_id(app)


def _last_id(app: FastAPI) -> int:
    services = _services(app)
    done = services.actions_repo.list_by_status("done")
    return max(record.id for record in done)


async def test_keep_answers_kept_and_the_action_leaves_the_list(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    action_id = _executed(app)

    kept = await client.post(f"/actions/{action_id}/keep", headers=_auth(app))
    listed = await client.get("/actions", headers=_auth(app))

    assert kept.status_code == 200
    assert kept.json() == {"id": action_id, "status": "kept"}
    assert all(item["id"] != action_id for item in listed.json())


async def test_undo_of_a_kept_action_answers_409_and_queues_nothing(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    action_id = _executed(app)
    await client.post(f"/actions/{action_id}/keep", headers=_auth(app))

    undo = await client.post(f"/actions/{action_id}/undo", headers=_auth(app))

    assert undo.status_code == 409
    assert undo.json()["detail"]["code"] == "invalid_state"


async def test_keep_of_an_unknown_action_answers_404(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging

    response = await client.post("/actions/9999/keep", headers=_auth(app))

    assert response.status_code == 404


async def test_keep_refuses_a_proposal_and_a_batch_action_with_409(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    proposal = _services(app).registry.propose(
        ToolCall(LABEL, {"messageId": "m1", "labelId": "l1"}), "Added a label to a message"
    )
    batch_action = _executed(app, batch_id="batch-1")

    proposal_response = await client.post(f"/actions/{proposal.id}/keep", headers=_auth(app))
    batch_response = await client.post(f"/actions/{batch_action}/keep", headers=_auth(app))

    assert proposal_response.status_code == 409
    assert proposal_response.json()["detail"]["code"] == "invalid_state"
    assert batch_response.status_code == 409
    assert batch_response.json()["detail"]["code"] == "batch"


async def test_keep_all_answers_how_many_and_leaves_the_questions(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    for _ in range(3):
        _executed(app)
    question = _services(app).registry.ask(
        message_id="msg0000000000001",
        sender="shop@shop.example.net",
        subject="Una consulta rápida",
        snippet="Texto",
    )

    response = await client.post("/actions/keep-all", headers=_auth(app))
    listed = await client.get("/actions", headers=_auth(app))

    assert response.status_code == 200
    assert response.json() == {"kept": 3}
    assert [item["id"] for item in listed.json()] == [question.id]
    assert listed.json()[0]["status"] == "pending"


async def test_get_actions_shows_the_sender_subject_and_reason_of_a_mail_action(
    staging: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = staging
    action_id = _executed(app)

    listed = await client.get("/actions", headers=_auth(app))

    item = next(entry for entry in listed.json() if entry["id"] == action_id)
    assert item["description"] == "Moved to trash"
    assert item["sender"] == "PedidosYa"
    assert item["subject"] == "¿Regalo de último momento?"
    assert item["mail_reason"] == "Promotions"
    assert item["undoable"] is True
