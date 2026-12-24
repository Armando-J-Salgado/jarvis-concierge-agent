"""The reads an order waits for (D-118): they run after the first turn, in the order they were
asked, and a second turn answers with the cached data. The text of the first turn after the read
was asked, and its Done, are not published; each order publishes one Done at most."""

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from datetime import UTC, datetime

import pytest

from jarvis.api.command_queue import (
    READ_ALREADY_TEXT,
    READ_SCHEDULED_TEXT,
    READ_STARTED_TEXT,
    CommandQueue,
)
from jarvis.brain.base import BrainEvent, BrainRequest, Done, Error, Status, Text
from jarvis.brain.local_tools import ReadFailedError
from jarvis.events.bus import EventBus, Subscription
from jarvis.events.schema import DoneEvent, ErrorEvent, Event, StatusEvent, TextEvent

NOW = datetime(2026, 12, 23, 10, 0, tzinfo=UTC)
ORDER = "What's in the news?"
Work = Callable[[], Awaitable[None]]
Step = BrainEvent | Callable[[], Awaitable[None]]


def _clock() -> datetime:
    return NOW


class NoActions:
    """The queue's action operations are not used by these tests."""

    async def undo(self, action_id: int) -> object:
        return None

    async def accept(self, action_id: int) -> object:
        return None

    async def reject(self, action_id: int) -> object:
        return None

    async def expire_stale(self) -> int:
        return 0


class TurnBrain:
    """A brain whose turns are scripted in order. A step is an event, or an async action that runs
    when the turn reaches it. Each turn appends ``turn`` to the shared log."""

    def __init__(self, log: list[str]) -> None:
        self.log = log
        self.requests: list[str] = []
        self._turns: list[list[Step]] = []

    def script(self, *turns: list[Step]) -> None:
        self._turns = list(turns)

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.requests.append(request.text)
        self.log.append("turn")
        for step in self._turns.pop(0):
            if callable(step):
                await step()
            else:
                yield step

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""


def _read(log: list[str], name: str, *, fail: bool = False, delay: float = 0.0) -> Work:
    """A read that logs its start and end. A cancelled read logs ``cancelled`` and re-raises."""

    async def work() -> None:
        log.append(f"{name} start")
        try:
            await asyncio.sleep(delay)
        except asyncio.CancelledError:
            log.append(f"{name} cancelled")
            raise
        if fail:
            raise ReadFailedError(name)
        log.append(f"{name} end")

    return work


def _ask(
    queue: CommandQueue,
    replies: list[str],
    key: str,
    work: Work,
    *,
    cancellable: bool = True,
) -> Step:
    """A tool call of the brain: it asks for the read and keeps the answer it gets."""

    async def step() -> None:
        replies.append(queue.defer_read(key, work, cancellable=cancellable))

    return step


def _crash() -> Step:
    async def step() -> None:
        raise RuntimeError("the brain crashed")

    return step


async def _until_idle(subscription: Subscription) -> list[Event]:
    """Collects the events up to the idle status that closes the queue."""
    events: list[Event] = []
    while True:
        event = await asyncio.wait_for(subscription.queue.get(), timeout=5)
        assert event is not None, "the bus dropped this subscriber"
        events.append(event)
        if isinstance(event, StatusEvent) and event.payload.state == "idle":
            return events


def _states(events: list[Event]) -> list[tuple[str, str | None]]:
    return [(e.payload.state, e.command_id) for e in events if isinstance(e, StatusEvent)]


def _texts(events: list[Event]) -> list[str]:
    return [e.payload.delta for e in events if isinstance(e, TextEvent)]


def _dones(events: list[Event]) -> list[DoneEvent]:
    return [e for e in events if isinstance(e, DoneEvent)]


def _error_kinds(events: list[Event]) -> list[str]:
    return [e.payload.kind for e in events if isinstance(e, ErrorEvent)]


class Rig:
    """A queue with a scripted brain, its bus subscriber, the shared log and the tool replies."""

    def __init__(
        self,
        *,
        read_wait: float = 90.0,
        order_scope: Callable[[], AbstractContextManager[object]] | None = None,
    ) -> None:
        bus = EventBus()
        self.log: list[str] = []
        self.replies: list[str] = []
        self.brain = TurnBrain(self.log)
        self.queue = CommandQueue(
            bus,
            self.brain,
            NoActions(),
            maxsize=20,
            clock=_clock,
            order_scope=order_scope,
            read_wait=read_wait,
        )
        self.subscription = bus.subscribe()

    async def run(self, *texts: str) -> list[Event]:
        """Runs the worker, enqueues the orders and returns the events up to the idle status."""
        worker = asyncio.create_task(self.queue.run())
        try:
            for text in texts or (ORDER,):
                self.queue.enqueue_command(text)
            return await _until_idle(self.subscription)
        finally:
            worker.cancel()
            with suppress(asyncio.CancelledError):
                await worker


async def test_a_read_is_awaited_and_only_the_second_turn_answer_is_shown() -> None:
    rig = Rig()
    rig.brain.script(
        [
            Status(state="thinking"),
            Text(delta="Checking. "),
            _ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")),
            Text(delta="Let me see the news"),
            Done(session_id="s1"),
        ],
        [Status(state="thinking"), Text(delta="Headlines: A"), Done(session_id="s2")],
    )

    events = await rig.run()

    assert rig.replies == [READ_STARTED_TEXT]
    assert rig.log == ["turn", "news_refresh start", "news_refresh end", "turn"]
    assert "news_refresh finished" in rig.brain.requests[1]
    assert _texts(events) == ["Checking. ", " Headlines: A"]
    assert [done.payload.session_id for done in _dones(events)] == ["s2"]
    assert [state for state, _ in _states(events)] == [
        "queued",
        "thinking",
        "acting",
        "thinking",
        "idle",
    ]


async def test_the_same_read_asked_twice_in_an_order_runs_once() -> None:
    rig = Rig()
    read = _read(rig.log, "news_refresh")
    rig.brain.script(
        [
            _ask(rig.queue, rig.replies, "news_refresh", read),
            _ask(rig.queue, rig.replies, "news_refresh", read),
            Done(session_id=None),
        ],
        [Text(delta="ok"), Done(session_id=None)],
    )

    await rig.run()

    assert rig.replies == [READ_STARTED_TEXT, READ_STARTED_TEXT]
    assert rig.log.count("news_refresh start") == 1


async def test_different_reads_all_run_in_the_order_they_were_asked() -> None:
    rig = Rig()
    rig.brain.script(
        [
            _ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")),
            _ask(rig.queue, rig.replies, "todos_refresh", _read(rig.log, "todos_refresh")),
            _ask(
                rig.queue,
                rig.replies,
                "mail_triage",
                _read(rig.log, "mail_triage"),
                cancellable=False,
            ),
            Done(session_id=None),
        ],
        [Text(delta="ok"), Done(session_id=None)],
    )

    await rig.run()

    assert rig.log == [
        "turn",
        "news_refresh start",
        "news_refresh end",
        "todos_refresh start",
        "todos_refresh end",
        "mail_triage start",
        "mail_triage end",
        "turn",
    ]


async def test_a_read_asked_in_the_second_turn_is_not_scheduled_again() -> None:
    rig = Rig()
    read = _read(rig.log, "news_refresh")
    rig.brain.script(
        [_ask(rig.queue, rig.replies, "news_refresh", read), Done(session_id=None)],
        [_ask(rig.queue, rig.replies, "news_refresh", read), Text(delta="ok"), Done(None)],
    )

    await rig.run()

    assert rig.replies == [READ_STARTED_TEXT, READ_ALREADY_TEXT]
    assert rig.log.count("news_refresh start") == 1
    assert rig.log.count("turn") == 2


async def test_a_failed_read_is_named_in_the_second_turn() -> None:
    rig = Rig()
    rig.brain.script(
        [
            _ask(
                rig.queue,
                rig.replies,
                "todos_refresh",
                _read(rig.log, "todos_refresh", fail=True),
            ),
            Done(session_id=None),
        ],
        [Text(delta="ok"), Done(session_id=None)],
    )

    await rig.run()

    assert "todos_refresh failed" in rig.brain.requests[1]


async def test_a_read_over_the_wait_is_cancelled_and_the_answer_says_so() -> None:
    rig = Rig(read_wait=0.05)
    rig.brain.script(
        [
            _ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh", delay=10)),
            Done(session_id=None),
        ],
        [Text(delta="ok"), Done(session_id=None)],
    )

    await rig.run()

    assert "news_refresh did not finish in time" in rig.brain.requests[1]
    assert "news_refresh cancelled" in rig.log


async def test_the_wait_covers_the_whole_set_of_reads() -> None:
    rig = Rig(read_wait=0.2)
    rig.brain.script(
        [
            _ask(
                rig.queue,
                rig.replies,
                "news_refresh",
                _read(rig.log, "news_refresh", delay=0.15),
            ),
            _ask(
                rig.queue,
                rig.replies,
                "todos_refresh",
                _read(rig.log, "todos_refresh", delay=0.15),
            ),
            Done(session_id=None),
        ],
        [Text(delta="ok"), Done(session_id=None)],
    )

    await rig.run()

    assert "news_refresh finished" in rig.brain.requests[1]
    assert "todos_refresh did not finish in time" in rig.brain.requests[1]
    assert "todos_refresh cancelled" in rig.log


async def test_a_read_that_cannot_be_cancelled_has_no_cap_and_the_order_answers_with_it() -> None:
    rig = Rig(read_wait=0.05)
    rig.brain.script(
        [
            _ask(
                rig.queue,
                rig.replies,
                "mail_triage",
                _read(rig.log, "mail_triage", delay=0.3),
                cancellable=False,
            ),
            Done(session_id=None),
        ],
        [Text(delta="mail done"), Done(session_id=None)],
        [Text(delta="second order"), Done(session_id=None)],
    )

    events = await rig.run(ORDER, "hola")

    assert rig.brain.requests == [ORDER, rig.brain.requests[1], "hola"]
    assert "mail_triage finished" in rig.brain.requests[1]
    assert _texts(events) == ["mail done", "second order"]
    assert rig.log == ["turn", "mail_triage start", "mail_triage end", "turn", "turn"]


async def test_a_non_cancellable_read_does_not_count_against_the_wait_of_the_others() -> None:
    rig = Rig(read_wait=0.05)
    rig.brain.script(
        [
            _ask(
                rig.queue,
                rig.replies,
                "mail_triage",
                _read(rig.log, "mail_triage", delay=0.2),
                cancellable=False,
            ),
            _ask(
                rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh", delay=0.01)
            ),
            Done(session_id=None),
        ],
        [Text(delta="ok"), Done(session_id=None)],
    )

    await rig.run()

    assert "news_refresh finished" in rig.brain.requests[1]
    assert "mail_triage finished" in rig.brain.requests[1]
    assert "news_refresh cancelled" not in rig.log


async def test_the_first_text_of_the_second_turn_gets_a_space_after_a_text_already_shown() -> None:
    rig = Rig()
    rig.brain.script(
        [
            Text(delta="Let me check."),
            _ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")),
            Done(session_id=None),
        ],
        [Text(delta="Here are"), Text(delta=" more"), Done(session_id=None)],
    )

    events = await rig.run()

    assert _texts(events) == ["Let me check.", " Here are", " more"]


async def test_the_second_turn_text_is_not_spaced_when_nothing_was_shown_before() -> None:
    rig = Rig()
    rig.brain.script(
        [_ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")), Done(None)],
        [Text(delta="Here are"), Done(session_id=None)],
    )

    events = await rig.run()

    assert _texts(events) == ["Here are"]


async def test_a_first_turn_error_is_published_runs_the_reads_and_asks_no_second_turn() -> None:
    rig = Rig()
    rig.brain.script(
        [
            _ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")),
            Error(kind="sdk_error", message="the brain ended"),
        ],
    )

    events = await rig.run()

    assert rig.brain.requests == [ORDER]
    assert rig.log == ["turn", "news_refresh start", "news_refresh end"]
    assert _error_kinds(events) == ["sdk_error"]
    assert _dones(events) == []


async def test_a_brain_crash_in_the_first_turn_still_runs_the_reads() -> None:
    rig = Rig()
    rig.brain.script(
        [_ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")), _crash()],
    )

    events = await rig.run()

    assert rig.log == ["turn", "news_refresh start", "news_refresh end"]
    assert _error_kinds(events) == ["internal_error"]


async def test_a_second_turn_error_is_published_and_gives_no_done() -> None:
    rig = Rig()
    rig.brain.script(
        [_ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")), Done(None)],
        [Error(kind="sdk_error", message="the brain ended")],
    )

    events = await rig.run()

    assert _error_kinds(events) == ["sdk_error"]
    assert _dones(events) == []


async def test_an_order_queued_behind_keeps_its_place_and_runs_after_the_reads() -> None:
    rig = Rig()
    rig.brain.script(
        [
            _ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")),
            Done(session_id=None),
        ],
        [Text(delta="first"), Done(session_id=None)],
        [Text(delta="second"), Done(session_id=None)],
    )
    queued = [rig.queue.enqueue_command(ORDER), rig.queue.enqueue_command("hola")]
    worker = asyncio.create_task(rig.queue.run())
    try:
        events = await _until_idle(rig.subscription)
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker

    assert [order.position for order in queued] == [1, 2]
    assert len(rig.brain.requests) == 3
    assert rig.brain.requests[0] == ORDER
    assert rig.brain.requests[2] == "hola"
    assert rig.log == ["turn", "news_refresh start", "news_refresh end", "turn", "turn"]
    assert [command for _, command in _states(events)][-1] is None


async def test_closing_the_server_cancels_a_cancellable_read() -> None:
    rig = Rig(read_wait=10)
    rig.brain.script(
        [
            _ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh", delay=10)),
            Done(session_id=None),
        ],
    )
    worker = asyncio.create_task(rig.queue.run())
    rig.queue.enqueue_command(ORDER)
    while "news_refresh start" not in rig.log:
        await asyncio.sleep(0)

    worker.cancel()
    with suppress(asyncio.CancelledError):
        await worker

    assert "news_refresh cancelled" in rig.log


async def test_a_read_asked_outside_an_order_is_queued_as_a_job() -> None:
    rig = Rig()
    log: list[str] = []
    worker = asyncio.create_task(rig.queue.run())
    try:
        reply = rig.queue.defer_read("news_refresh", _read(log, "news_refresh"), cancellable=True)
        for _ in range(10):
            await asyncio.sleep(0)
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker

    assert reply == READ_SCHEDULED_TEXT
    assert log == ["news_refresh start", "news_refresh end"]


async def test_each_turn_has_its_own_order_scope_and_the_reads_run_outside_it() -> None:
    scope_log: list[str] = []

    @contextmanager
    def scope() -> Iterator[None]:
        scope_log.append("scope in")
        try:
            yield
        finally:
            scope_log.append("scope out")

    rig = Rig(order_scope=scope)
    rig.brain.script(
        [_ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")), Done(None)],
        [Text(delta="ok"), Done(None)],
    )

    await rig.run()

    assert scope_log == ["scope in", "scope out", "scope in", "scope out"]
    assert rig.log == ["turn", "news_refresh start", "news_refresh end", "turn"]


async def test_the_read_log_names_the_read_and_its_result_but_not_the_order_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO, logger="jarvis.api")
    rig = Rig()
    rig.brain.script(
        [_ask(rig.queue, rig.replies, "news_refresh", _read(rig.log, "news_refresh")), Done(None)],
        [Text(delta="ok"), Done(None)],
    )

    await rig.run("secret order text")

    reasons = [str(getattr(record, "reason", "")) for record in caplog.records]
    assert any(reason.startswith("news_refresh done in") for reason in reasons)
    assert not any("secret order text" in record.getMessage() for record in caplog.records)
    assert not any("secret order text" in reason for reason in reasons)


@pytest.mark.parametrize(
    ("key", "step", "cancellable"),
    [
        ("news_refresh", "news", True),
        ("todos_refresh", "todos", True),
        ("mail_triage", "mail", False),
    ],
)
async def test_each_read_publishes_acting_with_its_step(
    key: str, step: str, cancellable: bool
) -> None:
    rig = Rig()
    rig.brain.script(
        [
            Status(state="thinking"),
            _ask(rig.queue, rig.replies, key, _read(rig.log, key), cancellable=cancellable),
            Done(session_id=None),
        ],
        [Status(state="thinking"), Text(delta="Done."), Done(session_id=None)],
    )

    events = await rig.run()

    assert [(e.payload.state, e.payload.step) for e in _status_events(events)] == [
        ("queued", None),
        ("thinking", None),
        ("acting", step),
        ("thinking", None),
        ("idle", None),
    ]


async def test_a_button_refresh_publishes_no_step() -> None:
    rig = Rig()
    worker = asyncio.create_task(rig.queue.run())
    try:
        rig.queue.enqueue_job(_read(rig.log, "news_refresh"))
        events = await _until_idle(rig.subscription)
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker

    assert rig.log == ["news_refresh start", "news_refresh end"]
    assert [(e.payload.state, e.payload.step) for e in _status_events(events)] == [
        ("queued", None),
        ("idle", None),
    ]


def _status_events(events: list[Event]) -> list[StatusEvent]:
    return [e for e in events if isinstance(e, StatusEvent)]
