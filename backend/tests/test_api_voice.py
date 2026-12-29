"""The voice routes (plan phase 6, feature 1): token, status, WAV limits, text limits, the states
(loading, models missing), engine errors that keep the server up, and no content in the logs."""

import asyncio
import io
import json
import logging
import threading
import wave
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
import soundfile
from fastapi import FastAPI
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.api.app import create_app
from jarvis.api.state import Services
from jarvis.voice.engines import FAKE_TRANSCRIPT, FakeSTT, FakeTTS

MIB = 1024 * 1024
WAV = "audio/wav"


def _wav(seconds: float, *, rate: int = 16000, channels: int = 1) -> bytes:
    frames = int(seconds * rate)
    tone = (np.sin(np.linspace(0, 40 * np.pi, frames * channels)) * 8000).astype("<i2")
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as writer:
        writer.setnchannels(channels)
        writer.setsampwidth(2)
        writer.setframerate(rate)
        writer.writeframes(tone.tobytes())
    return buffer.getvalue()


def _services(app: FastAPI) -> Services:
    services: Services = app.state.services
    return services


def _auth(app: FastAPI) -> dict[str, str]:
    return {AUTH_HEADER: _services(app).token}


@pytest.fixture
async def running(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(make_settings(tmp_path))
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(_services(app).voice.wait_loaded(), timeout=5)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


async def test_status_is_ready_with_the_configured_voice(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.get("/voice", headers=_auth(app))

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "reason": None,
        "voice": "am_liam",
        "speed": 0.9,
        "wake": "ready",
        "wake_follow_up_ms": 6000,
    }


async def test_the_voice_routes_need_the_token(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    _app, client = running
    wrong = {AUTH_HEADER: "wrong"}

    assert (await client.get("/voice")).status_code == 401
    assert (await client.get("/voice", headers=wrong)).status_code == 401
    speak = await client.post("/voice/speak", json={"text": "Hola"})
    assert speak.status_code == 401
    transcribe = await client.post(
        "/voice/transcribe", content=_wav(1), headers={"content-type": WAV}
    )
    assert transcribe.status_code == 401


async def test_a_valid_wav_is_transcribed_to_the_fake_text(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.post(
        "/voice/transcribe", content=_wav(1.0), headers={**_auth(app), "content-type": WAV}
    )

    assert response.status_code == 200
    assert response.json() == {"text": FAKE_TRANSCRIPT}


async def test_a_48k_stereo_wav_is_accepted(running: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = running

    response = await client.post(
        "/voice/transcribe",
        content=_wav(2.0, rate=48000, channels=2),
        headers={**_auth(app), "content-type": WAV},
    )

    assert response.status_code == 200


async def test_speak_returns_a_24k_riff_wav(running: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = running

    response = await client.post("/voice/speak", json={"text": "Buenos días."}, headers=_auth(app))

    assert response.status_code == 200
    assert response.headers["content-type"] == WAV
    assert response.content[:4] == b"RIFF"
    info = soundfile.info(io.BytesIO(response.content))
    assert info.samplerate == 24000
    assert info.duration > 0


async def test_two_mib_of_audio_is_413_with_a_content_length(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.post(
        "/voice/transcribe", content=b"0" * (2 * MIB), headers={**_auth(app), "content-type": WAV}
    )

    assert response.status_code == 413
    assert response.json() == {"detail": {"code": "audio_too_large"}}


async def test_two_mib_streamed_without_a_length_is_413(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(4):
            yield b"0" * (MIB // 2)

    response = await client.post(
        "/voice/transcribe", content=chunks(), headers={**_auth(app), "content-type": WAV}
    )

    assert response.status_code == 413
    assert response.json() == {"detail": {"code": "audio_too_large"}}


async def test_thirty_one_seconds_is_413(running: tuple[FastAPI, httpx.AsyncClient]) -> None:
    app, client = running

    response = await client.post(
        "/voice/transcribe", content=_wav(31.0), headers={**_auth(app), "content-type": WAV}
    )

    assert response.status_code == 413
    assert response.json() == {"detail": {"code": "audio_too_large"}}


@pytest.mark.parametrize(
    ("body", "content_type"),
    [
        (b"hello, this is not a wav", WAV),
        (_wav(1.0), "application/json"),
        (b"", WAV),
    ],
)
async def test_bytes_that_are_not_a_wav_are_400(
    running: tuple[FastAPI, httpx.AsyncClient], body: bytes, content_type: str
) -> None:
    app, client = running

    response = await client.post(
        "/voice/transcribe", content=body, headers={**_auth(app), "content-type": content_type}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_audio"}}


def _speak_text(text: str) -> dict[str, Any]:
    return {"text": text}


@pytest.mark.parametrize("text", ["", "   ", "a" * 601, "con\ncontrol", "bell\x07"])
async def test_invalid_speech_text_is_400(
    running: tuple[FastAPI, httpx.AsyncClient], text: str
) -> None:
    app, client = running

    response = await client.post("/voice/speak", json=_speak_text(text), headers=_auth(app))

    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_text"}}


async def test_six_hundred_characters_are_accepted(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.post("/voice/speak", json=_speak_text("a" * 600), headers=_auth(app))

    assert response.status_code == 200


@pytest.mark.parametrize("raw", [b"not json", b'["a"]', b'{"text": 5}', b'{"text": "x", "x": 1}'])
async def test_a_malformed_speech_body_is_400(
    running: tuple[FastAPI, httpx.AsyncClient], raw: bytes
) -> None:
    app, client = running

    response = await client.post(
        "/voice/speak",
        content=raw,
        headers={**_auth(app), "content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_text"}}


async def test_a_lone_surrogate_in_the_speech_text_is_400_and_does_not_echo_it(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.post(
        "/voice/speak",
        content=b'{"text": "lone \\ud800 surrogate"}',
        headers={**_auth(app), "content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_text"}}
    assert "surrogate" not in response.text


async def test_a_deeply_nested_speech_body_is_400_and_does_not_echo_it(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running

    response = await client.post(
        "/voice/speak",
        content=b"[" * 8000,
        headers={**_auth(app), "content-type": "application/json"},
    )

    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_text"}}
    assert "[[[" not in response.text


async def test_an_oversized_speech_body_is_400_without_being_read_whole(
    running: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = running
    body = json.dumps({"text": "x" * 100000}).encode("utf-8")

    response = await client.post(
        "/voice/speak", content=body, headers={**_auth(app), "content-type": "application/json"}
    )

    assert response.status_code == 400
    assert response.json() == {"detail": {"code": "invalid_text"}}


async def test_loading_answers_503_with_the_status(tmp_path: Path) -> None:
    gate = threading.Event()

    def slow_loader() -> tuple[FakeSTT, FakeTTS]:
        gate.wait(timeout=5)
        return FakeSTT(), FakeTTS()

    app = create_app(make_settings(tmp_path), voice_loader=slow_loader)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            status = await client.get("/voice", headers=_auth(app))
            assert status.json()["status"] == "loading"

            transcribe = await client.post(
                "/voice/transcribe", content=_wav(1), headers={**_auth(app), "content-type": WAV}
            )
            speak = await client.post("/voice/speak", json={"text": "Hola"}, headers=_auth(app))

            assert transcribe.status_code == 503
            assert transcribe.json() == {"detail": {"code": "voice_not_ready", "status": "loading"}}
            assert speak.status_code == 503
            assert speak.json() == {"detail": {"code": "voice_not_ready", "status": "loading"}}

            gate.set()
            await asyncio.wait_for(_services(app).voice.wait_loaded(), timeout=5)
            assert (await client.get("/voice", headers=_auth(app))).json()["status"] == "ready"


async def test_missing_models_keep_the_server_up_and_answer_503(tmp_path: Path) -> None:
    models = tmp_path / "empty-models"
    models.mkdir()
    base = make_settings(tmp_path)
    settings = base.model_copy(update={"voice": "real", "models_dir": models})
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(_services(app).voice.wait_loaded(), timeout=5)
        await asyncio.wait_for(_services(app).wake.wait_loaded(), timeout=5)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            status = await client.get("/voice", headers=_auth(app))
            assert status.json() == {
                "status": "unavailable",
                "reason": "models_missing",
                "voice": "am_liam",
                "speed": 0.9,
                "wake": "unavailable",
                "wake_follow_up_ms": 6000,
            }
            speak = await client.post("/voice/speak", json={"text": "Hola"}, headers=_auth(app))
            assert speak.status_code == 503
            assert speak.json() == {"detail": {"code": "voice_not_ready", "status": "unavailable"}}
            assert (await client.get("/health")).status_code == 200


async def test_an_engine_error_is_500_and_the_next_request_works(tmp_path: Path) -> None:
    class _FailingOnce(FakeSTT):
        calls = 0

        def transcribe(self, pcm16k: np.ndarray) -> str:
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("engine exploded")
            return FAKE_TRANSCRIPT

    app = create_app(make_settings(tmp_path), voice_loader=lambda: (_FailingOnce(), FakeTTS()))
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(_services(app).voice.wait_loaded(), timeout=5)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            body = {**_auth(app), "content-type": WAV}
            first = await client.post("/voice/transcribe", content=_wav(1), headers=body)
            second = await client.post("/voice/transcribe", content=_wav(1), headers=body)

    assert first.status_code == 500
    assert first.json() == {"detail": {"code": "voice_error"}}
    assert second.status_code == 200


async def test_the_logs_never_carry_the_text_or_the_audio(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    heard_phrase = "ZEBRA PHRASE HEARD"
    spoken_phrase = "ZEBRA TEXT SPOKEN"

    class _SecretSTT(FakeSTT):
        def transcribe(self, pcm16k: np.ndarray) -> str:
            return heard_phrase

    app = create_app(make_settings(tmp_path), voice_loader=lambda: (_SecretSTT(), FakeTTS()))
    caplog.set_level(logging.DEBUG)
    async with app.router.lifespan_context(app):
        await asyncio.wait_for(_services(app).voice.wait_loaded(), timeout=5)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            heard = await client.post(
                "/voice/transcribe",
                content=_wav(1),
                headers={**_auth(app), "content-type": WAV},
            )
            spoken = await client.post(
                "/voice/speak", json={"text": spoken_phrase}, headers=_auth(app)
            )

    assert heard.json() == {"text": heard_phrase}
    assert spoken.status_code == 200
    assert heard_phrase not in caplog.text
    assert spoken_phrase not in caplog.text
