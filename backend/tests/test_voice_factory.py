"""The engines of the voice (plan phase 6, feature 1): real files are checked before anything is
imported, the real constructors get the plan's arguments, and ``JARVIS_VOICE=fake`` gives the fakes.
The real packages are replaced by recorders; no model is read."""

from pathlib import Path
from typing import Any

import pytest

from jarvis.config.schemas import VoiceConfig
from jarvis.settings import Settings
from jarvis.voice.engines import FakeSTT, FakeTTS, KokoroTTS, WhisperSTT
from jarvis.voice.factory import make_loader, real_loader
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

    _models(tmp_path)
    calls: dict[str, Any] = {}

    class _Whisper:
        def __init__(self, path: str, **kwargs: Any) -> None:
            calls["whisper"] = (path, kwargs)

    class _Kokoro:
        def __init__(self, model: str, voices: str) -> None:
            calls["kokoro"] = (model, voices)

    monkeypatch.setattr(faster_whisper, "WhisperModel", _Whisper)
    monkeypatch.setattr(kokoro_onnx, "Kokoro", _Kokoro)

    stt, tts = real_loader(tmp_path, VoiceConfig(voice="am_liam", speed=1.2, stt_language="en"))()

    assert isinstance(stt, WhisperSTT)
    assert isinstance(tts, KokoroTTS)
    assert calls["whisper"] == (
        str(tmp_path / "whisper-small"),
        {"device": "cpu", "compute_type": "int8"},
    )
    assert calls["kokoro"] == (
        str(tmp_path / "kokoro" / "kokoro-v1.0.onnx"),
        str(tmp_path / "kokoro" / "voices-v1.0.bin"),
    )


def test_small_en_reads_its_own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import faster_whisper
    import kokoro_onnx

    _models(tmp_path, whisper_folder="whisper-small-en")
    seen: list[str] = []

    class _Whisper:
        def __init__(self, path: str, **kwargs: Any) -> None:
            seen.append(path)

    class _Kokoro:
        def __init__(self, model: str, voices: str) -> None:
            """Records nothing: only the Whisper folder matters here."""

    monkeypatch.setattr(faster_whisper, "WhisperModel", _Whisper)
    monkeypatch.setattr(kokoro_onnx, "Kokoro", _Kokoro)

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
