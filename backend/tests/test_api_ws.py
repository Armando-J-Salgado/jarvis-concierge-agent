"""The event WebSocket end to end, with FakeBrain cassettes (plan § 8, D-046, D-048, D-049, D-050).

The TestClient runs the app and its worker in one event loop. Calls from the test thread that
touch the bus or the gate go through ``client.portal``. A refused handshake reaches the test as a
``WebSocketDenialResponse`` carrying the HTTP status the server answered (400, 403).
"""

import json
import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient, WebSocketDenialResponse, WebSocketTestSession
from starlette.websockets import WebSocketDisconnect
from support_actions import SENTINEL, ScriptedBrain, exact_cassette
from support_api import (
    AUTH_HEADER,
    BASE_URL,
    CREATE_INPUT,
    CREATE_MATCH,
    GatedBrain,
    make_settings,
)

from jarvis.actions.registry import ActionsRegistry
from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.brain.base import Done, Text
from jarvis.tools.model import ToolCall
from jarvis.tools.names import CALENDAR_CREATE_EVENT, GMAIL_PREFIX

Message = dict[str, Any]
BrainFactory = Callable[[Any, Any, Any], Any]
LABEL = GMAIL_PREFIX + "label_message"
LOCAL_HOST = "127.0.0.1:8765"


@dataclass
class Session:
    client: TestClient
    services: Services
    token: str = field(init=False)

    def __post_init__(self) -> None:
        self.token = self.services.token

    def connect(self, token: str | None = None, **kwargs: Any) -> WebSocketTestSession:
        query = f"?token={token}" if token is not None else ""
        headers = {"host": LOCAL_HOST, **kwargs.pop("headers", {})}
        return self.client.websocket_connect(f"/ws{query}", headers=headers, **kwargs)

    def post(self, path: str, body: dict[str, Any] | None = None) -> Any:
        return self.client.post(path, json=body, headers={AUTH_HEADER: self.token})

    def get(self, path: str) -> Any:
        return self.client.get(path, headers={AUTH_HEADER: self.token})


def _session_for(app: Any, client: TestClient) -> Session:
    services: Services = app.state.services
    return Session(client=client, services=services)


@pytest.fixture
def session(tmp_path: Path) -> Iterator[Session]:
    app = create_app(make_settings(tmp_path))
    with TestClient(app, base_url=BASE_URL) as client:
        yield _session_for(app, client)


def _until_idle(ws: WebSocketTestSession) -> list[Message]:
    """Read messages until the worker reports ``idle`` with no order (the queue is empty)."""
    received: list[Message] = []
    while True:
        message: Message = ws.receive_json()
        received.append(message)
        if message["type"] == "status" and message["payload"]["state"] == "idle":
            return received


def _of(messages: list[Message], kind: str) -> list[Message]:
    return [message for message in messages if message["type"] == kind]


def _next(ws: WebSocketTestSession, kind: str) -> Message:
    while True:
        message: Message = ws.receive_json()
        if message["type"] == kind:
            return message


def _portal_of(client: TestClient) -> Any:
    portal = client.portal
    assert portal is not None, "the TestClient must be used as a context manager"
    return portal


def test_simple_order_is_queued_then_thinks_speaks_and_finishes(session: Session) -> None:
    with session.connect(session.token) as ws:
        accepted = session.post("/command", {"text": "hola"})
        messages = _until_idle(ws)

    assert accepted.status_code == 202
    command_id = accepted.json()["command_id"]
    assert [(m["type"], m["command_id"]) for m in messages] == [
        ("status", command_id),
        ("status", command_id),
        ("text", command_id),
        ("done", command_id),
        ("status", None),
    ]
    assert messages[0]["payload"] == {"state": "queued", "position": 1}
    assert messages[2]["payload"] == {"delta": "Hola"}
    assert messages[-1]["payload"] == {"state": "idle", "position": None}


def test_every_message_is_the_versioned_envelope(session: Session) -> None:
    with session.connect(session.token) as ws:
        session.post("/command", {"text": "hola"})
        messages = _until_idle(ws)

    for message in messages:
        assert set(message) == {"v", "type", "command_id", "ts", "payload"}
        assert message["v"] == 1
        assert message["ts"].endswith("Z") or message["ts"].endswith("+00:00")


def test_second_order_waits_at_position_two(tmp_path: Path) -> None:
    brain = GatedBrain()
    app = create_app(make_settings(tmp_path), brain_factory=_fixed(brain))
    with TestClient(app, base_url=BASE_URL) as client:
        session = _session_for(app, client)
        with session.connect(session.token) as ws:
            first = session.post("/command", {"text": "uno"}).json()
            assert _next(ws, "status")["payload"] == {"state": "queued", "position": 1}
            assert _next(ws, "status")["payload"]["state"] == "thinking"

            second = session.post("/command", {"text": "dos"}).json()
            queued = _next(ws, "status")

    assert second["position"] == 2
    assert second["position"] > first["position"]
    assert queued["command_id"] == second["command_id"]
    assert queued["payload"] == {"state": "queued", "position": 2}


def test_orders_run_in_fifo_order_and_never_interleave(tmp_path: Path) -> None:
    brain = GatedBrain()
    app = create_app(make_settings(tmp_path), brain_factory=_fixed(brain))
    with TestClient(app, base_url=BASE_URL) as client:
        session = _session_for(app, client)
        with session.connect(session.token) as ws:
            first = session.post("/command", {"text": "uno"}).json()
            second = session.post("/command", {"text": "dos"}).json()
            _portal_of(client).call(_open_gate, brain)
            messages = _until_idle(ws)

    texts = _of(messages, "text")
    assert [(m["command_id"], m["payload"]["delta"]) for m in texts] == [
        (first["command_id"], "uno"),
        (second["command_id"], "dos"),
    ]
    assert brain.texts == ["uno", "dos"]


def test_websocket_without_token_is_refused_with_1008(session: Session) -> None:
    with pytest.raises(WebSocketDisconnect) as refused, session.connect():
        pass

    assert refused.value.code == 1008


def test_websocket_with_wrong_token_is_refused_with_1008(session: Session) -> None:
    with pytest.raises(WebSocketDisconnect) as refused, session.connect("wrong"):
        pass

    assert refused.value.code == 1008


def test_websocket_with_foreign_origin_is_refused_with_1008(session: Session) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as refused,
        session.connect(session.token, headers={"origin": "https://evil.example"}),
    ):
        pass

    assert refused.value.code == 1008


def test_websocket_with_foreign_host_is_refused_with_400(session: Session) -> None:
    with (
        pytest.raises(WebSocketDenialResponse) as refused,
        session.connect(session.token, headers={"host": "evil.example"}),
    ):
        pass

    assert refused.value.status_code == 400


def test_tool_event_never_carries_arguments_or_the_order_text(session: Session) -> None:
    with session.connect(session.token) as ws:
        session.post("/command", {"text": CREATE_MATCH})
        messages = _until_idle(ws)

    tools = _of(messages, "tool")
    assert len(tools) == 1
    raw = json.dumps(tools[0])
    assert tools[0]["payload"]["name"] == CALENDAR_CREATE_EVENT
    assert tools[0]["payload"]["allowed"] is True
    assert set(tools[0]["payload"]) == {"name", "allowed", "reason", "rule"}
    assert CREATE_INPUT["summary"] not in raw
    assert CREATE_INPUT["calendarId"] not in raw
    assert CREATE_MATCH not in raw


def test_staging_write_emits_an_action_with_the_order_id(session: Session) -> None:
    with session.connect(session.token) as ws:
        accepted = session.post("/command", {"text": CREATE_MATCH}).json()
        messages = _until_idle(ws)

    actions = _of(messages, "action")
    assert len(actions) == 1
    assert actions[0]["command_id"] == accepted["command_id"]
    assert actions[0]["payload"]["status"] == "done"
    assert actions[0]["payload"]["action_type"] == "executed"
    listed = session.get("/actions").json()
    assert [item["status"] for item in listed] == ["done"]
    assert listed[0]["undoable"] is True
    assert "call_json" not in json.dumps(listed)
    assert "inverse_json" not in json.dumps(listed)


def test_undo_emits_undone_with_the_undo_order_id(session: Session) -> None:
    with session.connect(session.token) as ws:
        session.post("/command", {"text": CREATE_MATCH})
        _until_idle(ws)
        undo = session.post("/actions/1/undo").json()
        messages = _until_idle(ws)

    actions = _of(messages, "action")
    assert [(a["payload"]["status"], a["command_id"]) for a in actions] == [
        ("undone", undo["command_id"])
    ]
    assert [item["status"] for item in session.get("/actions").json()] == ["undone"]


def test_undo_of_an_unknown_action_emits_action_rejected_with_the_undo_order_id(
    session: Session,
) -> None:
    with session.connect(session.token) as ws:
        undo = session.post("/actions/99/undo").json()
        messages = _until_idle(ws)

    errors = _of(messages, "error")
    assert [(e["command_id"], e["payload"]) for e in errors] == [
        (
            undo["command_id"],
            {"kind": "action_rejected", "message": "action not undone: not_found"},
        )
    ]
    assert not _of(messages, "action")


def test_proposal_emits_pending_without_an_order_id(session: Session) -> None:
    with session.connect(session.token) as ws:
        _portal_of(session.client).call(_propose_label, session.services.registry)
        message = _next(ws, "action")

    assert message["command_id"] is None
    assert message["payload"]["status"] == "pending"
    assert message["payload"]["action_type"] == "proposed"
    assert SENTINEL not in json.dumps(message)


def test_quota_reaches_connected_clients_and_late_clients_get_the_last_one(
    session: Session,
) -> None:
    with session.connect(session.token) as ws:
        session.post("/command", {"text": "cuota"})
        messages = _until_idle(ws)

    quota = _of(messages, "quota")
    assert quota[0]["payload"]["five_hour_pct"] == 16.0

    with session.connect(session.token) as late:
        replay = [late.receive_json(), late.receive_json()]

    assert [m["type"] for m in replay] == ["quota", "status"]
    assert replay[0]["payload"] == quota[0]["payload"]
    assert replay[1]["payload"] == {"state": "idle", "position": None}


def test_brain_exception_gives_a_generic_error_and_the_next_order_runs(tmp_path: Path) -> None:
    brain = ScriptedBrain(raises=True)
    app = create_app(make_settings(tmp_path), brain_factory=_fixed(brain))
    with TestClient(app, base_url=BASE_URL) as client:
        session = _session_for(app, client)
        with session.connect(session.token) as ws:
            failed = session.post("/command", {"text": SENTINEL}).json()
            failure = _until_idle(ws)
            brain.raises = False
            brain.events = [Text(delta="ok"), Done(session_id=None)]
            following = session.post("/command", {"text": "siguiente"}).json()
            recovered = _until_idle(ws)

    errors = _of(failure, "error")
    assert [(e["command_id"], e["payload"]["kind"]) for e in errors] == [
        (failed["command_id"], "internal_error")
    ]
    assert SENTINEL not in json.dumps(failure)
    assert [m["command_id"] for m in _of(recovered, "text")] == [following["command_id"]]


def test_the_token_never_reaches_the_logs(
    session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    with session.connect(session.token) as ws:
        session.post("/command", {"text": "hola"})
        _until_idle(ws)
    with session.connect(session.token) as ws:
        ws.close()

    assert session.token not in caplog.text
    for record in caplog.records:
        assert session.token not in str(record.__dict__)


def _fixed(brain: Any) -> BrainFactory:
    return lambda _filter, _provenance, _executed: brain


async def _open_gate(brain: GatedBrain) -> None:
    brain.gate.set()


async def _propose_label(registry: ActionsRegistry) -> None:
    registry.propose(
        ToolCall(name=LABEL, input={"messageId": SENTINEL, "labelId": "l1"}),
        "Added a label to a message",
    )


def test_a_failed_undo_keeps_its_reason_code_in_get_actions(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    app = create_app(settings)
    with TestClient(app, base_url=BASE_URL) as client:
        session = _session_for(app, client)
        with session.connect(session.token) as ws:
            session.post("/command", {"text": CREATE_MATCH})
            _until_idle(ws)
            # The inverse comes back as a connector error: the undo does not execute.
            exact_cassette(settings.cassette_dir, response={"isError": True})
            session.post("/actions/1/undo")
            messages = _until_idle(ws)
        listed = session.get("/actions").json()

    assert [a["payload"]["status"] for a in _of(messages, "action")] == ["undo_failed"]
    assert [(item["status"], item["reason"]) for item in listed] == [
        ("undo_failed", "not_executed")
    ]


# ---- one-time tickets (D-063) --------------------------------------------------------------


class _Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 19, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def _ticket_session(tmp_path: Path, clock: _Clock) -> Iterator[Session]:
    app = create_app(make_settings(tmp_path), clock=clock)
    with TestClient(app, base_url=BASE_URL) as client:
        yield _session_for(app, client)


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


@pytest.fixture
def ticket_session(tmp_path: Path, clock: _Clock) -> Iterator[Session]:
    yield from _ticket_session(tmp_path, clock)


def _ws_with_ticket(session: Session, ticket: str) -> WebSocketTestSession:
    return session.client.websocket_connect(f"/ws?ticket={ticket}", headers={"host": LOCAL_HOST})


def _issue_ticket(session: Session) -> str:
    response = session.post("/ws/ticket")
    assert response.status_code == 200
    ticket: str = response.json()["ticket"]
    return ticket


def test_ticket_endpoint_answers_a_ticket_and_its_lifetime(session: Session) -> None:
    body = session.post("/ws/ticket").json()

    assert set(body) == {"ticket", "expires_in"}
    assert body["expires_in"] == 30
    assert len(body["ticket"]) >= 43


def test_ticket_endpoint_needs_the_token(session: Session) -> None:
    response = session.client.post("/ws/ticket")

    assert response.status_code == 401


def test_ticket_endpoint_refuses_a_foreign_origin(session: Session) -> None:
    response = session.client.post(
        "/ws/ticket", headers={AUTH_HEADER: session.token, "origin": "https://evil.example"}
    )

    assert response.status_code == 403


def test_a_fresh_ticket_opens_the_socket(session: Session) -> None:
    ticket = _issue_ticket(session)

    with _ws_with_ticket(session, ticket):
        pass


def test_a_ticket_opens_the_socket_only_once(session: Session) -> None:
    ticket = _issue_ticket(session)
    with _ws_with_ticket(session, ticket):
        pass

    with pytest.raises(WebSocketDisconnect) as refused, _ws_with_ticket(session, ticket):
        pass

    assert refused.value.code == 1008


def test_an_unknown_ticket_is_refused_with_1008(session: Session) -> None:
    with pytest.raises(WebSocketDisconnect) as refused, _ws_with_ticket(session, "made-up"):
        pass

    assert refused.value.code == 1008


def test_an_expired_ticket_is_refused_with_1008(tmp_path: Path, clock: _Clock) -> None:
    for session in _ticket_session(tmp_path, clock):
        ticket = _issue_ticket(session)
        clock.now += timedelta(seconds=31)

        with pytest.raises(WebSocketDisconnect) as refused, _ws_with_ticket(session, ticket):
            pass

        assert refused.value.code == 1008


def test_a_ticket_with_a_foreign_origin_is_refused_with_1008(session: Session) -> None:
    ticket = _issue_ticket(session)

    with (
        pytest.raises(WebSocketDisconnect) as refused,
        session.client.websocket_connect(
            f"/ws?ticket={ticket}",
            headers={"host": LOCAL_HOST, "origin": "https://evil.example"},
        ),
    ):
        pass

    assert refused.value.code == 1008


def test_the_query_token_still_opens_the_socket(session: Session) -> None:
    with session.connect(session.token):
        pass


def test_the_ticket_never_reaches_the_logs(
    session: Session, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    ticket = _issue_ticket(session)
    with _ws_with_ticket(session, ticket):
        pass
    with pytest.raises(WebSocketDisconnect), _ws_with_ticket(session, ticket):
        pass

    assert ticket not in caplog.text
    for record in caplog.records:
        assert ticket not in str(record.__dict__)
