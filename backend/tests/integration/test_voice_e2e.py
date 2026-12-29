"""The voice backend end to end (plan phase 6, feature 1): the real server (``create_app``) with
the fake engines (``JARVIS_VOICE=fake``), the models loaded in the background, and the three
routes with the token. The text it transcribes is the fixed fake sentence; nothing is read from a
connector, a model file or the real ``data/`` folder.

Marked ``integration``: ``uv run pytest -m integration tests/integration/test_voice_e2e.py``.
"""

import asyncio
import io
import wave
from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import numpy as np
import pytest
import soundfile
from fastapi import FastAPI
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.voice.engines import FAKE_TRANSCRIPT

pytestmark = pytest.mark.integration

WAV = "audio/wav"


def _wav(seconds: float) -> bytes:
    frames = int(seconds * 16000)
    tone = (np.sin(np.linspace(0, 20 * np.pi, frames)) * 6000).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(16000)
        writer.writeframes(tone.tobytes())
    return buffer.getvalue()


@pytest.fixture
async def server(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        services: Services = app.state.services
        await asyncio.wait_for(services.voice.wait_loaded(), timeout=5)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


async def test_the_voice_is_ready_after_the_background_load(
    server: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = server
    token = {AUTH_HEADER: app.state.services.token}

    response = await client.get("/voice", headers=token)

    assert response.json() == {
        "status": "ready",
        "reason": None,
        "voice": "am_liam",
        "speed": 0.9,
        "wake": "ready",
        "wake_follow_up_ms": 6000,
    }


async def test_speech_in_then_speech_out(server: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = server
    token = {AUTH_HEADER: app.state.services.token}

    heard = await client.post(
        "/voice/transcribe", content=_wav(2.0), headers={**token, "content-type": WAV}
    )
    spoken = await client.post("/voice/speak", json={"text": "Your mail is ready."}, headers=token)

    assert heard.json() == {"text": FAKE_TRANSCRIPT}
    assert spoken.status_code == 200
    info = soundfile.info(io.BytesIO(spoken.content))
    assert info.samplerate == 24000
    assert info.duration > 0


async def test_the_limits_hold_over_http(server: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = server
    token = {AUTH_HEADER: app.state.services.token}
    wav_headers = {**token, "content-type": WAV}

    too_big = await client.post(
        "/voice/transcribe", content=b"0" * (2 * 1024 * 1024), headers=wav_headers
    )
    too_long = await client.post("/voice/transcribe", content=_wav(31.0), headers=wav_headers)
    not_wav = await client.post("/voice/transcribe", content=b"plain text", headers=wav_headers)
    too_much_text = await client.post("/voice/speak", json={"text": "a" * 601}, headers=token)
    no_token = await client.get("/voice")

    assert too_big.status_code == 413
    assert too_long.status_code == 413
    assert not_wav.status_code == 400
    assert too_much_text.status_code == 400
    assert no_token.status_code == 401
