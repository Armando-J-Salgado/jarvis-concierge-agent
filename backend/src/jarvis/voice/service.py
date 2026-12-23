"""``VoiceService``: loads the engines in the background, reports the state, and runs each engine
under its own lock in a worker thread (plan phase 6, feature 1).

States: ``loading`` until the loader returns, then ``ready``; or ``unavailable`` with a short fixed
reason (``models_missing`` or ``load_failed``). The service never logs text or audio (D-050).
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Literal

import numpy as np

from jarvis.config.schemas import VoiceConfig
from jarvis.voice.engines import SpeechToText, TextToSpeech

logger = logging.getLogger(__name__)

VoiceStatus = Literal["loading", "ready", "unavailable"]
REASON_MODELS_MISSING = "models_missing"
REASON_LOAD_FAILED = "load_failed"

EngineLoader = Callable[[], tuple[SpeechToText, TextToSpeech]]


class ModelsMissingError(Exception):
    """A model file is not in the models folder. The message names the file, never its content."""


class VoiceNotReadyError(Exception):
    """An engine was asked for while the voice is not ready; ``status`` says which state."""

    def __init__(self, status: VoiceStatus) -> None:
        super().__init__(status)
        self.status = status


class VoiceService:
    def __init__(self, config: VoiceConfig, loader: EngineLoader) -> None:
        self._config = config
        self._loader = loader
        self._status: VoiceStatus = "loading"
        self._reason: str | None = None
        self._stt: SpeechToText | None = None
        self._tts: TextToSpeech | None = None
        self._stt_lock = asyncio.Lock()
        self._tts_lock = asyncio.Lock()
        self._settled = asyncio.Event()

    @property
    def status(self) -> VoiceStatus:
        return self._status

    @property
    def reason(self) -> str | None:
        return self._reason

    @property
    def voice(self) -> str:
        return self._config.voice

    @property
    def speed(self) -> float:
        return self._config.speed

    def start(self) -> asyncio.Task[None]:
        """Load the engines in the background. The server does not wait for it (plan § 4)."""
        return asyncio.create_task(self._load(), name="voice-load")

    async def wait_loaded(self) -> None:
        """Return once the load has ended, ready or unavailable (tests and the app wait on it)."""
        await self._settled.wait()

    async def transcribe(self, pcm16k: np.ndarray) -> str:
        stt = self._ready_stt()
        async with self._stt_lock:
            return await asyncio.to_thread(stt.transcribe, pcm16k)

    async def synthesize(self, text: str) -> tuple[np.ndarray, int]:
        tts = self._ready_tts()
        async with self._tts_lock:
            return await asyncio.to_thread(tts.synthesize, text)

    async def _load(self) -> None:
        try:
            stt, tts = await asyncio.to_thread(self._loader)
        except ModelsMissingError:
            self._fail(REASON_MODELS_MISSING)
            return
        except Exception as exc:
            logger.warning("voice engines did not load: %s", type(exc).__name__)
            self._fail(REASON_LOAD_FAILED)
            return
        self._stt = stt
        self._tts = tts
        self._status = "ready"
        self._reason = None
        self._settled.set()
        logger.info("voice engines ready")

    def _fail(self, reason: str) -> None:
        self._status = "unavailable"
        self._reason = reason
        self._settled.set()
        logger.warning("voice unavailable: %s", reason)

    def _ready_stt(self) -> SpeechToText:
        if self._stt is None:
            raise VoiceNotReadyError(self._status)
        return self._stt

    def _ready_tts(self) -> TextToSpeech:
        if self._tts is None:
            raise VoiceNotReadyError(self._status)
        return self._tts
