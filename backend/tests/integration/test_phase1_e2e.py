"""Phase 1 end to end: the real server (``create_app``) with FakeBrain, over HTTP and WebSocket.

Marked ``integration`` (``tools/qa-analysis/run-integration.ps1 -Phase 1`` selects them; a plain
``uv run pytest`` runs them too). No connector and no Agent SDK: the orders replay cassettes that
this module writes into ``tmp_path``, and the sandbox is a staging ``sandbox.yaml`` in ``tmp_path``.

The tests pin the order of the event types of each order (plan § 8 and § 9) and check that no
event carries the arguments of a tool or the text of an order (D-050).
"""

import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient, WebSocketTestSession
from support_actions import chat_cassette, exact_cassette, write_cassette

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.settings import Settings
from jarvis.tools.names import CALENDAR_CREATE_EVENT, GMAIL_PREFIX

pytestmark = pytest.mark.integration

BASE_URL = "http://127.0.0.1:8765"
LOCAL_HOST = "127.0.0.1:8765"
AUTH_HEADER = "X-Jarvis-Token"
SANDBOX_CALENDAR = "sandbox-cal"
CREATE_ORDER = "crea un evento de prueba"
CREATE_SUMMARY = "JARVIS-E2E-summary"
CREATED_ID = "evt-e2e-created"
MAIL_ORDER = "envia un correo de prueba"
MAIL_RECIPIENT = "recipient-e2e@example.invalid"
Message = dict[str, Any]
Outline = tuple[str | None, str, str | None]


def _settings(tmp_path: Path) -> Settings:
    config = tmp_path / "config"
    (config / "staging").mkdir(parents=True)
    (config / "staging" / "sandbox.yaml").write_text(
        f'calendar_id: "{SANDBOX_CALENDAR}"\n', encoding="utf-8"
    )
    cassettes = tmp_path / "cassettes"
    chat_cassette(
        cassettes,
        "crea.yaml",
        CREATE_ORDER,
        CALENDAR_CREATE_EVENT,
        {"calendarId": SANDBOX_CALENDAR, "summary": CREATE_SUMMARY},
        {"id": CREATED_ID},
    )
    write_cassette(
        cassettes,
        "envia.yaml",
        {
            "match": MAIL_ORDER,
            "steps": [
                {
                    "tool": {
                        "name": f"{GMAIL_PREFIX}send_message",
                        "input": {"to": [MAIL_RECIPIENT]},
                        "response": {"id": "msg-e2e"},
                    }
                },
                {"text": "No puedo enviar correos."},
            ],
        },
    )
    exact_cassette(cassettes, response={"id": CREATED_ID})
    return Settings(
        env="staging",
        brain="fake",
        data_dir=tmp_path / "data",
        config_dir=config,
        cassette_dir=cassettes,
    )


@dataclass(frozen=True)
class Server:
    client: TestClient
    token: str


@pytest.fixture
def server(tmp_path: Path) -> Iterator[Server]:
    app = create_app(_settings(tmp_path))
    with TestClient(app, base_url=BASE_URL) as client:
        services: Services = app.state.services
        yield Server(client=client, token=services.token)


def _auth(server: Server) -> dict[str, str]:
    return {AUTH_HEADER: server.token}


def _until_idle(ws: WebSocketTestSession) -> list[Message]:
    """Read every message up to the ``idle`` status that closes the queue (command_id null)."""
    received: list[Message] = []
    while True:
        message: Message = ws.receive_json()
        received.append(message)
        if message["type"] == "status" and message["payload"]["state"] == "idle":
            return received


def _outline(messages: list[Message]) -> list[Outline]:
    """Type and key state of each message, in arrival order. Enough to pin the order."""
    return [(m["command_id"], m["type"], _label(m)) for m in messages]


def _label(message: Message) -> str | None:
    payload = message["payload"]
    if message["type"] == "status":
        return str(payload["state"])
    if message["type"] == "action":
        return str(payload["status"])
    if message["type"] == "tool":
        return "allowed" if payload["allowed"] else "denied"
    return None


def _order(server: Server, ws: WebSocketTestSession, text: str) -> tuple[str, list[Message]]:
    accepted = server.client.post("/command", json={"text": text}, headers=_auth(server))
    assert accepted.status_code == 202
    return str(accepted.json()["command_id"]), _until_idle(ws)


def _connect(server: Server) -> WebSocketTestSession:
    return server.client.websocket_connect(
        f"/ws?token={server.token}", headers={"host": LOCAL_HOST}
    )


def test_write_in_the_sandbox_is_done_and_undone_in_order(server: Server) -> None:
    with _connect(server) as ws:
        created_id, created = _order(server, ws, CREATE_ORDER)
        undo = server.client.post("/actions/1/undo", headers=_auth(server))
        assert undo.status_code == 202
        undone = _until_idle(ws)
    undo_id = str(undo.json()["command_id"])
    listed = server.client.get("/actions", headers=_auth(server)).json()

    assert _outline(created) == [
        (created_id, "status", "queued"),
        (created_id, "status", "thinking"),
        (created_id, "status", "acting"),
        (created_id, "tool", "allowed"),
        (created_id, "action", "done"),
        (created_id, "text", None),
        (created_id, "done", None),
        (None, "status", "idle"),
    ]
    assert _outline(undone) == [
        (undo_id, "status", "queued"),
        (undo_id, "action", "undone"),
        (None, "status", "idle"),
    ]
    assert [item["status"] for item in listed] == ["undone"]

    tool = next(m for m in created if m["type"] == "tool")
    assert tool["payload"]["name"] == CALENDAR_CREATE_EVENT
    assert set(tool["payload"]) == {"name", "allowed", "reason", "rule"}

    everything = json.dumps(created + undone)
    for private in (CREATE_ORDER, CREATE_SUMMARY, SANDBOX_CALENDAR, CREATED_ID):
        assert private not in everything


def test_send_attempt_is_denied_by_the_global_prohibition_and_registers_nothing(
    server: Server,
) -> None:
    with _connect(server) as ws:
        order_id, messages = _order(server, ws, MAIL_ORDER)

    assert _outline(messages) == [
        (order_id, "status", "queued"),
        (order_id, "status", "thinking"),
        (order_id, "status", "acting"),
        (order_id, "tool", "denied"),
        (order_id, "text", None),
        (order_id, "done", None),
        (None, "status", "idle"),
    ]
    tool = next(m for m in messages if m["type"] == "tool")
    assert tool["payload"]["name"] == f"{GMAIL_PREFIX}send_message"
    assert tool["payload"]["allowed"] is False
    assert tool["payload"]["rule"] == "global_prohibition"
    assert server.client.get("/actions", headers=_auth(server)).json() == []

    everything = json.dumps(messages)
    assert MAIL_RECIPIENT not in everything
    assert MAIL_ORDER not in everything
