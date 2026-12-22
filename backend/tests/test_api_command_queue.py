"""CommandQueue: FIFO with one worker, positions, translation to events, failures (D-048)."""

import asyncio
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime

import pytest
from support_actions import SENTINEL, ScriptedBrain

from jarvis.actions.changes import ActionChange
from jarvis.actions.service import ActionOutcome
from jarvis.api.command_queue import (
    Accepted,
    CommandQueue,
    QueueFullError,
    action_event,
    current_command_id,
)
from jarvis.brain.base import (
    BrainEvent,
    BrainRequest,
    Done,
    Error,
    Quota,
    QuotaInfo,
    Status,
    Text,
    ToolUse,
)
from jarvis.events.bus import EventBus, Subscription
from jarvis.events.schema import (
    ActionEvent,
    DoneEvent,
    ErrorEvent,
    Event,
    QuotaEvent,
    StatusEvent,
    TextEvent,
    ToolEvent,
)

NOW = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)


def _clock() -> datetime:
    return NOW


@dataclass
class GatedBrain:
    """Holds each order until the test opens the gate, so the test controls the timing."""

    gate: asyncio.Event = field(default_factory=asyncio.Event)
    texts: list[str] = field(default_factory=list)

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.texts.append(request.text)
        await self.gate.wait()
        yield Text(delta=request.text)
        yield Done(session_id=None)

    async def reset_session(self) -> None:
        self.texts.append("<reset>")

    async def aclose(self) -> None:
        """Nothing to close."""


@dataclass
class StubActions:
    """Records the operations the worker calls, in order, with ``expire_stale`` in the same log."""

    calls: list[str] = field(default_factory=list)

    async def undo(self, action_id: int) -> object:
        self.calls.append(f"undo:{action_id}")
        return None

    async def accept(self, action_id: int) -> object:
        self.calls.append(f"accept:{action_id}")
        return None

    async def reject(self, action_id: int) -> object:
        self.calls.append(f"reject:{action_id}")
        return None

    async def expire_stale(self) -> int:
        self.calls.append("expire")
        return 0


@pytest.fixture
def bus() -> Iterator[EventBus]:
    yield EventBus()


def _drain(subscription: Subscription) -> list[Event]:
    events: list[Event] = []
    while not subscription.queue.empty():
        event = subscription.queue.get_nowait()
        assert event is not None, "the bus dropped this subscriber"
        events.append(event)
    return events


def _states(events: list[Event]) -> list[tuple[str, str | None]]:
    return [(e.payload.state, e.command_id) for e in events if isinstance(e, StatusEvent)]


def _texts(events: list[Event]) -> list[tuple[str | None, str]]:
    return [(e.command_id, e.payload.delta) for e in events if isinstance(e, TextEvent)]


async def _settle() -> None:
    """Let the worker run until it waits for more work."""
    for _ in range(10):
        await asyncio.sleep(0)


async def test_first_order_is_queued_at_position_one_with_a_new_command_id(bus: EventBus) -> None:
    subscription = bus.subscribe()
    queue = CommandQueue(bus, ScriptedBrain(), StubActions(), maxsize=20, clock=_clock)

    accepted = queue.enqueue_command("hola")

    assert len(accepted.command_id) == 32
    assert accepted.position == 1
    assert _states(_drain(subscription)) == [("queued", accepted.command_id)]
    assert queue.enqueue_command("otra").command_id != accepted.command_id


async def test_simple_order_emits_queued_thinking_text_done_then_idle(bus: EventBus) -> None:
    subscription = bus.subscribe()
    brain = ScriptedBrain(events=[Status(state="thinking"), Text(delta="Hola"), Done(None)])
    queue = CommandQueue(bus, brain, StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    accepted = queue.enqueue_command("hola")
    await _settle()
    worker.cancel()

    events = _drain(subscription)
    assert [type(e) for e in events] == [
        StatusEvent,
        StatusEvent,
        TextEvent,
        DoneEvent,
        StatusEvent,
    ]
    assert [e.command_id for e in events] == [
        accepted.command_id,
        accepted.command_id,
        accepted.command_id,
        accepted.command_id,
        None,
    ]
    assert _states(events) == [
        ("queued", accepted.command_id),
        ("thinking", accepted.command_id),
        ("idle", None),
    ]


async def test_second_order_waits_behind_the_first_and_is_never_interleaved(bus: EventBus) -> None:
    subscription = bus.subscribe()
    brain = GatedBrain()
    queue = CommandQueue(bus, brain, StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    first = queue.enqueue_command("uno")
    await _settle()
    second = queue.enqueue_command("dos")
    brain.gate.set()
    await _settle()
    worker.cancel()

    assert second.position > first.position
    assert brain.texts == ["uno", "dos"]
    assert _texts(_drain(subscription)) == [(first.command_id, "uno"), (second.command_id, "dos")]


async def test_full_queue_refuses_the_order(bus: EventBus) -> None:
    queue = CommandQueue(bus, GatedBrain(), StubActions(), maxsize=1, clock=_clock)
    queue.enqueue_command("uno")

    with pytest.raises(QueueFullError):
        queue.enqueue_command("dos")


async def test_position_counts_the_order_that_is_running(bus: EventBus) -> None:
    brain = GatedBrain()
    queue = CommandQueue(bus, brain, StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_command("uno")
    await _settle()
    second = queue.enqueue_command("dos")
    third = queue.enqueue_command("tres")
    brain.gate.set()
    worker.cancel()

    assert second.position == 2
    assert third.position == 3


async def test_brain_failure_emits_a_generic_error_and_the_worker_lives_on(bus: EventBus) -> None:
    subscription = bus.subscribe()
    brain = ScriptedBrain(raises=True)
    queue = CommandQueue(bus, brain, StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    failed = queue.enqueue_command(SENTINEL)
    await _settle()
    assert not worker.done(), "a failed order must not stop the worker"
    brain.raises = False
    brain.events = [Text(delta="ok")]
    following = queue.enqueue_command("siguiente")
    await _settle()
    worker.cancel()

    events = _drain(subscription)
    errors = [e for e in events if isinstance(e, ErrorEvent)]
    assert [(e.command_id, e.payload.kind) for e in errors] == [
        (failed.command_id, "internal_error")
    ]
    assert SENTINEL not in errors[0].model_dump_json()
    assert (following.command_id, "ok") in _texts(events)


async def test_brain_error_event_is_forwarded_with_its_kind(bus: EventBus) -> None:
    subscription = bus.subscribe()
    brain = ScriptedBrain(events=[Error(kind="brain_unavailable", message="fixed text")])
    queue = CommandQueue(bus, brain, StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    accepted = queue.enqueue_command("x")
    await _settle()
    worker.cancel()

    errors = [e for e in _drain(subscription) if isinstance(e, ErrorEvent)]
    assert [(e.command_id, e.payload.kind) for e in errors] == [
        (accepted.command_id, "brain_unavailable")
    ]


async def test_translation_covers_tool_quota_and_done(bus: EventBus) -> None:
    subscription = bus.subscribe()
    quota = QuotaInfo(
        five_hour_pct=12.0, seven_day_pct=3.0, five_hour_resets_at=1, seven_day_resets_at=2
    )
    brain = ScriptedBrain(
        events=[
            ToolUse(name="mcp__x", allowed=False, reason="r", rule="catalog"),
            Quota(info=quota),
            Done(session_id="s-1"),
        ]
    )
    queue = CommandQueue(bus, brain, StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_command("x")
    await _settle()
    worker.cancel()

    events = _drain(subscription)
    tools = [e for e in events if isinstance(e, ToolEvent)]
    quotas = [e for e in events if isinstance(e, QuotaEvent)]
    dones = [e for e in events if isinstance(e, DoneEvent)]
    assert [(t.payload.name, t.payload.allowed, t.payload.rule) for t in tools] == [
        ("mcp__x", False, "catalog")
    ]
    assert [q.payload.five_hour_pct for q in quotas] == [12.0]
    assert [d.payload.session_id for d in dones] == ["s-1"]
    assert bus.last_quota == quotas[0]


async def test_undo_expires_stale_proposals_before_running(bus: EventBus) -> None:
    actions = StubActions()
    queue = CommandQueue(bus, ScriptedBrain(), actions, maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_undo(4)
    await _settle()
    worker.cancel()

    assert actions.calls == ["expire", "undo:4"]


async def test_accept_and_reject_go_through_the_same_queue(bus: EventBus) -> None:
    actions = StubActions()
    queue = CommandQueue(bus, ScriptedBrain(), actions, maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_accept(5)
    queue.enqueue_reject(6)
    await _settle()
    worker.cancel()

    assert actions.calls == ["expire", "accept:5", "expire", "reject:6"]


async def test_reset_session_runs_in_the_queue(bus: EventBus) -> None:
    brain = GatedBrain()
    queue = CommandQueue(bus, brain, StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_reset_session()
    await _settle()
    worker.cancel()

    assert brain.texts == ["<reset>"]


async def test_command_id_is_visible_only_inside_the_running_order(bus: EventBus) -> None:
    seen: list[str | None] = []

    class Probe(ScriptedBrain):
        async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
            seen.append(current_command_id())
            yield Done(session_id=None)

    queue = CommandQueue(bus, Probe(), StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    accepted = queue.enqueue_command("x")
    await _settle()
    worker.cancel()

    assert seen == [accepted.command_id]
    assert current_command_id() is None


async def test_worker_stops_cleanly_when_cancelled(bus: EventBus) -> None:
    queue = CommandQueue(bus, ScriptedBrain(), StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())
    await _settle()

    worker.cancel()

    with pytest.raises(asyncio.CancelledError):
        await worker


def test_action_event_carries_the_order_and_no_content() -> None:
    change = ActionChange(
        action_id=3,
        action_type="executed",
        status="done",
        capability="calendar",
        description="Created a calendar event",
        reason=None,
    )

    event = action_event(change, command_id="abc", ts=NOW)

    assert isinstance(event, ActionEvent)
    assert event.command_id == "abc"
    assert event.payload.status == "done"
    assert "call_json" not in event.model_dump_json()


def test_proposal_event_has_no_command_id_outside_an_order() -> None:
    change = ActionChange(
        action_id=1,
        action_type="proposed",
        status="pending",
        capability="mail",
        description="Moved a message to the trash",
        reason=None,
    )

    event = action_event(change, command_id=None, ts=NOW)

    assert event.command_id is None
    assert event.model_dump(mode="json")["v"] == 1


@dataclass
class OutcomeActions:
    """Answers every operation with the same ``ActionOutcome`` (the service is not involved)."""

    outcome: ActionOutcome

    async def undo(self, action_id: int) -> object:
        return self.outcome

    async def accept(self, action_id: int) -> object:
        return self.outcome

    async def reject(self, action_id: int) -> object:
        return self.outcome

    async def expire_stale(self) -> int:
        return 0


OPERATIONS: dict[str, str] = {"undo": "undone", "accept": "accepted", "reject": "rejected"}
NO_TRANSITION = ("not_found", "invalid_state", "not_undoable", "state_changed", "internal_error")
TRANSITIONED = ("undo_failed", "failed", "expired", "internal_error")


def _enqueue_operation(queue: CommandQueue, operation: str) -> Accepted:
    if operation == "undo":
        return queue.enqueue_undo(7)
    if operation == "accept":
        return queue.enqueue_accept(7)
    return queue.enqueue_reject(7)


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
@pytest.mark.parametrize("reason", NO_TRANSITION)
async def test_refused_action_without_transition_emits_action_rejected(
    bus: EventBus, operation: str, reason: str
) -> None:
    subscription = bus.subscribe()
    actions = OutcomeActions(ActionOutcome(ok=False, status=None, reason=reason))
    queue = CommandQueue(bus, ScriptedBrain(), actions, maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    accepted = _enqueue_operation(queue, operation)
    await _settle()
    worker.cancel()

    errors = [e for e in _drain(subscription) if isinstance(e, ErrorEvent)]
    assert [(e.command_id, e.payload.kind, e.payload.message) for e in errors] == [
        (
            accepted.command_id,
            "action_rejected",
            f"action not {OPERATIONS[operation]}: {reason}",
        )
    ]


@pytest.mark.parametrize("operation", sorted(OPERATIONS))
@pytest.mark.parametrize("reason", TRANSITIONED)
async def test_refused_action_with_a_transition_only_emits_its_action_event(
    bus: EventBus, operation: str, reason: str
) -> None:
    subscription = bus.subscribe()
    actions = OutcomeActions(ActionOutcome(ok=False, status="undo_failed", reason=reason))
    queue = CommandQueue(bus, ScriptedBrain(), actions, maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    _enqueue_operation(queue, operation)
    await _settle()
    worker.cancel()

    assert not [e for e in _drain(subscription) if isinstance(e, ErrorEvent)]


async def test_successful_action_emits_no_error(bus: EventBus) -> None:
    subscription = bus.subscribe()
    actions = OutcomeActions(ActionOutcome(ok=True, status="undone", reason=None))
    queue = CommandQueue(bus, ScriptedBrain(), actions, maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    queue.enqueue_undo(7)
    await _settle()
    worker.cancel()

    assert not [e for e in _drain(subscription) if isinstance(e, ErrorEvent)]


async def test_a_task_created_before_the_order_sees_the_order_in_progress(bus: EventBus) -> None:
    """The SDK's hook task is created when its client connects and outlives the orders of the
    session. Its hooks publish the ``action`` events, so it must see the order that is running,
    not the one that was current when it was created (F-04)."""
    seen: list[str | None] = []
    go = asyncio.Event()
    recorded = asyncio.Event()

    async def hook_task() -> None:
        await go.wait()
        seen.append(current_command_id())
        recorded.set()

    class Probe(ScriptedBrain):
        async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
            go.set()
            await asyncio.wait_for(recorded.wait(), timeout=2)
            yield Done(session_id=None)

    hook = asyncio.create_task(hook_task())
    queue = CommandQueue(bus, Probe(), StubActions(), maxsize=20, clock=_clock)
    worker = asyncio.create_task(queue.run())

    accepted = queue.enqueue_command("x")
    await asyncio.wait_for(recorded.wait(), timeout=2)
    await asyncio.wait_for(hook, timeout=2)
    await _settle()
    worker.cancel()

    assert seen == [accepted.command_id]
    assert current_command_id() is None
