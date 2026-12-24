"""Builds the engine loader of the voice from the settings (plan phase 6, feature 1, D-025).

``real`` checks that every model file is in ``models/`` before it imports the packages, so an
empty folder costs nothing and says ``models_missing``. ``fake`` gives the test engines.

The PC has little free memory, so the engines keep only what they use (D-123): CTranslate2 runs
without MKL, which reserves 2 GB more for the same speed, and the speech session gives back the
memory of each sentence.
"""

import os
from pathlib import Path
from typing import Any

from jarvis.config.schemas import VoiceConfig
from jarvis.settings import Settings
from jarvis.voice.engines import FakeSTT, FakeTTS, KokoroTTS, WhisperSTT
from jarvis.voice.service import EngineLoader, ModelsMissingError

WHISPER_FOLDERS: dict[str, str] = {"small": "whisper-small", "small.en": "whisper-small-en"}
WHISPER_MODEL_FILE = "model.bin"
KOKORO_FOLDER = "kokoro"
KOKORO_MODEL_FILE = "kokoro-v1.0.onnx"
KOKORO_VOICES_FILE = "voices-v1.0.bin"
MKL_SWITCH = "CT2_USE_MKL"


class LeanSession:
    """An onnxruntime session that runs with fixed run options. kokoro-onnx calls ``run`` without
    them; everything else is the session's own."""

    def __init__(self, session: Any, options: Any) -> None:
        self._session = session
        self._options = options

    def run(self, output_names: Any, inputs: Any) -> Any:
        return self._session.run(output_names, inputs, self._options)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._session, name)


def make_loader(settings: Settings, config: VoiceConfig) -> EngineLoader:
    """The fake engines for ``JARVIS_VOICE=fake``; the real models otherwise."""
    if settings.voice == "fake":
        return _fake_loader
    return real_loader(settings.models_dir, config)


def real_loader(models_dir: Path, config: VoiceConfig) -> EngineLoader:
    whisper_dir = models_dir / WHISPER_FOLDERS[config.stt_model]
    kokoro_model = models_dir / KOKORO_FOLDER / KOKORO_MODEL_FILE
    kokoro_voices = models_dir / KOKORO_FOLDER / KOKORO_VOICES_FILE
    required = (whisper_dir / WHISPER_MODEL_FILE, kokoro_model, kokoro_voices)

    def load() -> tuple[WhisperSTT, KokoroTTS]:
        missing = [path.name for path in required if not path.is_file()]
        if missing:
            raise ModelsMissingError("missing model files: " + ", ".join(missing))

        # Read by CTranslate2 when it is imported, so it is set first. A value the user set wins.
        os.environ.setdefault(MKL_SWITCH, "0")
        import onnxruntime
        from faster_whisper import WhisperModel
        from kokoro_onnx import Kokoro

        whisper = WhisperModel(str(whisper_dir), device="cpu", compute_type="int8")
        session = onnxruntime.InferenceSession(
            str(kokoro_model), providers=["CPUExecutionProvider"]
        )
        options = onnxruntime.RunOptions()
        options.add_run_config_entry("memory.enable_memory_arena_shrinkage", "cpu:0")
        lean: Any = LeanSession(session, options)
        kokoro = Kokoro.from_session(lean, str(kokoro_voices))
        stt = WhisperSTT(whisper, language=config.stt_language)
        tts = KokoroTTS(kokoro, voice=config.voice, speed=config.speed, lang=config.lang)
        return stt, tts

    return load


def _fake_loader() -> tuple[FakeSTT, FakeTTS]:
    return FakeSTT(), FakeTTS()
