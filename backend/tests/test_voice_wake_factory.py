"""The wake loader (plan 6B, § 5): missing files are named before anything loads, the fake gives
the fakes, and the real models (when they are in models/wake/) give one detector per stream."""

import subprocess
import sys
from pathlib import Path

import pytest

from jarvis.config.schemas import WakeConfig
from jarvis.settings import Settings
from jarvis.voice.endpoint import FakeSpeechDetector, SileroSpeechDetector
from jarvis.voice.factory import make_wake_loader, real_wake_loader
from jarvis.voice.service import ModelsMissingError
from jarvis.voice.wake import FakeWakeDetector, OpenWakeWordDetector

REPO = Path(__file__).resolve().parents[2]
REAL_WAKE = REPO / "models" / "wake"
HAS_REAL_MODELS = all(
    (REAL_WAKE / name).is_file()
    for name in ("melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx")
)


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def test_the_fake_voice_gives_the_fake_wake(tmp_path: Path) -> None:
    settings = Settings(voice="fake", models_dir=tmp_path)

    engines = make_wake_loader(settings, WakeConfig())()

    assert isinstance(engines.detector(), FakeWakeDetector)
    assert isinstance(engines.speech(), FakeSpeechDetector)


def test_an_empty_wake_folder_names_the_first_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ModelsMissingError) as raised:
        real_wake_loader(tmp_path, WakeConfig())()

    assert "melspectrogram.onnx" in str(raised.value)
    assert "hey_jarvis_v0.1.onnx" in str(raised.value)


def test_a_missing_model_file_is_named_and_nothing_is_loaded(tmp_path: Path) -> None:
    _touch(tmp_path / "wake" / "melspectrogram.onnx")
    _touch(tmp_path / "wake" / "embedding_model.onnx")

    with pytest.raises(ModelsMissingError) as raised:
        real_wake_loader(tmp_path, WakeConfig())()

    assert str(raised.value) == "missing model files: hey_jarvis_v0.1.onnx"


def test_the_configured_model_name_is_the_one_checked(tmp_path: Path) -> None:
    _touch(tmp_path / "wake" / "melspectrogram.onnx")
    _touch(tmp_path / "wake" / "embedding_model.onnx")
    _touch(tmp_path / "wake" / "hey_jarvis_v0.1.onnx")

    with pytest.raises(ModelsMissingError) as raised:
        real_wake_loader(tmp_path, WakeConfig(model="other_word"))()

    assert "other_word.onnx" in str(raised.value)


@pytest.mark.skipif(not HAS_REAL_MODELS, reason="models/wake is not downloaded")
def test_the_real_models_give_a_detector_per_stream() -> None:
    engines = real_wake_loader(REPO / "models", WakeConfig())()

    first, second = engines.detector(), engines.detector()

    assert isinstance(first, OpenWakeWordDetector)
    assert first is not second
    assert isinstance(engines.speech(), SileroSpeechDetector)


def test_the_silero_path_is_found_without_importing_faster_whisper() -> None:
    # The voice loads in another thread at the same time. Two threads that import faster_whisper
    # and one of its modules can deadlock, and then the voice stays off until a restart.
    code = (
        "import sys; from jarvis.voice.factory import silero_model_path; "
        "print(silero_model_path().is_file(), 'faster_whisper' in sys.modules)"
    )

    done = subprocess.run(  # noqa: S603 - this interpreter, with a fixed program
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert done.stdout.split() == ["True", "False"]
