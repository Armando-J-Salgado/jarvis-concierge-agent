"""VoiceService (plan phase 6, feature 1): background load, states with a short reason, one lock
per engine, and errors that do not stop the service. Only fake engines and stubs here."""

import asyncio
import threading
import time

import numpy as np
import pytest

from jarvis.config.schemas import VoiceConfig
from jarvis.voice.engines import FakeSTT, FakeTTS
from jarvis.voice.service import (
    ModelsMissingError,
    VoiceNotReadyError,
    VoiceService,
)

PCM = np.zeros(1600, dtype=np.float32)


def _fake_loader() -> tuple[FakeSTT, FakeTTS]:
    return FakeSTT(), FakeTTS()


async def _started(service: VoiceService) -> None:
    await asyncio.wait_for(service.start(), timeout=5)


async def test_loading_becomes_ready_in_the_background() -> None:
    gate = threading.Event()

    def loader() -> tuple[FakeSTT, FakeTTS]:
        gate.wait(timeout=5)
        return _fake_loader()

    service = VoiceService(VoiceConfig(), loader)
    assert service.status == "loading"
    assert service.reason is None

    task = service.start()
    await asyncio.sleep(0)  # the loader is still waiting on the gate
    assert service.status == "loading"

    gate.set()
    await asyncio.wait_for(task, timeout=5)
    assert service.status == "ready"
    assert service.reason is None


async def test_the_config_is_exposed_as_voice_and_speed() -> None:
    service = VoiceService(VoiceConfig(voice="af_heart", speed=1.5), _fake_loader)

    assert service.voice == "af_heart"
    assert service.speed == 1.5


async def test_missing_models_are_unavailable_with_a_short_reason() -> None:
    def loader() -> tuple[FakeSTT, FakeTTS]:
        raise ModelsMissingError("models/whisper-small/model.bin")

    service = VoiceService(VoiceConfig(), loader)
    await _started(service)

    assert service.status == "unavailable"
    assert service.reason == "models_missing"


async def test_another_load_error_is_unavailable_and_keeps_the_reason_fixed(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def loader() -> tuple[FakeSTT, FakeTTS]:
        raise RuntimeError("secret path C:/private/model.bin")

    service = VoiceService(VoiceConfig(), loader)
    await _started(service)

    assert service.status == "unavailable"
    assert service.reason == "load_failed"
    assert "secret path" not in caplog.text


async def test_transcribe_while_loading_says_so() -> None:
    gate = threading.Event()

    def loader() -> tuple[FakeSTT, FakeTTS]:
        gate.wait(timeout=5)
        return _fake_loader()

    service = VoiceService(VoiceConfig(), loader)
    task = service.start()

    with pytest.raises(VoiceNotReadyError) as raised:
        await service.transcribe(PCM)
    assert raised.value.status == "loading"

    gate.set()
    await asyncio.wait_for(task, timeout=5)


async def test_synthesize_on_unavailable_says_so() -> None:
    def loader() -> tuple[FakeSTT, FakeTTS]:
        raise ModelsMissingError("missing")

    service = VoiceService(VoiceConfig(), loader)
    await _started(service)

    with pytest.raises(VoiceNotReadyError) as raised:
        await service.synthesize("Hola")
    assert raised.value.status == "unavailable"


async def test_ready_service_answers_both_engines() -> None:
    service = VoiceService(VoiceConfig(), _fake_loader)
    await _started(service)

    assert await service.transcribe(PCM) == FakeSTT().transcribe(PCM)
    samples, rate = await service.synthesize("Hola")
    assert rate == 24000
    assert len(samples) > 0


class _SlowSTT:
    """Counts how many transcriptions run at once, and sleeps so overlaps would show."""

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self.active = 0
        self.peak = 0

    def transcribe(self, pcm16k: np.ndarray) -> str:
        with self._guard:
            self.active += 1
            self.peak = max(self.peak, self.active)
        time.sleep(0.05)
        with self._guard:
            self.active -= 1
        return "done"


async def test_a_second_request_waits_for_the_engine_instead_of_failing() -> None:
    stt = _SlowSTT()
    service = VoiceService(VoiceConfig(), lambda: (stt, FakeTTS()))
    await _started(service)

    results = await asyncio.gather(
        service.transcribe(PCM), service.transcribe(PCM), service.transcribe(PCM)
    )

    assert results == ["done", "done", "done"]
    assert stt.peak == 1


async def test_the_two_engines_have_their_own_locks() -> None:
    release = threading.Event()

    class _BlockingSTT:
        def transcribe(self, pcm16k: np.ndarray) -> str:
            release.wait(timeout=5)
            return "late"

    service = VoiceService(VoiceConfig(), lambda: (_BlockingSTT(), FakeTTS()))
    await _started(service)

    pending = asyncio.create_task(service.transcribe(PCM))
    await asyncio.sleep(0.01)
    samples, _rate = await asyncio.wait_for(service.synthesize("Hola"), timeout=2)

    assert len(samples) > 0
    assert not pending.done()
    release.set()
    assert await asyncio.wait_for(pending, timeout=5) == "late"


async def test_an_engine_error_reaches_the_caller_and_the_next_call_works() -> None:
    class _FlakySTT:
        calls = 0

        def transcribe(self, pcm16k: np.ndarray) -> str:
            self.calls += 1
            if self.calls == 1:
                raise OSError("engine broke")
            return "fine"

    service = VoiceService(VoiceConfig(), lambda: (_FlakySTT(), FakeTTS()))
    await _started(service)

    with pytest.raises(OSError):
        await service.transcribe(PCM)
    assert await service.transcribe(PCM) == "fine"
    assert service.status == "ready"


async def test_wait_loaded_returns_once_the_load_has_settled() -> None:
    service = VoiceService(VoiceConfig(), _fake_loader)
    service.start()

    await asyncio.wait_for(service.wait_loaded(), timeout=5)

    assert service.status == "ready"
