"""``WS /voice/listen`` (plan 6B, § 5 and the request's protocol): admission like ``/ws``, the
binary blocks and the JSON messages, the close codes, the burst limit, the replacement of a
session, a model error that keeps the server up, and the models that are missing.

The TestClient runs the app and the worker in one event loop; the wake word uses the fake engines
(``JARVIS_VOICE=fake``, set by ``tests/conftest.py``) unless a test gives its own loader. The burst
limit reads a clock that the ``send`` helper moves on by 80 ms per block, as a real page would.
"""

import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest
from starlette.testclient import TestClient, WebSocketTestSession
from starlette.websockets import WebSocketDisconnect
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.api import listen_ws
from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.voice.endpoint import FakeSpeechDetector
from jarvis.voice.service import ModelsMissingError
from jarvis.voice.wake import BLOCK_SAMPLES, WakeEngines

LOCAL_HOST = "127.0.0.1:8765"
BLOCK_SECONDS = BLOCK_SAMPLES / 16_000
LOUD = 0.6
VOICE = 0.3
Message = dict[str, Any]


def _bytes(peak: float) -> bytes:
    return np.full(BLOCK_SAMPLES, int(peak * 32767), dtype="<i2").tobytes()


SILENT_BLOCK = _bytes(0.0)
LOUD_BLOCK = _bytes(LOUD)
VOICE_BLOCK = _bytes(VOICE)


class _WallClock:
    """The application clock (tickets): only moved by the tests that need expiry."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 28, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@dataclass
class Harness:
    client: TestClient
    services: Services
    wall: _WallClock
    token: str = field(init=False)

    def __post_init__(self) -> None:
        self.token = self.services.token

    def ticket(self) -> str:
        response = self.client.post("/ws/ticket", headers={AUTH_HEADER: self.token})
        ticket: str = response.json()["ticket"]
        return ticket

    def listen(
        self, *, ticket: str | None = None, access: str | None = None
    ) -> WebSocketTestSession:
        if ticket is not None:
            query = f"?ticket={ticket}"
        elif access is not None:
            query = f"?token={access}"
        else:
            query = ""
        return self.client.websocket_connect(f"/voice/listen{query}", headers={"host": LOCAL_HOST})

    def fresh_listen(self) -> WebSocketTestSession:
        return self.listen(ticket=self.ticket())


def send(harness: Harness, ws: WebSocketTestSession, blocks: list[bytes]) -> None:
    """Sends blocks at the pace of a page: one every 80 ms, so the burst limit does not trip."""
    for block in blocks:
        time.sleep(BLOCK_SECONDS)
        ws.send_bytes(block)


@contextmanager
def running(
    tmp_path: Path,
    *,
    wake_loader: Any = None,
) -> Iterator[Harness]:
    wall = _WallClock()
    app = create_app(make_settings(tmp_path), clock=wall, wake_loader=wake_loader)
    with TestClient(app, base_url=BASE_URL) as client:
        services: Services = app.state.services
        yield Harness(client=client, services=services, wall=wall)


@pytest.fixture
def harness(tmp_path: Path) -> Iterator[Harness]:
    with running(tmp_path) as item:
        yield item


def _types(messages: list[Message]) -> list[tuple[str, str | None]]:
    return [(message["type"], message.get("reason")) for message in messages]


def test_without_a_ticket_or_token_the_handshake_is_refused(harness: Harness) -> None:
    with pytest.raises(WebSocketDisconnect) as refused, harness.listen():
        pass

    assert refused.value.code == 1008


def test_a_wrong_token_is_refused(harness: Harness) -> None:
    with pytest.raises(WebSocketDisconnect) as refused, harness.listen(access="wrong"):
        pass

    assert refused.value.code == 1008


def test_a_foreign_origin_is_refused_with_1008(harness: Harness) -> None:
    with (
        pytest.raises(WebSocketDisconnect) as refused,
        harness.client.websocket_connect(
            f"/voice/listen?ticket={harness.ticket()}",
            headers={"host": LOCAL_HOST, "origin": "http://evil.example"},
        ),
    ):
        pass

    assert refused.value.code == 1008


def test_a_used_ticket_is_refused_the_second_time(harness: Harness) -> None:
    ticket = harness.ticket()
    with harness.listen(ticket=ticket):
        pass

    with pytest.raises(WebSocketDisconnect) as refused, harness.listen(ticket=ticket):
        pass

    assert refused.value.code == 1008


def test_an_expired_ticket_is_refused(tmp_path: Path) -> None:
    with running(tmp_path) as item:
        ticket = item.ticket()
        item.wall.advance(31)

        with pytest.raises(WebSocketDisconnect) as refused, item.listen(ticket=ticket):
            pass

        assert refused.value.code == 1008


def test_the_token_also_opens_the_listener(harness: Harness) -> None:
    with harness.listen(access=harness.token) as ws:
        send(harness, ws, [LOUD_BLOCK])

        assert ws.receive_json() == {"type": "wake"}


def test_the_phrase_then_the_order_gives_wake_start_and_end(harness: Harness) -> None:
    with harness.fresh_listen() as ws:
        blocks = [SILENT_BLOCK] * 3 + [LOUD_BLOCK] + [VOICE_BLOCK] * 20 + [SILENT_BLOCK] * 30
        send(harness, ws, blocks)
        messages = [ws.receive_json() for _ in range(3)]

    assert _types(messages) == [("wake", None), ("speech_start", None), ("speech_end", "silence")]


def test_silence_after_the_phrase_gives_no_speech_once_the_window_is_over(
    harness: Harness,
) -> None:
    with harness.fresh_listen() as ws:
        send(harness, ws, [LOUD_BLOCK] + [SILENT_BLOCK] * 80)  # the phrase, then 6.4 s of silence
        messages = [ws.receive_json() for _ in range(2)]

    assert _types(messages) == [("wake", None), ("no_speech", None)]


def test_silence_without_the_phrase_says_nothing(harness: Harness) -> None:
    with harness.fresh_listen() as ws:
        send(harness, ws, [SILENT_BLOCK] * 20)
        ws.send_json({"type": "idle"})  # a message that answers nothing, to see the server is alive

        send(harness, ws, [LOUD_BLOCK])
        assert ws.receive_json() == {"type": "wake"}


def test_listen_hears_an_order_without_the_phrase(harness: Harness) -> None:
    with harness.fresh_listen() as ws:
        ws.send_json({"type": "listen"})
        send(harness, ws, [VOICE_BLOCK] * 15 + [SILENT_BLOCK] * 30)
        messages = [ws.receive_json() for _ in range(2)]

    assert _types(messages) == [("speech_start", None), ("speech_end", "silence")]


def test_idle_sends_the_session_back_to_waiting_for_the_phrase(harness: Harness) -> None:
    with harness.fresh_listen() as ws:
        ws.send_json({"type": "idle"})
        send(harness, ws, [LOUD_BLOCK])

        assert ws.receive_json() == {"type": "wake"}


@pytest.mark.parametrize("size", [0, 1279, 2559, 2561])
def test_a_block_of_the_wrong_size_closes_with_1003(harness: Harness, size: int) -> None:
    with harness.fresh_listen() as ws, pytest.raises(WebSocketDisconnect) as closed:
        ws.send_bytes(b"\x00" * size)
        ws.receive_json()

    assert closed.value.code == 1003


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        '{"type": "unknown"}',
        '{"type": "listen", "extra": 1}',
        "[]",
        '{"type": "listen", "pad": "' + "x" * 300 + '"}',
    ],
)
def test_an_invalid_text_message_closes_with_1003(harness: Harness, text: str) -> None:
    with harness.fresh_listen() as ws, pytest.raises(WebSocketDisconnect) as closed:
        ws.send_text(text)
        ws.receive_json()

    assert closed.value.code == 1003


def test_a_burst_far_above_real_time_closes_with_1008(harness: Harness) -> None:
    with harness.fresh_listen() as ws, pytest.raises(WebSocketDisconnect) as closed:
        for _ in range(150):  # 12 s of audio with no time passing; the burst allowance is 5 s
            ws.send_bytes(SILENT_BLOCK)
        ws.receive_json()

    assert closed.value.code == 1008


def test_a_quiet_time_gives_no_credit_for_a_later_burst(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The session starts and gets its first block at 100 s; everything after it comes at 160 s.
    times = iter([100.0, 100.0])
    monkeypatch.setattr(listen_ws, "time", SimpleNamespace(monotonic=lambda: next(times, 160.0)))
    with harness.fresh_listen() as ws, pytest.raises(WebSocketDisconnect) as closed:
        for _ in range(150):  # 12 s of audio at once, after a minute with none
            ws.send_bytes(SILENT_BLOCK)
        ws.send_text("not a command")  # closes with another code if the burst was let in
        ws.receive_json()

    assert closed.value.code == 1008


def test_a_second_session_replaces_the_first_with_4001(harness: Harness) -> None:
    first = harness.fresh_listen()
    first.__enter__()
    with harness.fresh_listen() as second:
        with pytest.raises(WebSocketDisconnect) as replaced:
            first.receive_json()

        assert replaced.value.code == 4001
        send(harness, second, [LOUD_BLOCK])
        assert second.receive_json() == {"type": "wake"}
    first.__exit__(None, None, None)


def test_a_disconnect_in_the_middle_does_not_break_the_next_session(harness: Harness) -> None:
    ws = harness.fresh_listen()
    ws.__enter__()
    send(harness, ws, [LOUD_BLOCK])
    ws.__exit__(None, None, None)

    with harness.fresh_listen() as again:
        send(harness, again, [LOUD_BLOCK])

        assert again.receive_json() == {"type": "wake"}


def test_the_wake_word_status_is_reported_next_to_the_voice(harness: Harness) -> None:
    response = harness.client.get("/voice", headers={AUTH_HEADER: harness.token})

    assert response.json()["wake"] == "ready"
    assert response.json()["wake_follow_up_ms"] == 6000


class _FailingDetector:
    def score(self, block: np.ndarray) -> float:
        raise RuntimeError("the model broke")

    def reset(self) -> None:
        return None


def test_a_model_error_closes_with_1011_and_the_server_keeps_going(tmp_path: Path) -> None:
    def failing() -> WakeEngines:
        return WakeEngines(detector=_FailingDetector, speech=FakeSpeechDetector)

    with running(tmp_path, wake_loader=failing) as item:
        with item.fresh_listen() as ws, pytest.raises(WebSocketDisconnect) as closed:
            send(item, ws, [LOUD_BLOCK])
            ws.receive_json()

        assert closed.value.code == 1011
        assert item.client.get("/health").status_code == 200
        assert item.client.get("/voice", headers={AUTH_HEADER: item.token}).status_code == 200


def test_missing_wake_models_close_with_1013_and_the_voice_still_answers(tmp_path: Path) -> None:
    def missing() -> WakeEngines:
        raise ModelsMissingError("missing model files: hey_jarvis_v0.1.onnx")

    with running(tmp_path, wake_loader=missing) as item:
        with pytest.raises(WebSocketDisconnect) as closed, item.fresh_listen() as ws:
            ws.receive_json()

        assert closed.value.code == 1013
        status = item.client.get("/voice", headers={AUTH_HEADER: item.token}).json()
        assert status["wake"] == "unavailable"
        assert status["status"] == "ready"


def test_the_logs_say_when_listening_starts_and_ends_and_nothing_of_the_content(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    with harness.fresh_listen() as ws:
        send(harness, ws, [LOUD_BLOCK] + [VOICE_BLOCK] * 15 + [SILENT_BLOCK] * 30)
        for _ in range(3):
            ws.receive_json()

    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name.startswith(("jarvis.api.listen_ws", "jarvis.voice"))
    ]
    allowed = re.compile(
        r"^(voice listening started|voice listening ended|voice order ended: (silence|limit)"
        r"|wake word ready|voice listening ended: the page left)$"
    )
    assert "voice listening started" in messages
    assert "voice order ended: silence" in messages
    assert all(allowed.match(message) for message in messages), messages
