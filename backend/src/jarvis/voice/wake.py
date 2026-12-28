"""The wake word "Hey Jarvis" (plan 6B, D-125): the openWakeWord models run directly with
onnxruntime (the package itself is not installed; see tools/spikes/wake/detector.py).

``WakeDetector`` is the contract: ``score(block) -> float`` for one block of 80 ms (1280 int16
samples at 16 kHz), and ``reset()``. Each stream has its own detector; the three ONNX sessions
are shared (``WakeSessions``). ``FakeWakeDetector`` is the one of ``JARVIS_VOICE=fake``.

Nothing here keeps audio or scores after the block is scored; the only history is the mel and
embedding windows of the model.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import onnxruntime as ort

from jarvis.voice.endpoint import SpeechDetector

RATE = 16_000
BLOCK_SAMPLES = 1280  # 80 ms
BLOCK_BYTES = BLOCK_SAMPLES * 2
MEL_CONTEXT = 480  # samples kept before each block, so the spectrogram frames join
MEL_WINDOW = 76
MEL_BINS = 32
EMBEDDING_SIZE = 96
WARM_UP_BLOCKS = 5  # the first scores come from an empty history
FAKE_WAKE_PEAK = 0.5
INT16_SCALE = 32768.0


class WakeDetector(Protocol):
    def score(self, block: np.ndarray) -> float:
        """A score from 0 to 1 for one block of int16 samples."""
        ...

    def reset(self) -> None: ...


def open_session(path: Path) -> ort.InferenceSession:
    """An ONNX session on one thread, with no spinning while it waits (plan 6B, § 5)."""
    options = ort.SessionOptions()
    options.inter_op_num_threads = 1
    options.intra_op_num_threads = 1
    options.add_session_config_entry("session.intra_op.allow_spinning", "0")
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


@dataclass(frozen=True)
class WakeSessions:
    """The three models of openWakeWord v0.5.1, shared by every stream."""

    melspectrogram: ort.InferenceSession
    embedding: ort.InferenceSession
    wake: ort.InferenceSession


class OpenWakeWordDetector:
    """The "Hey Jarvis" model, one stream. Constants and steps are the spike's (plan 6B, § 4)."""

    def __init__(self, sessions: WakeSessions) -> None:
        self._mel = sessions.melspectrogram
        self._embedding = sessions.embedding
        self._wake = sessions.wake
        self._frames = int(sessions.wake.get_inputs()[0].shape[1])
        self.reset()

    def reset(self) -> None:
        self._tail = np.zeros(MEL_CONTEXT, np.float32)
        self._mels = np.ones((MEL_WINDOW, MEL_BINS), np.float32)
        self._features = np.zeros((self._frames, EMBEDDING_SIZE), np.float32)
        self._seen = 0

    def score(self, block: np.ndarray) -> float:
        if block.dtype != np.int16 or block.shape != (BLOCK_SAMPLES,):
            raise ValueError("a wake block is 1280 int16 samples")
        audio = np.concatenate([self._tail, block.astype(np.float32)])
        self._tail = audio[-MEL_CONTEXT:]
        mel = _run(self._mel, audio[None, :]).reshape(-1, MEL_BINS) / 10 + 2
        self._mels = np.concatenate([self._mels, mel])[-MEL_WINDOW:]
        feature = _run(self._embedding, self._mels[None, :, :, None]).reshape(1, EMBEDDING_SIZE)
        self._features = np.concatenate([self._features, feature])[-self._frames :]
        self._seen += 1
        score = float(_run(self._wake, self._features[None]).reshape(-1)[0])
        return 0.0 if self._seen <= WARM_UP_BLOCKS else score


def _run(session: ort.InferenceSession, data: np.ndarray) -> np.ndarray:
    name = session.get_inputs()[0].name
    outputs: Any = session.run(None, {name: data.astype(np.float32)})
    return np.asarray(outputs[0])


class FakeWakeDetector:
    """Scores 1.0 on a block whose peak is at least 0.5 after a quieter one; 0.0 otherwise."""

    def __init__(self) -> None:
        self._loud_before = False

    def score(self, block: np.ndarray) -> float:
        loud = float(np.max(np.abs(block.astype(np.float32)))) / INT16_SCALE >= FAKE_WAKE_PEAK
        hit = loud and not self._loud_before
        self._loud_before = loud
        return 1.0 if hit else 0.0

    def reset(self) -> None:
        self._loud_before = False


@dataclass(frozen=True)
class WakeEngines:
    """What the wake service needs from a load: a factory per stream for each detector."""

    detector: Callable[[], WakeDetector]
    speech: Callable[[], SpeechDetector]
