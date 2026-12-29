"""Speech start and end in samples (plan 6B, § 5): the frames, the fake detector, the counts."""

import numpy as np
import pytest

from jarvis.voice.endpoint import (
    FRAME_SAMPLES,
    FakeSpeechDetector,
    SpeechEndpoint,
    VoiceFrames,
)

RATE = 16000
BLOCK = 1280
SILENCE_1500_MS = 24000


def _tone(samples: int, amplitude: float = 0.3) -> np.ndarray:
    return np.full(samples, int(amplitude * 32767), dtype=np.int16)


def _quiet(samples: int) -> np.ndarray:
    return np.zeros(samples, dtype=np.int16)


class _Recorder:
    """A detector that answers from a script, one answer per frame."""

    def __init__(self, answers: list[bool]) -> None:
        self._answers = iter(answers)
        self.resets = 0

    def is_speech(self, frame: np.ndarray) -> bool:
        assert frame.shape == (FRAME_SAMPLES,)
        return next(self._answers)

    def reset(self) -> None:
        self.resets += 1


def test_fake_detector_hears_voice_above_the_rms_threshold() -> None:
    detector = FakeSpeechDetector()

    assert detector.is_speech(np.full(FRAME_SAMPLES, 0.05, dtype=np.float32))
    assert not detector.is_speech(np.full(FRAME_SAMPLES, 0.002, dtype=np.float32))


def test_voice_frames_cut_blocks_into_whole_frames_and_keep_the_rest() -> None:
    frames = VoiceFrames(_Recorder([True] * 100))

    first = frames.push(_tone(BLOCK))  # 1280 samples: 2 frames and 256 left over
    second = frames.push(_tone(BLOCK))  # 256 + 1280 = 1536: 3 frames, nothing left

    assert len(first) == 2
    assert len(second) == 3


def test_voice_frames_pass_the_normalised_samples_to_the_detector() -> None:
    seen: list[np.ndarray] = []

    class _Spy(_Recorder):
        def is_speech(self, frame: np.ndarray) -> bool:
            seen.append(frame)
            return False

    VoiceFrames(_Spy([])).push(_tone(FRAME_SAMPLES, amplitude=0.5))

    assert seen[0].dtype == np.float32
    assert float(seen[0][0]) == pytest.approx(0.5, abs=1e-3)


def test_voice_frames_reset_the_detector_and_drop_the_rest() -> None:
    detector = _Recorder([True] * 10)
    frames = VoiceFrames(detector)
    frames.push(_tone(BLOCK))

    frames.reset()

    assert detector.resets == 1
    assert len(frames.push(_tone(FRAME_SAMPLES))) == 1


def test_start_needs_240_ms_of_voice_in_a_row() -> None:
    endpoint = SpeechEndpoint(silence_samples=SILENCE_1500_MS)
    endpoint.reset()
    edges = [endpoint.push(True) for _ in range(7)]  # 7 frames = 224 ms
    edge = endpoint.push(True)  # 8 frames = 256 ms

    assert all(edge is None for edge in edges)
    assert edge == "speech_start"
    assert endpoint.speaking


def test_a_short_gap_restarts_the_voice_count() -> None:
    endpoint = SpeechEndpoint(silence_samples=SILENCE_1500_MS)
    endpoint.reset()
    for _ in range(7):
        endpoint.push(True)
    endpoint.push(False)

    assert all(endpoint.push(True) is None for _ in range(7))
    assert not endpoint.speaking


def test_end_comes_after_silence_ms_of_silence() -> None:
    endpoint = SpeechEndpoint(silence_samples=SILENCE_1500_MS)
    endpoint.reset()
    for _ in range(8):
        endpoint.push(True)
    silent_frames = [endpoint.push(False) for _ in range(47)]  # 46 * 512 < 24000 <= 47 * 512

    assert all(edge is None for edge in silent_frames[:-1])
    assert silent_frames[-1] == "speech_end"


def test_voice_resets_the_silence_count() -> None:
    endpoint = SpeechEndpoint(silence_samples=SILENCE_1500_MS)
    endpoint.reset()
    for _ in range(8):
        endpoint.push(True)
    for _ in range(40):
        endpoint.push(False)
    endpoint.push(True)

    assert all(endpoint.push(False) is None for _ in range(40))


def test_ignored_samples_never_count_as_voice() -> None:
    endpoint = SpeechEndpoint(silence_samples=SILENCE_1500_MS)
    endpoint.reset(ignore_samples=10 * FRAME_SAMPLES)  # 320 ms

    edges = [endpoint.push(True) for _ in range(10)]
    after = [endpoint.push(True) for _ in range(7)]

    assert all(edge is None for edge in edges)
    assert all(edge is None for edge in after)
    assert endpoint.push(True) == "speech_start"


def test_reset_forgets_the_previous_utterance() -> None:
    endpoint = SpeechEndpoint(silence_samples=SILENCE_1500_MS)
    endpoint.reset()
    for _ in range(8):
        endpoint.push(True)

    endpoint.reset()

    assert not endpoint.speaking
    assert all(endpoint.push(True) is None for _ in range(7))
