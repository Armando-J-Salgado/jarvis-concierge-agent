"""The listening state machine (plan 6B, § 5): the events, the windows, the 30 s limit, the
cooldown and the gate that spares the wake detector while the room is silent. No network.

Timing used below: a block is 80 ms (1280 samples) and a frame is 512 samples, so after a wake the
no-speech window of 6 s (96000 samples) ends on the 76th block that follows it.
"""

import numpy as np

from jarvis.voice.endpoint import FakeSpeechDetector, VoiceFrames
from jarvis.voice.listening import Listener
from jarvis.voice.wake import BLOCK_SAMPLES, FakeWakeDetector, WakeDetector

LOUD = 0.6
VOICE = 0.3
Event = tuple[str, str | None]


def _block(peak: float) -> np.ndarray:
    return np.full(BLOCK_SAMPLES, int(peak * 32767), dtype=np.int16)


def _silence(blocks: int) -> list[np.ndarray]:
    return [_block(0.0) for _ in range(blocks)]


def _voice(blocks: int) -> list[np.ndarray]:
    return [_block(VOICE) for _ in range(blocks)]


def _listener(
    *,
    follow_up_ms: int = 6000,
    silence_ms: int = 1500,
    threshold: float = 0.8,
    detector: WakeDetector | None = None,
) -> Listener:
    return Listener(
        detector if detector is not None else FakeWakeDetector(),
        VoiceFrames(FakeSpeechDetector()),
        threshold=threshold,
        silence_ms=silence_ms,
        follow_up_ms=follow_up_ms,
    )


def _run(listener: Listener, blocks: list[np.ndarray]) -> list[Event]:
    events: list[Event] = []
    for block in blocks:
        events += [(event.type, event.reason) for event in listener.feed(block)]
    return events


def test_wake_then_order_then_silence_gives_start_and_end() -> None:
    listener = _listener()

    events = _run(listener, [*_silence(3), _block(LOUD), *_voice(20), *_silence(30)])

    assert events == [("wake", None), ("speech_start", None), ("speech_end", "silence")]
    assert not listener.listening


def test_the_wake_and_the_order_with_no_pause_are_one_utterance() -> None:
    listener = _listener()

    events = _run(listener, [_block(LOUD), *_voice(15), *_silence(30)])

    assert events == [("wake", None), ("speech_start", None), ("speech_end", "silence")]


def test_the_tail_of_the_wake_word_is_not_the_order() -> None:
    listener = _listener()

    # Four blocks (320 ms) of voice after the wake are ignored, so nothing starts.
    events = _run(listener, [_block(LOUD), *_voice(4), *_silence(80)])

    assert events == [("wake", None), ("no_speech", None)]


def test_no_order_after_the_wake_gives_no_speech_after_six_seconds() -> None:
    listener = _listener(follow_up_ms=6000)

    assert _run(listener, [_block(LOUD)]) == [("wake", None)]
    # The 256 samples the wake block left over count too: 74 blocks are 5.92 s, 75 are 6.0 s.
    assert _run(listener, _silence(74)) == []
    assert _run(listener, _silence(1)) == [("no_speech", None)]
    assert not listener.listening


def test_follow_up_zero_after_a_wake_still_waits_six_seconds() -> None:
    listener = _listener(follow_up_ms=0)

    assert _run(listener, [_block(LOUD), *_silence(60)]) == [("wake", None)]
    assert _run(listener, _silence(20)) == [("no_speech", None)]


def test_listen_without_wake_uses_the_follow_up_window() -> None:
    listener = _listener(follow_up_ms=3000)

    assert listener.listen() == []
    assert _run(listener, _silence(30)) == []  # 2.4 s
    assert _run(listener, _silence(10)) == [("no_speech", None)]  # 3.2 s


def test_listen_hears_an_order_without_the_wake_phrase() -> None:
    listener = _listener()
    listener.listen()

    events = _run(listener, _voice(15) + _silence(30))

    assert events == [("speech_start", None), ("speech_end", "silence")]


def test_speech_that_starts_late_in_the_window_is_heard() -> None:
    listener = _listener(follow_up_ms=6000)
    listener.listen()

    events = _run(listener, _silence(60) + _voice(15) + _silence(30))

    assert events == [("speech_start", None), ("speech_end", "silence")]


def test_listen_with_follow_up_zero_has_no_window() -> None:
    # Literal reading of the plan: only a wake gets the 6 s floor. See the report.
    listener = _listener(follow_up_ms=0)

    assert listener.listen() == []
    assert _run(listener, _silence(1)) == [("no_speech", None)]


def test_a_long_order_is_cut_at_thirty_seconds() -> None:
    listener = _listener(follow_up_ms=15000)
    listener.listen()

    # 30 s is 937.5 frames: 380 blocks of voice pass the limit.
    events = _run(listener, _voice(380))

    assert events == [("speech_start", None), ("speech_end", "limit")]
    assert not listener.listening


def test_after_an_end_the_next_wake_works() -> None:
    listener = _listener(follow_up_ms=6000)

    first = _run(listener, [_block(LOUD), *_silence(80)])
    second = _run(listener, [_block(LOUD), *_voice(15), *_silence(30)])

    assert first == [("wake", None), ("no_speech", None)]
    assert second == [("wake", None), ("speech_start", None), ("speech_end", "silence")]


def test_a_wake_inside_the_cooldown_after_idle_is_ignored() -> None:
    listener = _listener()
    assert _run(listener, [_block(LOUD)]) == [("wake", None)]
    assert listener.idle() == []

    # About 1 s after the wake: still inside the two seconds of cooldown.
    assert _run(listener, [_block(LOUD), *_silence(12)]) == []
    # About 2 s after the wake the cooldown is over, so the phrase counts again.
    assert _run(listener, _silence(12)) == []
    assert _run(listener, [_block(LOUD)]) == [("wake", None)]


def test_idle_while_listening_returns_to_waiting_without_events() -> None:
    listener = _listener()
    _run(listener, [_block(LOUD)])

    assert listener.idle() == []
    assert not listener.listening


def test_the_detector_is_not_run_while_the_room_is_silent() -> None:
    class Spy:
        def __init__(self) -> None:
            self.calls = 0

        def score(self, block: np.ndarray) -> float:
            self.calls += 1
            return 0.0

        def reset(self) -> None:
            return None

    spy = Spy()
    listener = _listener(detector=spy)

    _run(listener, _silence(200))  # 16 s of silence
    assert spy.calls == 0

    _run(listener, _voice(1))
    assert spy.calls > 0


class _Scripted:
    """A detector whose scores come from a list, one per block it is asked about."""

    def __init__(self, scores: list[float]) -> None:
        self._scores = list(scores)
        self.asked = 0

    def score(self, block: np.ndarray) -> float:
        self.asked += 1
        return self._scores.pop(0) if self._scores else 0.0

    def reset(self) -> None:
        return None


def test_a_wake_found_in_the_backlog_keeps_the_order_that_follows() -> None:
    # The wake score comes on the third silent block, before the room is open. The gate opens
    # on the voice block after it; the backlog is scored and the order after the wake is heard.
    detector = _Scripted([0.0, 0.0, 0.9])
    listener = _listener(detector=detector)

    events = _run(listener, _silence(3) + _voice(20) + _silence(30))

    assert events == [("wake", None), ("speech_start", None), ("speech_end", "silence")]
    assert detector.asked == 3


def test_a_second_loud_block_during_the_order_is_not_a_second_wake() -> None:
    listener = _listener()

    events = _run(listener, [_block(LOUD), _block(LOUD)])

    assert events == [("wake", None)]


def test_without_the_gate_the_detector_hears_the_silence_too() -> None:
    # The evaluation script compares the saving with and without the gate (plan 6B, § 5).
    class Spy:
        def __init__(self) -> None:
            self.calls = 0

        def score(self, block: np.ndarray) -> float:
            self.calls += 1
            return 0.0

        def reset(self) -> None:
            return None

    spy = Spy()
    listener = Listener(
        spy,
        VoiceFrames(FakeSpeechDetector()),
        threshold=0.8,
        silence_ms=1500,
        follow_up_ms=6000,
        gated=False,
    )

    _run(listener, _silence(20))

    assert spy.calls == 20


def test_the_phrase_during_the_follow_up_is_a_wake_and_its_order_starts_again() -> None:
    listener = _listener()
    listener.listen()

    events = _run(listener, [*_silence(5), _block(LOUD), *_silence(30), *_voice(20), *_silence(30)])

    # The phrase starts as speech, and a pause after it does not end the order: it waits for it.
    assert events[-3:] == [("wake", None), ("speech_start", None), ("speech_end", "silence")]
    assert ("speech_end", "silence") not in events[:-1]
