"""``WS /voice/listen?ticket=`` or ``?token=``: the page sends the microphone and the server says
when the phrase, the order and its end happen (plan 6B, § 5).

Admission is the same as ``/ws`` (``admitted`` in ``ws.py``, D-046, D-063): a refused handshake
closes with 1008 before ``accept``. The page sends:

- binary messages of exactly 2560 bytes: 1280 PCM16 little-endian mono samples at 16 kHz (80 ms);
- text messages ``{"type": "listen"}`` (an order without the phrase) and ``{"type": "idle"}``.

The server sends JSON: ``{"type": "wake"}``, ``{"type": "speech_start"}``,
``{"type": "speech_end", "reason": "silence" | "limit"}`` and ``{"type": "no_speech"}``.

Close codes: 1003 for a block or a text message that is not valid; 1008 for audio far above real
time (a burst of 5 s is allowed); 1011 when the model fails (only this session closes); 1013 when
the wake word is not ready; 4001 when a newer session takes over (the newer one wins). A session
is never cancelled: the newer one sets its ``taken_over`` event and this one closes itself.

Nothing here keeps or logs audio, scores or tickets. The inference runs in a worker thread, so the
event loop and the other routes are not held up.
"""

import asyncio
import json
import logging
import time
from contextlib import suppress
from typing import Any

import numpy as np
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from starlette.types import Message

from jarvis.api.state import get_services
from jarvis.api.ws import admitted
from jarvis.voice.listening import Listener, ListenEvent
from jarvis.voice.wake import BLOCK_BYTES, BLOCK_SAMPLES, RATE
from jarvis.voice.wake_service import ListenClaim, WakeNotReadyError

logger = logging.getLogger(__name__)

WS_POLICY_VIOLATION = 1008
WS_INVALID_DATA = 1003
WS_MODEL_FAILED = 1011
WS_UNAVAILABLE = 1013
WS_REPLACED = 4001
BLOCK_SECONDS = BLOCK_SAMPLES / RATE
BURST_SECONDS = 5.0
MAX_TEXT_BYTES = 256
COMMANDS = frozenset({"listen", "idle"})

router = APIRouter()


class _Close(Exception):
    """A protocol error or a failure of the session: the route closes with ``code``."""

    def __init__(self, code: int) -> None:
        super().__init__(code)
        self.code = code


@router.websocket("/voice/listen")
async def listen_socket(
    websocket: WebSocket, token: str | None = None, ticket: str | None = None
) -> None:
    services = get_services(websocket)
    if not admitted(services, token, ticket):
        await websocket.close(code=WS_POLICY_VIOLATION)
        return
    await websocket.accept()

    wake = services.wake
    if wake.status != "ready":
        await _close_quietly(websocket, WS_UNAVAILABLE)
        return
    claim = wake.claim()
    try:
        listener = wake.new_listener()
        logger.info("voice listening started")
        await _serve(websocket, listener, claim)
        logger.info("voice listening ended")
    except _Close as close:
        logger.info("voice listening closed: %d", close.code)
        await _close_quietly(websocket, close.code)
    except WakeNotReadyError:
        await _close_quietly(websocket, WS_UNAVAILABLE)
    except (WebSocketDisconnect, RuntimeError):
        # The page went away, possibly in the middle of a block: nothing else to do.
        logger.info("voice listening ended: the page left")
    finally:
        wake.release(claim)


async def _serve(websocket: WebSocket, listener: Listener, claim: ListenClaim) -> None:
    """Reads until the page leaves. Returns on a clean disconnect; raises ``_Close`` otherwise."""
    # Seconds of audio above real time. It never goes below zero: a quiet time gives no credit.
    ahead = 0.0
    last = time.monotonic()
    while True:
        message = await _receive(websocket, claim)
        if message["type"] == "websocket.disconnect":
            return
        data = message.get("bytes")
        text = message.get("text")
        if data is not None:
            if len(data) != BLOCK_BYTES:
                raise _Close(WS_INVALID_DATA)
            now = time.monotonic()
            ahead = max(0.0, ahead - (now - last)) + BLOCK_SECONDS
            last = now
            if ahead > BURST_SECONDS:
                raise _Close(WS_POLICY_VIOLATION)
            events = await _feed(listener, np.frombuffer(data, dtype="<i2"))
        elif text is not None:
            command = _command(text)
            if command is None:
                raise _Close(WS_INVALID_DATA)
            events = listener.listen() if command == "listen" else listener.idle()
        else:
            raise _Close(WS_INVALID_DATA)
        for event in events:
            await websocket.send_json(_payload(event))
            if event.type == "speech_end":
                logger.info("voice order ended: %s", event.reason)


async def _receive(websocket: WebSocket, claim: ListenClaim) -> Message:
    """The next message from the page, or ``_Close`` when a newer session takes the slot."""
    receive = asyncio.ensure_future(websocket.receive())
    taken = asyncio.ensure_future(claim.taken_over.wait())
    try:
        await asyncio.wait({receive, taken}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        taken.cancel()
    if receive.done():
        return receive.result()
    receive.cancel()
    raise _Close(WS_REPLACED)


async def _feed(listener: Listener, block: np.ndarray) -> list[ListenEvent]:
    """The inference of one block, in a worker thread. A model failure closes only this session."""
    try:
        return await asyncio.to_thread(listener.feed, block)
    except Exception as exc:
        # The exception text can hold the input, so only its name is logged (D-050).
        logger.warning("voice listening failed: %s", type(exc).__name__)
        raise _Close(WS_MODEL_FAILED) from None


def _command(text: str) -> str | None:
    """``listen`` or ``idle`` from a JSON object with that single key; None for anything else."""
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        return None
    try:
        parsed: object = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict) or set(parsed) != {"type"}:
        return None
    kind: object = parsed["type"]
    return kind if isinstance(kind, str) and kind in COMMANDS else None


def _payload(event: ListenEvent) -> dict[str, Any]:
    if event.reason is None:
        return {"type": event.type}
    return {"type": event.type, "reason": event.reason}


async def _close_quietly(websocket: WebSocket, code: int) -> None:
    """Closes the socket; a page that already left needs no close."""
    with suppress(RuntimeError, WebSocketDisconnect):
        await websocket.close(code=code)
