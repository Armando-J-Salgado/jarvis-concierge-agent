"""The engine wrappers (plan phase 6, feature 1): the calls made to Whisper and Kokoro, with stub
models, and the fake engines the tests and the e2e use. No model is loaded here."""

from typing import Any

import numpy as np

from jarvis.voice.engines import (
    FAKE_TRANSCRIPT,
    FAKE_TTS_RATE,
    FakeSTT,
    FakeTTS,
    KokoroTTS,
    WhisperSTT,
)


class _Segment:
    def __init__(self, text: str) -> None:
        self.text = text


class StubWhisper:
    def __init__(self, texts: list[str]) -> None:
        self.texts = texts
        self.calls: list[dict[str, Any]] = []

    def transcribe(self, audio: np.ndarray, **kwargs: Any) -> tuple[list[_Segment], object]:
        self.calls.append({"audio_len": len(audio), **kwargs})
        return [_Segment(text) for text in self.texts], object()


class StubKokoro:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def create(self, text: str, **kwargs: Any) -> tuple[np.ndarray, int]:
        self.calls.append({"text": text, **kwargs})
        return np.zeros(480, dtype=np.float32), 24000


def test_whisper_is_called_with_the_plan_settings_and_joins_the_segments() -> None:
    stub = StubWhisper([" Open my mail. ", "  Then the calendar "])
    stt = WhisperSTT(stub, language="en")

    text = stt.transcribe(np.zeros(16000, dtype=np.float32))

    assert text == "Open my mail. Then the calendar"
    assert stub.calls == [
        {"audio_len": 16000, "language": "en", "beam_size": 1, "vad_filter": True}
    ]


def test_whisper_with_no_speech_returns_an_empty_text() -> None:
    stt = WhisperSTT(StubWhisper([]), language="en")

    assert stt.transcribe(np.zeros(16000, dtype=np.float32)) == ""


def test_kokoro_is_called_with_the_voice_speed_and_language() -> None:
    stub = StubKokoro()
    tts = KokoroTTS(stub, voice="am_liam", speed=1.25, lang="en-us")

    samples, rate = tts.synthesize("Good morning.")

    assert rate == 24000
    assert len(samples) == 480
    assert stub.calls == [
        {"text": "Good morning.", "voice": "am_liam", "speed": 1.25, "lang": "en-us"}
    ]


def test_fake_stt_returns_the_fixed_transcript() -> None:
    assert FakeSTT().transcribe(np.zeros(1600, dtype=np.float32)) == FAKE_TRANSCRIPT
    assert FAKE_TRANSCRIPT


def test_fake_tts_returns_a_positive_float_signal_at_24k() -> None:
    samples, rate = FakeTTS().synthesize("Hola")

    assert rate == FAKE_TTS_RATE == 24000
    assert samples.dtype == np.float32
    assert len(samples) > 0
