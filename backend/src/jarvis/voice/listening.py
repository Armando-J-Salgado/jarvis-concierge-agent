"""The listening state machine of the wake word (plan 6B, § 5). Pure: no network, no clock.

Two states. ``waiting`` runs the wake detector, but only while the room has voice in it: a
voice gate (the same Silero frames the endpoint uses) opens it, and while it is closed the last
2 s of blocks are kept and never scored. When the gate opens, those blocks are scored first, so
the first syllables of "Hey Jarvis" are not lost. ``listening`` feeds the frames to the endpoint.
After ``listen()`` (a follow-up) the detector runs too: the phrase said out of habit is a ``wake``
and its order starts again, instead of being taken as the order.

Every time is counted in samples: a block is 1280 samples, a frame 512. The only exception is the
burst limit of the WebSocket route, which lives outside this module.

Events: ``wake``, ``speech_start``, ``speech_end`` (reason ``silence`` or ``limit``) and
``no_speech``. The three last ones put the machine back to ``waiting``.
"""

from collections import deque
from dataclasses import dataclass
from typing import Literal

import numpy as np

from jarvis.voice.endpoint import FRAME_SAMPLES, RATE, SpeechEndpoint, VoiceFrames
from jarvis.voice.wake import BLOCK_SAMPLES, WakeDetector

GATE_HOLD_SAMPLES = 1 * RATE  # the gate stays open for 1 s after the last voice
BACKLOG_BLOCKS = 25  # 2 s of blocks kept while the gate is closed
WAKE_COOLDOWN_SAMPLES = 2 * RATE  # no new wake for 2 s after one (plan 6B, § 5)
WAKE_IGNORE_SAMPLES = 320 * RATE // 1000  # the tail of "Jarvis" is not the order
WAKE_WINDOW_MS = 6000  # the window after a wake when follow_up_ms is 0
LIMIT_SAMPLES = 30 * RATE  # one order lasts at most 30 s

EventType = Literal["wake", "speech_start", "speech_end", "no_speech"]
EndReason = Literal["silence", "limit"]
_Item = tuple[np.ndarray, list[bool]]


@dataclass(frozen=True)
class ListenEvent:
    type: EventType
    reason: EndReason | None = None


def ms_to_samples(milliseconds: int) -> int:
    return milliseconds * RATE // 1000


class Listener:
    """One stream of audio blocks from the page. Not thread-safe: one call at a time."""

    def __init__(
        self,
        detector: WakeDetector,
        frames: VoiceFrames,
        *,
        threshold: float,
        silence_ms: int,
        follow_up_ms: int,
        gated: bool = True,
    ) -> None:
        self._detector = detector
        self._gated = gated
        self._frames = frames
        self._threshold = threshold
        self._endpoint = SpeechEndpoint(silence_samples=ms_to_samples(silence_ms))
        self._follow_up = ms_to_samples(follow_up_ms)
        self._wake_window = ms_to_samples(follow_up_ms) or ms_to_samples(WAKE_WINDOW_MS)
        self._listening = False
        self._following = False
        self._window = 0
        self._elapsed = 0
        self._cooldown = 0
        self._open = False
        self._hold = 0
        self._backlog: deque[_Item] = deque(maxlen=BACKLOG_BLOCKS)

    @property
    def listening(self) -> bool:
        return self._listening

    def feed(self, block: np.ndarray) -> list[ListenEvent]:
        """One block of 1280 int16 samples. Returns the events it causes, in order."""
        if block.dtype != np.int16 or block.shape != (BLOCK_SAMPLES,):
            raise ValueError("a block is 1280 int16 samples")
        flags = self._frames.push(block)
        self._cooldown = max(0, self._cooldown - len(block))
        queue: deque[_Item] = deque()
        if not self._listening:
            voiced = any(flags) or not self._gated
            self._hold = GATE_HOLD_SAMPLES if voiced else max(0, self._hold - len(block))
            if not voiced and self._hold == 0:
                self._open = False
                self._backlog.append((block, flags))
                return []
            if not self._open:
                self._open = True
                self._detector.reset()
                queue.extend(self._backlog)
                self._backlog.clear()
        queue.append((block, flags))
        return self._drain(queue)

    def listen(self) -> list[ListenEvent]:
        """Listen for an order without the phrase (follow-up or a click). Restarts the window."""
        self._close_gate()
        self._begin(wake=False)
        return []

    def idle(self) -> list[ListenEvent]:
        """Back to waiting for the phrase, with no event (the page asked for it)."""
        if self._listening:
            self._finish()
        return []

    def _drain(self, queue: deque[_Item]) -> list[ListenEvent]:
        events: list[ListenEvent] = []
        while queue:
            block, flags = queue.popleft()
            if self._listening:
                if self._following and (woken := self._score(block)):
                    events += woken
                    continue
                events += self._hear(flags)
            else:
                events += self._score(block)
        return events

    def _score(self, block: np.ndarray) -> list[ListenEvent]:
        score = self._detector.score(block)
        if score < self._threshold or self._cooldown > 0:
            return []
        self._begin(wake=True)
        self._cooldown = WAKE_COOLDOWN_SAMPLES
        return [ListenEvent("wake")]

    def _begin(self, *, wake: bool) -> None:
        self._listening = True
        self._following = not wake
        self._endpoint.reset(ignore_samples=WAKE_IGNORE_SAMPLES if wake else 0)
        self._window = self._wake_window if wake else self._follow_up
        self._elapsed = 0

    def _hear(self, flags: list[bool]) -> list[ListenEvent]:
        events: list[ListenEvent] = []
        for voiced in flags:
            self._elapsed += FRAME_SAMPLES
            edge = self._endpoint.push(voiced)
            if edge == "speech_start":
                events.append(ListenEvent("speech_start"))
            elif edge == "speech_end":
                events.append(ListenEvent("speech_end", "silence"))
                self._finish()
                return events
            if self._endpoint.speaking and self._elapsed >= LIMIT_SAMPLES:
                events.append(ListenEvent("speech_end", "limit"))
                self._finish()
                return events
            if not self._endpoint.speaking and self._elapsed >= self._window:
                events.append(ListenEvent("no_speech"))
                self._finish()
                return events
        return events

    def _finish(self) -> None:
        self._listening = False
        self._close_gate()

    def _close_gate(self) -> None:
        self._open = False
        self._hold = 0
        self._backlog.clear()
        self._detector.reset()
