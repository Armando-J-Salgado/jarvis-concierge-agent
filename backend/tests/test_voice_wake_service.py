"""``WakeService`` (plan 6B, § 5): the background load and its states, the one listening session
(a new claim replaces the old one), and the listeners it builds."""

import asyncio
import logging

import pytest

from jarvis.config.schemas import WakeConfig
from jarvis.voice.endpoint import FakeSpeechDetector
from jarvis.voice.listening import Listener
from jarvis.voice.service import ModelsMissingError
from jarvis.voice.wake import FakeWakeDetector, WakeEngines
from jarvis.voice.wake_service import WakeNotReadyError, WakeService


def _engines_loader() -> WakeEngines:
    return WakeEngines(detector=FakeWakeDetector, speech=FakeSpeechDetector)


async def test_the_service_is_ready_once_the_engines_load() -> None:
    service = WakeService(WakeConfig(), _engines_loader)

    service.start()
    await asyncio.wait_for(service.wait_loaded(), timeout=5)

    assert service.status == "ready"
    assert service.reason is None
    assert isinstance(service.new_listener(), Listener)


async def test_missing_models_make_the_wake_unavailable_with_a_short_reason() -> None:
    def missing() -> WakeEngines:
        raise ModelsMissingError("missing model files: melspectrogram.onnx")

    service = WakeService(WakeConfig(), missing)
    service.start()
    await asyncio.wait_for(service.wait_loaded(), timeout=5)

    assert service.status == "unavailable"
    assert service.reason == "models_missing"
    with pytest.raises(WakeNotReadyError) as raised:
        service.new_listener()
    assert raised.value.status == "unavailable"


async def test_a_failed_load_is_unavailable_and_logs_only_the_exception_name(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def broken() -> WakeEngines:
        raise RuntimeError("secret detail that must not reach the log")

    service = WakeService(WakeConfig(), broken)
    with caplog.at_level(logging.WARNING, logger="jarvis.voice.wake_service"):
        service.start()
        await asyncio.wait_for(service.wait_loaded(), timeout=5)

    assert service.status == "unavailable"
    assert service.reason == "load_failed"
    assert "RuntimeError" in caplog.text
    assert "secret detail" not in caplog.text


async def test_a_new_claim_tells_the_old_session_it_was_taken_over() -> None:
    service = WakeService(WakeConfig(), _engines_loader)
    service.start()
    await asyncio.wait_for(service.wait_loaded(), timeout=5)

    first = service.claim()
    second = service.claim()

    assert first.taken_over.is_set()
    assert not second.taken_over.is_set()


async def test_release_forgets_only_the_current_claim() -> None:
    service = WakeService(WakeConfig(), _engines_loader)
    service.start()
    await asyncio.wait_for(service.wait_loaded(), timeout=5)

    old = service.claim()
    new = service.claim()
    service.release(old)  # a replaced session ends late: it must not clear the new one
    third = service.claim()

    assert new.taken_over.is_set()
    assert not third.taken_over.is_set()


def test_the_service_keeps_the_config_values_the_route_needs() -> None:
    service = WakeService(WakeConfig(follow_up_ms=9000), _engines_loader)

    assert service.follow_up_ms == 9000
