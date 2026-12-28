"""Throwaway spike: the openWakeWord models run directly with onnxruntime (plan phase 6B, step 1).

Audio goes in as int16 mono at 16 kHz, in blocks of 80 ms; each block gives a score from 0 to 1.
"""

from pathlib import Path

import numpy as np
import onnxruntime as ort

RATE = 16_000
BLOCK = 1280
MEL_CONTEXT = 480  # samples kept before each block, so the spectrogram frames join
MEL_WINDOW = 76
WARM_UP = 5  # the first scores come from an empty history


def _session(path: Path) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.inter_op_num_threads = 1
    options.intra_op_num_threads = 1
    return ort.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])


class Detector:
    def __init__(self, folder: Path, model: str = "hey_jarvis_v0.1") -> None:
        self._mel = _session(folder / "melspectrogram.onnx")
        self._embedding = _session(folder / "embedding_model.onnx")
        self._wake = _session(folder / f"{model}.onnx")
        self._frames = self._wake.get_inputs()[0].shape[1]
        self.reset()

    def reset(self) -> None:
        self._tail = np.zeros(MEL_CONTEXT, np.float32)
        self._mels = np.ones((MEL_WINDOW, 32), np.float32)
        self._features = np.zeros((self._frames, 96), np.float32)
        self._seen = 0

    def score(self, block: np.ndarray) -> float:
        assert block.dtype == np.int16 and len(block) == BLOCK
        audio = np.concatenate([self._tail, block.astype(np.float32)])
        self._tail = audio[-MEL_CONTEXT:]
        mel = self._run(self._mel, audio[None, :]).reshape(-1, 32) / 10 + 2
        self._mels = np.concatenate([self._mels, mel])[-MEL_WINDOW:]
        feature = self._run(self._embedding, self._mels[None, :, :, None]).reshape(1, 96)
        self._features = np.concatenate([self._features, feature])[-self._frames :]
        self._seen += 1
        score = float(self._run(self._wake, self._features[None]).reshape(-1)[0])
        return 0.0 if self._seen <= WARM_UP else score

    @staticmethod
    def _run(session: ort.InferenceSession, data: np.ndarray) -> np.ndarray:
        name = session.get_inputs()[0].name
        return np.asarray(session.run(None, {name: data.astype(np.float32)})[0])
