"""The speech engines behind the voice service (plan phase 6, feature 1).

``SpeechToText`` and ``TextToSpeech`` are the contracts. ``WhisperSTT`` and ``KokoroTTS`` wrap the
real models through the small surface they use, so tests can give them stubs. ``FakeSTT`` and
``FakeTTS`` are the engines of ``JARVIS_VOICE=fake`` (tests and e2e). The real models are built
in ``factory.py``. Nothing here logs text or audio.
"""

from collections.abc import Iterable
from typing import Any, Protocol

import numpy as np

FAKE_TRANSCRIPT = "open my mail for today"
FAKE_TTS_RATE = 24000
FAKE_SECONDS_PER_CHARACTER = 0.05
FAKE_MIN_SECONDS = 0.2


class SpeechToText(Protocol):
    def transcribe(self, pcm16k: np.ndarray) -> str:
        """The text of 16 kHz mono float samples. An empty string if there is no speech."""
        ...


class TextToSpeech(Protocol):
    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        """Float samples in [-1, 1] and their sample rate."""
        ...


class _Segment(Protocol):
    text: str


class WhisperLike(Protocol):
    """The part of ``faster_whisper.WhisperModel`` the service uses."""

    def transcribe(
        self,
        audio: Any,
        *,
        language: str | None,
        beam_size: int,
        vad_filter: bool,
    ) -> tuple[Iterable[_Segment], object]: ...


class KokoroLike(Protocol):
    """The part of ``kokoro_onnx.Kokoro`` the service uses."""

    def create(
        self, text: str, *, voice: str, speed: float, lang: str
    ) -> tuple[np.ndarray, int]: ...


class WhisperSTT:
    """faster-whisper: int8 on CPU, greedy decoding, voice activity filter (D-035)."""

    def __init__(self, model: WhisperLike, *, language: str) -> None:
        self._model = model
        self._language = language

    def transcribe(self, pcm16k: np.ndarray) -> str:
        segments, _info = self._model.transcribe(
            pcm16k, language=self._language, beam_size=1, vad_filter=True
        )
        pieces = (segment.text.strip() for segment in segments)
        return " ".join(piece for piece in pieces if piece)


class KokoroTTS:
    """kokoro-onnx with the configured voice, speed and language (D-051)."""

    def __init__(self, model: KokoroLike, *, voice: str, speed: float, lang: str) -> None:
        self._model = model
        self._voice = voice
        self._speed = speed
        self._lang = lang

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        samples, rate = self._model.create(
            text, voice=self._voice, speed=self._speed, lang=self._lang
        )
        return np.asarray(samples, dtype=np.float32), int(rate)


class FakeSTT:
    """Always answers the same sentence, whatever the audio is."""

    def transcribe(self, pcm16k: np.ndarray) -> str:
        return FAKE_TRANSCRIPT


class FakeTTS:
    """A silent signal as long as the text: a valid WAV of positive duration."""

    def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        seconds = max(FAKE_MIN_SECONDS, len(text) * FAKE_SECONDS_PER_CHARACTER)
        return np.zeros(int(seconds * FAKE_TTS_RATE), dtype=np.float32), FAKE_TTS_RATE
