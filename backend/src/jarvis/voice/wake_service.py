"""``WakeService``: loads the wake word and the speech detector in the background, reports their
state, builds one listener per listening session and keeps only one session at a time (plan 6B,
§ 5). A new session replaces the old one: the old task is cancelled and marked as replaced.

The state is ``loading`` until the loader returns, then ``ready``, or ``unavailable`` with the same
short reasons as the voice (``models_missing`` or ``load_failed``). The service never logs audio,
scores or tickets; a failed load logs only the exception's name (D-050).
"""

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from jarvis.config.schemas import WakeConfig
from jarvis.voice.endpoint import VoiceFrames
from jarvis.voice.listening import Listener
from jarvis.voice.service import REASON_LOAD_FAILED, REASON_MODELS_MISSING, ModelsMissingError
from jarvis.voice.wake import WakeEngines

logger = logging.getLogger(__name__)

WakeStatus = Literal["loading", "ready", "unavailable"]
WakeLoader = Callable[[], WakeEngines]


class WakeNotReadyError(Exception):
    """A listener was asked for while the wake word is not ready; ``status`` says which state."""

    def __init__(self, status: WakeStatus) -> None:
        super().__init__(status)
        self.status = status


@dataclass
class ListenClaim:
    """The listening session that holds the slot. ``taken_over`` is set when a newer one comes."""

    taken_over: asyncio.Event = field(default_factory=asyncio.Event)


class WakeService:
    def __init__(self, config: WakeConfig, loader: WakeLoader) -> None:
        self._config = config
        self._loader = loader
        self._status: WakeStatus = "loading"
        self._reason: str | None = None
        self._engines: WakeEngines | None = None
        self._settled = asyncio.Event()
        self._current: ListenClaim | None = None

    @property
    def status(self) -> WakeStatus:
        return self._status

    @property
    def reason(self) -> str | None:
        return self._reason

    @property
    def follow_up_ms(self) -> int:
        return self._config.follow_up_ms

    def start(self) -> asyncio.Task[None]:
        """Load in the background. The server does not wait for it."""
        return asyncio.create_task(self._load(), name="wake-load")

    async def wait_loaded(self) -> None:
        await self._settled.wait()

    def new_listener(self) -> Listener:
        """A listener for one session: its own detector state, the shared models."""
        if self._engines is None:
            raise WakeNotReadyError(self._status)
        engines = self._engines
        return Listener(
            engines.detector(),
            VoiceFrames(engines.speech()),
            threshold=self._config.threshold,
            silence_ms=self._config.silence_ms,
            follow_up_ms=self._config.follow_up_ms,
        )

    def claim(self) -> ListenClaim:
        """Takes the listening slot. The session that held it is told it was taken over."""
        if self._current is not None:
            self._current.taken_over.set()
        claim = ListenClaim()
        self._current = claim
        return claim

    def release(self, claim: ListenClaim) -> None:
        """Gives the slot back. A replaced session that ends late does not clear the new one."""
        if self._current is claim:
            self._current = None

    async def _load(self) -> None:
        try:
            engines = await asyncio.to_thread(self._loader)
        except ModelsMissingError:
            self._fail(REASON_MODELS_MISSING)
            return
        except Exception as exc:
            logger.warning("wake word did not load: %s", type(exc).__name__)
            self._fail(REASON_LOAD_FAILED)
            return
        self._engines = engines
        self._status = "ready"
        self._reason = None
        self._settled.set()
        logger.info("wake word ready")

    def _fail(self, reason: str) -> None:
        self._status = "unavailable"
        self._reason = reason
        self._settled.set()
        logger.warning("wake word unavailable: %s", reason)
