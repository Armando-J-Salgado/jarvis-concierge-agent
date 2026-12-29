"""Speech start and end, counted in samples (plan 6B, § 5).

A ``SpeechDetector`` says whether one frame of 512 samples (32 ms at 16 kHz) is speech. The real
one is Silero VAD, the model faster-whisper already ships; ``FakeSpeechDetector``
(``JARVIS_VOICE=fake``) uses the loudness. ``VoiceFrames`` cuts the blocks of the page into frames
and keeps the rest for the next block. ``SpeechEndpoint`` counts the frames: a start after
240 ms of voice in a row, an end after the configured silence. Nothing here keeps audio or
scores once a frame is judged.
"""

from typing import Any, Literal, Protocol

import numpy as np

RATE = 16_000
FRAME_SAMPLES = 512
MIN_SPEECH_SAMPLES = 3840  # 240 ms
INT16_SCALE = 32768.0
SILERO_CONTEXT = 64
SILERO_STATE_SHAPE = (1, 1, 128)
SPEECH_PROBABILITY = 0.5
FAKE_SPEECH_RMS = 0.01

SpeechEdge = Literal["speech_start", "speech_end"]


class SpeechDetector(Protocol):
    """Judges one frame of 512 float samples in [-1, 1]. Keeps its own state until ``reset``."""

    def is_speech(self, frame: np.ndarray) -> bool: ...

    def reset(self) -> None: ...


class SileroSpeechDetector:
    """Silero VAD (the ONNX model of faster-whisper), one stream: it keeps the LSTM state."""

    def __init__(self, session: Any) -> None:
        self._session = session
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros(SILERO_STATE_SHAPE, np.float32)
        self._c = np.zeros(SILERO_STATE_SHAPE, np.float32)
        self._context = np.zeros(SILERO_CONTEXT, np.float32)

    def is_speech(self, frame: np.ndarray) -> bool:
        if frame.shape != (FRAME_SAMPLES,):
            raise ValueError("a frame has 512 samples")
        window = np.concatenate([self._context, frame]).reshape(1, -1).astype(np.float32)
        output, self._h, self._c = self._session.run(
            None, {"input": window, "h": self._h, "c": self._c}
        )
        self._context = frame[-SILERO_CONTEXT:].astype(np.float32, copy=True)
        return float(np.asarray(output).reshape(-1)[0]) >= SPEECH_PROBABILITY


class FakeSpeechDetector:
    """Voice is a frame with a loudness of at least 0.01 RMS. No state."""

    def is_speech(self, frame: np.ndarray) -> bool:
        return float(np.sqrt(np.mean(np.square(frame)))) >= FAKE_SPEECH_RMS

    def reset(self) -> None:
        return None


class VoiceFrames:
    """Cuts the int16 blocks of the page into whole frames and judges each one.

    The samples that do not fill a frame wait for the next block, so the frames of a stream
    never depend on how the page cut it.
    """

    def __init__(self, detector: SpeechDetector) -> None:
        self._detector = detector
        self._rest = np.zeros(0, np.float32)

    def push(self, block: np.ndarray) -> list[bool]:
        samples = np.concatenate([self._rest, block.astype(np.float32) / INT16_SCALE])
        whole = len(samples) // FRAME_SAMPLES * FRAME_SAMPLES
        flags = [
            self._detector.is_speech(samples[start : start + FRAME_SAMPLES])
            for start in range(0, whole, FRAME_SAMPLES)
        ]
        self._rest = samples[whole:]
        return flags

    def reset(self) -> None:
        self._rest = np.zeros(0, np.float32)
        self._detector.reset()


class SpeechEndpoint:
    """Counts voiced and silent samples, one frame at a time.

    ``reset(ignore_samples=...)`` starts a new count; the first ``ignore_samples`` never count as
    voice (plan § 5: the end of "Jarvis" is not the order). A start needs ``min_speech_samples`` of
    voice in a row; an end needs ``silence_samples`` of silence after the start.
    """

    def __init__(
        self, *, silence_samples: int, min_speech_samples: int = MIN_SPEECH_SAMPLES
    ) -> None:
        self._silence_limit = silence_samples
        self._speech_limit = min_speech_samples
        self._speaking = False
        self._voiced = 0
        self._silence = 0
        self._ignore = 0

    @property
    def speaking(self) -> bool:
        return self._speaking

    def reset(self, *, ignore_samples: int = 0) -> None:
        self._speaking = False
        self._voiced = 0
        self._silence = 0
        self._ignore = ignore_samples

    def push(self, voiced: bool) -> SpeechEdge | None:
        """Counts one frame. Returns the edge it causes, if any."""
        if self._ignore > 0:
            self._ignore -= FRAME_SAMPLES
            voiced = False
        if not self._speaking:
            if not voiced:
                self._voiced = 0
                return None
            self._voiced += FRAME_SAMPLES
            if self._voiced < self._speech_limit:
                return None
            self._speaking = True
            self._silence = 0
            return "speech_start"
        if voiced:
            self._silence = 0
            return None
        self._silence += FRAME_SAMPLES
        if self._silence < self._silence_limit:
            return None
        self._speaking = False
        return "speech_end"
