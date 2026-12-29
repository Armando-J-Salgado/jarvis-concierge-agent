"""The wake word detector (plan 6B, § 5): the fake's rule, the real models' contract and the
sessions' thread settings. The real-model tests run only when the files are in models/wake/."""

from pathlib import Path

import numpy as np
import pytest

from jarvis.voice.wake import (
    BLOCK_SAMPLES,
    FakeWakeDetector,
    OpenWakeWordDetector,
    WakeSessions,
    open_session,
)

REPO = Path(__file__).resolve().parents[2]
WAKE_FOLDER = REPO / "models" / "wake"
REAL_FILES = ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx")
HAS_REAL_MODELS = all((WAKE_FOLDER / name).is_file() for name in REAL_FILES)


def _block(peak: float) -> np.ndarray:
    return np.full(BLOCK_SAMPLES, int(peak * 32767), dtype=np.int16)


def test_fake_scores_a_loud_block_after_a_quiet_one() -> None:
    detector = FakeWakeDetector()

    scores = [detector.score(_block(0.1)), detector.score(_block(0.6))]

    assert scores == [0.0, 1.0]


def test_fake_does_not_repeat_while_the_sound_stays_loud() -> None:
    detector = FakeWakeDetector()

    scores = [detector.score(_block(0.1)), detector.score(_block(0.6)), detector.score(_block(0.7))]

    assert scores == [0.0, 1.0, 0.0]


def test_fake_scores_again_after_a_quiet_block() -> None:
    detector = FakeWakeDetector()
    for peak in (0.6, 0.1, 0.6):
        last = detector.score(_block(peak))

    assert last == 1.0


def test_fake_reset_makes_the_next_loud_block_count() -> None:
    detector = FakeWakeDetector()
    detector.score(_block(0.6))

    detector.reset()

    assert detector.score(_block(0.6)) == 1.0


def test_a_block_of_the_wrong_size_is_refused() -> None:
    if not HAS_REAL_MODELS:
        pytest.skip("models/wake is not downloaded")
    detector = OpenWakeWordDetector(_real_sessions())

    with pytest.raises(ValueError):
        detector.score(np.zeros(100, dtype=np.int16))


def test_sessions_use_one_thread_and_no_spinning() -> None:
    if not HAS_REAL_MODELS:
        pytest.skip("models/wake is not downloaded")
    session = open_session(WAKE_FOLDER / "melspectrogram.onnx")

    options = session.get_session_options()

    assert options.intra_op_num_threads == 1
    assert options.inter_op_num_threads == 1


@pytest.mark.skipif(not HAS_REAL_MODELS, reason="models/wake is not downloaded")
def test_real_scores_are_between_zero_and_one_and_warm_up_is_zero() -> None:
    detector = OpenWakeWordDetector(_real_sessions())
    rng = np.random.default_rng(3)
    scores = [
        detector.score(rng.integers(-300, 300, BLOCK_SAMPLES, dtype=np.int16)) for _ in range(8)
    ]

    assert scores[:5] == [0.0] * 5
    assert all(0.0 <= score <= 1.0 for score in scores)


@pytest.mark.skipif(not HAS_REAL_MODELS, reason="models/wake is not downloaded")
def test_real_detector_reset_starts_the_warm_up_again() -> None:
    detector = OpenWakeWordDetector(_real_sessions())
    rng = np.random.default_rng(4)
    for _ in range(7):
        detector.score(rng.integers(-300, 300, BLOCK_SAMPLES, dtype=np.int16))

    detector.reset()

    assert detector.score(np.zeros(BLOCK_SAMPLES, dtype=np.int16)) == 0.0


def _real_sessions() -> WakeSessions:
    return WakeSessions(
        melspectrogram=open_session(WAKE_FOLDER / "melspectrogram.onnx"),
        embedding=open_session(WAKE_FOLDER / "embedding_model.onnx"),
        wake=open_session(WAKE_FOLDER / "hey_jarvis_v0.1.onnx"),
    )
