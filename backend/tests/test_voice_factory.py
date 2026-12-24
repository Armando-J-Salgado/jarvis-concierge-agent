"""The engines of the voice (plan phase 6, feature 1): real files are checked before anything is
imported, the real constructors get the plan's arguments, and ``JARVIS_VOICE=fake`` gives the fakes.
The real packages are replaced by recorders; no model is read."""

import os
from pathlib import Path
from typing import Any

import pytest

from jarvis.config.schemas import VoiceConfig
from jarvis.settings import Settings
from jarvis.voice.engines import FakeSTT, FakeTTS, KokoroTTS, WhisperSTT
from jarvis.voice.factory import MKL_SWITCH, make_loader, real_loader
from jarvis.voice.service import ModelsMissingError


def _touch(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def _models(models_dir: Path, whisper_folder: str = "whisper-small") -> None:
    _touch(models_dir / whisper_folder / "model.bin")
    _touch(models_dir / "kokoro" / "kokoro-v1.0.onnx")
    _touch(models_dir / "kokoro" / "voices-v1.0.bin")


def test_empty_models_folder_raises_models_missing_without_loading_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import faster_whisper
    import kokoro_onnx

    def must_not_run(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("a model was constructed with no files")

    monkeypatch.setattr(faster_whisper, "WhisperModel", must_not_run)
    monkeypatch.setattr(kokoro_onnx, "Kokoro", must_not_run)

    with pytest.raises(ModelsMissingError):
        real_loader(tmp_path, VoiceConfig())()


def test_one_missing_kokoro_file_is_enough_to_say_models_missing(tmp_path: Path) -> None:
    _touch(tmp_path / "whisper-small" / "model.bin")
    _touch(tmp_path / "kokoro" / "kokoro-v1.0.onnx")

    with pytest.raises(ModelsMissingError):
        real_loader(tmp_path, VoiceConfig())()


def test_real_engines_get_the_plan_arguments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import faster_whisper
    import kokoro_onnx
    import onnxruntime

    _models(tmp_path)
    calls: dict[str, Any] = {}

    class _Whisper:
        def __init__(self, path: str, **kwargs: Any) -> None:
            calls["whisper"] = (path, kwargs)

    class _Session:
        def __init__(self, model: str, **kwargs: Any) -> None:
            calls["session"] = (model, kwargs)

        def run(self, names: Any, inputs: Any, options: Any) -> str:
            calls["run"] = (names, inputs, options)
            return "samples"

    class _Kokoro:
        @classmethod
        def from_session(cls, session: Any, voices: str) -> "_Kokoro":
            calls["kokoro"] = (session, voices)
            return cls()

    monkeypatch.setattr(faster_whisper, "WhisperModel", _Whisper)
    monkeypatch.setattr(kokoro_onnx, "Kokoro", _Kokoro)
    monkeypatch.setattr(onnxruntime, "InferenceSession", _Session)
    monkeypatch.delenv(MKL_SWITCH, raising=False)

    stt, tts = real_loader(tmp_path, VoiceConfig(voice="am_liam", speed=1.2, stt_language="en"))()

    assert isinstance(stt, WhisperSTT)
    assert isinstance(tts, KokoroTTS)
    assert calls["whisper"] == (
        str(tmp_path / "whisper-small"),
        {"device": "cpu", "compute_type": "int8"},
    )
    assert calls["session"] == (
        str(tmp_path / "kokoro" / "kokoro-v1.0.onnx"),
        {"providers": ["CPUExecutionProvider"]},
    )
    session, voices = calls["kokoro"]
    assert voices == str(tmp_path / "kokoro" / "voices-v1.0.bin")
    # Each sentence gives its memory back, and CTranslate2 does not reserve MKL's 2 GB (D-123).
    assert session.run(None, {"tokens": 1}) == "samples"
    options = calls["run"][2]
    assert options.get_run_config_entry("memory.enable_memory_arena_shrinkage") == "cpu:0"
    assert os.environ[MKL_SWITCH] == "0"


def test_small_en_reads_its_own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import faster_whisper
    import kokoro_onnx
    import onnxruntime

    _models(tmp_path, whisper_folder="whisper-small-en")
    seen: list[str] = []

    class _Whisper:
        def __init__(self, path: str, **kwargs: Any) -> None:
            seen.append(path)

    class _Kokoro:
        """Records nothing: only the Whisper folder matters here."""

        @classmethod
        def from_session(cls, session: Any, voices: str) -> "_Kokoro":
            return cls()

    def no_session(*args: Any, **kwargs: Any) -> None:
        """No model is read."""

    monkeypatch.setattr(faster_whisper, "WhisperModel", _Whisper)
    monkeypatch.setattr(kokoro_onnx, "Kokoro", _Kokoro)
    monkeypatch.setattr(onnxruntime, "InferenceSession", no_session)
    # The loader sets it: monkeypatch puts it back after the test.
    monkeypatch.setenv(MKL_SWITCH, "0")

    real_loader(tmp_path, VoiceConfig(stt_model="small.en"))()

    assert seen == [str(tmp_path / "whisper-small-en")]


def test_fake_mode_gives_the_fake_engines(tmp_path: Path) -> None:
    settings = Settings(voice="fake", models_dir=tmp_path)

    stt, tts = make_loader(settings, VoiceConfig())()

    assert isinstance(stt, FakeSTT)
    assert isinstance(tts, FakeTTS)


def test_real_mode_with_no_models_is_a_models_missing_loader(tmp_path: Path) -> None:
    settings = Settings(voice="real", models_dir=tmp_path)

    with pytest.raises(ModelsMissingError):
        make_loader(settings, VoiceConfig())()
