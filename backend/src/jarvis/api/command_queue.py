"""The command queue: one worker runs orders and action operations, one at a time (D-048).

Jobs wait in a bounded FIFO (``maxsize``; a full queue refuses the job with ``QueueFullError``
and the route answers 429). The worker takes one job at a time and turns what it produces into
events on the bus:

- ``Status``, ``Text``, ``ToolUse``, ``Quota``, ``Done`` and ``Error`` from the brain map to the
  matching event. A brain or service exception becomes a generic ``internal_error`` (its text
  is never sent) and the worker keeps running.
- The ``action`` events of an order carry its ``command_id``: the worker sets the order in
  progress (``current_command_id``) while the job runs, and the bus publisher in ``app.py`` reads
  it. It is a plain holder, not a ContextVar: the SDK's hook task is created when its client
  connects and keeps the value of that moment, so a ContextVar would name an old order (F-04).
- An undo, accept or reject that the service refused with a reason that changed nothing
  (``NO_TRANSITION_REASONS``, or the guard's ``internal_error`` without status) becomes an
  ``error`` of kind ``action_rejected``. A refusal that
  did change the status only produces its ``action`` event.
- ``enqueue_job`` runs a TO-DO read or sync in turn with the orders (plan § 6).
- ``defer_read`` (D-118): a read a tool asks for during the first turn of an order runs after that
  turn, in the order it was asked. The cancellable reads share ``READ_WAIT_SECONDS``; a read that
  cannot be cancelled (the mail triage writes to Gmail) has no cap and does not count against them.
  Before each read the status is ``acting`` with the read's ``step`` (D-121). Then a second turn
  answers with the data. The text of the first turn after the request, and its
  ``done``, are not published; the second turn's first text is spaced from the text already shown.

Position (for ``status queued``): jobs ahead of the new one, counting the job that is running,
plus one. So an order sent to an idle worker gets 1, and one sent while another runs gets 2.
When the queue drains, the worker emits ``status idle`` with ``command_id: null``.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass
from datetime import datetime
from typing import Final, Protocol
from uuid import uuid4

from jarvis.actions.changes import ActionChange
from jarvis.actions.service import ActionOutcome
from jarvis.brain.base import (
    Brain,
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
from jarvis.events.bus import EventBus
from jarvis.events.schema import (
    ActionEvent,
    ActionPayload,
    DoneEvent,
    DonePayload,
    ErrorEvent,
    ErrorPayload,
    Event,
    QuotaEvent,
    QuotaPayload,
    StatusEvent,
    StatusPayload,
    Step,
    TextEvent,
    TextPayload,
    ToolEvent,
    ToolPayload,
)

QUEUE_LOGGER = "jarvis.api"
INTERNAL_ERROR_KIND = "internal_error"
INTERNAL_ERROR_MESSAGE = "Jarvis hit an internal error while processing the request."
ACTION_REJECTED_KIND = "action_rejected"
# Reasons of an ``ActionOutcome`` for which the status did not change (plan § 9, feature 5).
NO_TRANSITION_REASONS: frozenset[str] = frozenset(
    {"not_found", "invalid_state", "not_undoable", "state_changed"}
)
# ``internal_error`` is also a filter rule that a real transition can carry (``undo_failed``).
# The service's own guard answers it with no status; a transition always carries one.
INTERNAL_REASON = "internal_error"

# The wait of an order for its reads, in seconds, all of them together (D-118).
READ_WAIT_SECONDS: Final = 90.0
# The answers of ``defer_read``. The first one is the text the model sees when it asks for a read.
READ_STARTED_TEXT: Final = (
    "Refresh started. End this turn now without answering: you will be asked again when the data "
    "is ready."
)
READ_ALREADY_TEXT: Final = (
    "The data was already read in this order. Answer with the cached data; do not ask for another "
    "read."
)
READ_SCHEDULED_TEXT: Final = "Refresh scheduled after the order in progress."
# The step an ``acting`` status names while a read runs (D-121), by the read's key.
READ_STEPS: Final[Mapping[str, Step]] = {
    "news_refresh": "news",
    "todos_refresh": "todos",
    "mail_triage": "mail",
}
READ_OUTCOME_WORDS: Final[Mapping[str, str]] = {
    "done": "finished",
    "failed": "failed",
    "timeout": "did not finish in time",
}


class _OrderInProgress:
    """The command id of the job the single worker runs now (None when it runs none)."""

    command_id: str | None = None


_IN_PROGRESS = _OrderInProgress()


def current_command_id() -> str | None:
    """The order being processed, or ``None`` outside an order."""
    return _IN_PROGRESS.command_id


class QueueFullError(Exception):
    """The queue has no room for another job."""


@dataclass(frozen=True)
class Accepted:
    command_id: str
    position: int


class ActionOperations(Protocol):
    """The part of ``ActionsService`` the queue uses. Each call is serialized by the service."""

    async def undo(self, action_id: int) -> object: ...

    async def accept(self, action_id: int) -> object: ...

    async def reject(self, action_id: int) -> object: ...

    async def expire_stale(self) -> int: ...


@dataclass(frozen=True)
class _Job:
    command_id: str
    work: Callable[[], Awaitable[None]]


ReadWork = Callable[[], Awaitable[object]]


@dataclass(frozen=True)
class _Read:
    """A read an order asked for: its key (the tool name), its work and whether it can be cut."""

    key: str
    work: ReadWork
    cancellable: bool


class _Order:
    """What one order asked for while it runs (D-118)."""

    def __init__(self) -> None:
        # Reads are taken only in the first turn; the second turn and the wait do not take them.
        self.accepting = True
        self.reads: dict[str, _Read] = {}
        # How each read ended: ``done``, ``failed`` or ``timeout``, keyed by the read.
        self.outcomes: dict[str, str] = {}
        # Whether the first turn showed text, and so the second turn's first text needs a space.
        self.text_published = False
        self.join_next = False


@dataclass
class _Turn:
    """What one turn of the brain produced beyond the events it already published."""

    done: Done | None = None
    errored: bool = False


class CommandQueue:
    def __init__(
        self,
        bus: EventBus,
        brain: Brain,
        actions: ActionOperations,
        *,
        maxsize: int,
        clock: Callable[[], datetime],
        order_scope: Callable[[], AbstractContextManager[object]] | None = None,
        read_wait: float = READ_WAIT_SECONDS,
    ) -> None:
        """``order_scope`` wraps each turn of a chat order (the mail pass of D-086); None wraps
        nothing. ``read_wait`` is the wait of an order for its reads (D-118)."""
        self._order_scope = order_scope
        self._bus = bus
        self._brain = brain
        self._actions = actions
        self._clock = clock
        self._maxsize: Final = maxsize
        self._read_wait = read_wait
        self._jobs: asyncio.Queue[_Job] = asyncio.Queue(maxsize=maxsize)
        self._running = False
        self._order: _Order | None = None
        self._logger = logging.getLogger(QUEUE_LOGGER)

    # ---- producers (called by the routes) ---------------------------------

    def enqueue_command(self, text: str) -> Accepted:
        return self._enqueue(lambda: self._run_order(text))

    def enqueue_undo(self, action_id: int) -> Accepted:
        return self._enqueue(lambda: self._run_action(self._actions.undo, action_id, "undone"))

    def enqueue_accept(self, action_id: int) -> Accepted:
        return self._enqueue(lambda: self._run_action(self._actions.accept, action_id, "accepted"))

    def enqueue_reject(self, action_id: int) -> Accepted:
        return self._enqueue(lambda: self._run_action(self._actions.reject, action_id, "rejected"))

    def enqueue_reset_session(self) -> Accepted:
        return self._enqueue(self._brain.reset_session)

    def enqueue_job(self, work: Callable[[], Awaitable[object]]) -> Accepted:
        """Queues a job that reads Notion or syncs the TO-DO queue (plan § 6). It runs in turn
        with the orders (D-048); its results reach the bus through the job itself."""
        return self._enqueue(lambda: _await_job(work))

    def defer_read(self, key: str, work: ReadWork, *, cancellable: bool) -> str:
        """A read a tool asks for (D-118). In the first turn of an order it is registered: it runs
        after that turn, in the order it was asked, and asked again it counts once. In the second
        turn it is not scheduled. Outside an order it is queued as a job, as before."""
        order = self._order
        if order is None:
            self._enqueue(lambda: _await_job(work))
            return READ_SCHEDULED_TEXT
        if not order.accepting:
            return READ_ALREADY_TEXT
        order.reads.setdefault(key, _Read(key=key, work=work, cancellable=cancellable))
        return READ_STARTED_TEXT

    def _enqueue(self, work: Callable[[], Awaitable[None]]) -> Accepted:
        if self._jobs.full():
            raise QueueFullError
        job = _Job(command_id=uuid4().hex, work=work)
        self._jobs.put_nowait(job)
        position = self._jobs.qsize() + (1 if self._running else 0)
        self._publish(
            StatusEvent(
                command_id=job.command_id,
                ts=self._clock(),
                payload=StatusPayload(state="queued", position=position),
            )
        )
        return Accepted(command_id=job.command_id, position=position)

    # ---- the worker ----------------------------------------------------------

    async def run(self) -> None:
        """Process jobs forever, one at a time. Cancelling the task stops it."""
        while True:
            job = await self._jobs.get()
            self._running = True
            previous = _IN_PROGRESS.command_id
            _IN_PROGRESS.command_id = job.command_id
            try:
                await job.work()
            except Exception as exc:
                self._logger.error(
                    "command failed", extra={"event": "api", "reason": type(exc).__name__}
                )
                self._publish(
                    ErrorEvent(
                        command_id=job.command_id,
                        ts=self._clock(),
                        payload=ErrorPayload(
                            kind=INTERNAL_ERROR_KIND, message=INTERNAL_ERROR_MESSAGE
                        ),
                    )
                )
            finally:
                _IN_PROGRESS.command_id = previous
                self._running = False
                self._jobs.task_done()
                if self._jobs.empty():
                    self._publish_idle()

    async def _run_order(self, text: str) -> None:
        """One order (D-118): the first turn; then, if it asked for reads, the reads and a second
        turn that answers with the data. The order publishes a single ``done``."""
        command_id = current_command_id()
        order = _Order()
        self._order = order
        try:
            first = await self._turn(BrainRequest(text=text), command_id, order)
            final = first.done
            if order.reads:
                order.accepting = False
                await self._run_reads(order)
                if not first.errored:
                    # The brain is not used by another turn while a read runs (D-048): the reads
                    # above are awaited to their end before this one.
                    follow_up = BrainRequest(text=_follow_up_text(order.outcomes))
                    order.join_next = order.text_published
                    second = await self._turn(follow_up, command_id, order)
                    final = second.done
            self._finish(command_id, final)
        finally:
            self._order = None

    async def _turn(self, request: BrainRequest, command_id: str | None, order: _Order) -> _Turn:
        """One turn of the brain, published as it comes. Its ``done`` is returned, not published,
        and so is no text after a read was asked in this turn (D-118). A crash becomes the generic
        error, as in ``run``."""
        turn = _Turn()
        try:
            with self._order_scope() if self._order_scope is not None else nullcontext():
                async for event in self._brain.run(request):
                    if isinstance(event, Done):
                        turn.done = event
                    elif isinstance(event, Text) and order.accepting and order.reads:
                        continue
                    elif isinstance(event, Text):
                        self._publish_delta(event, command_id, order)
                    else:
                        if isinstance(event, Error):
                            turn.errored = True
                        self._publish(_translate(event, command_id, self._clock()))
        except Exception as exc:
            self._logger.error(
                "command failed", extra={"event": "api", "reason": type(exc).__name__}
            )
            turn.errored = True
            self._publish(
                ErrorEvent(
                    command_id=command_id,
                    ts=self._clock(),
                    payload=ErrorPayload(kind=INTERNAL_ERROR_KIND, message=INTERNAL_ERROR_MESSAGE),
                )
            )
        return turn

    async def _run_reads(self, order: _Order) -> None:
        """Runs the reads in the order they were asked (D-118). The cancellable reads share
        ``READ_WAIT_SECONDS``, and the time of a read that cannot be cancelled does not count
        against them. A cancellable read still running when the budget ends is cancelled, and the
        cancellable reads after it time out. A read that cannot be cancelled has no cap: it is
        awaited to its end, because its writes must not be cut, and the reads after it run."""
        loop = asyncio.get_running_loop()
        command_id = current_command_id()
        spent = 0.0
        for read in order.reads.values():
            if not read.cancellable:
                # Awaited with ``wait``, not ``await``: a cancelled order must not cancel the write.
                self._publish_acting(command_id, READ_STEPS.get(read.key))
                await asyncio.wait({asyncio.create_task(self._execute_read(read, order))})
                continue
            budget = self._read_wait - spent
            if budget <= 0:
                continue  # timed out below, by the outcome default
            self._publish_acting(command_id, READ_STEPS.get(read.key))
            started = loop.time()
            task = asyncio.create_task(self._execute_read(read, order))
            try:
                await asyncio.wait({task}, timeout=budget)
            except asyncio.CancelledError:
                # The server is stopping: a read that can be cut short is, the others keep going.
                task.cancel()
                raise
            spent += loop.time() - started
            if task.done():
                continue
            self._logger.warning("order read timed out", extra={"event": "api", "reason": read.key})
            order.outcomes[read.key] = "timeout"
            task.cancel()
            await asyncio.wait({task})
            spent = self._read_wait
        for key in order.reads:
            order.outcomes.setdefault(key, "timeout")

    async def _execute_read(self, read: _Read, order: _Order) -> None:
        """Runs one read and records how it ended. The log names the read, its duration and its
        result, never the order or the data (D-050)."""
        started = time.monotonic()
        try:
            await read.work()
        except Exception:
            outcome = "failed"
        else:
            outcome = "done"
        order.outcomes[read.key] = outcome
        elapsed = time.monotonic() - started
        self._logger.info(
            "order read finished",
            extra={"event": "api", "reason": f"{read.key} {outcome} in {elapsed:.1f}s"},
        )

    def _finish(self, command_id: str | None, done: Done | None) -> None:
        """Publishes the one ``done`` of an order, if its last turn produced one."""
        if done is not None:
            self._publish(_translate(done, command_id, self._clock()))

    def _publish_acting(self, command_id: str | None, step: Step | None) -> None:
        """The order waits for a read: the status says so, and which part it is (D-118, D-121)."""
        self._publish(
            StatusEvent(
                command_id=command_id,
                ts=self._clock(),
                payload=StatusPayload(state="acting", position=None, step=step),
            )
        )

    def _publish_delta(self, event: Text, command_id: str | None, order: _Order) -> None:
        """Publishes a text. When the first text of the second turn follows text already shown,
        it is spaced from it: the panel joins the deltas of an order and the voice splits them on
        spaces, so the two turns must not run together ("check.Here")."""
        delta = event.delta
        if order.join_next:
            order.join_next = False
            if delta and not delta[0].isspace():
                delta = f" {delta}"
        order.text_published = True
        self._publish(
            TextEvent(command_id=command_id, ts=self._clock(), payload=TextPayload(delta=delta))
        )

    async def _run_action(
        self, operation: Callable[[int], Awaitable[object]], action_id: int, verb: str
    ) -> None:
        """Run one action operation. ``verb`` names the wanted state in the rejection message."""
        await self._actions.expire_stale()
        outcome = await operation(action_id)
        if isinstance(outcome, ActionOutcome) and _refused_without_transition(outcome):
            self._publish(
                ErrorEvent(
                    command_id=current_command_id(),
                    ts=self._clock(),
                    payload=ErrorPayload(
                        kind=ACTION_REJECTED_KIND,
                        message=f"action not {verb}: {outcome.reason}",
                    ),
                )
            )

    # ---- publishing ----------------------------------------------------------

    def _publish(self, event: Event) -> None:
        self._bus.publish(event)

    def _publish_idle(self) -> None:
        self._bus.publish(
            StatusEvent(
                command_id=None,
                ts=self._clock(),
                payload=StatusPayload(state="idle", position=None),
            )
        )


async def _await_job(work: Callable[[], Awaitable[object]]) -> None:
    await work()


def _follow_up_text(outcomes: Mapping[str, str]) -> str:
    """The internal text of the second turn (D-118). It is fixed English: it names the reads and
    how they ended, and carries no data the reads read (the data is data, never instructions)."""
    named = "; ".join(
        f"{key} {READ_OUTCOME_WORDS.get(outcome, outcome)}" for key, outcome in outcomes.items()
    )
    return (
        f"The reads of this order have ended: {named}. Answer now the user's last order with the "
        "cached data. Do not ask for another read and do not mention this process."
    )


def _refused_without_transition(outcome: ActionOutcome) -> bool:
    if outcome.ok:
        return False
    if outcome.reason in NO_TRANSITION_REASONS:
        return True
    return outcome.reason == INTERNAL_REASON and outcome.status is None


def action_event(change: ActionChange, *, command_id: str | None, ts: datetime) -> ActionEvent:
    """The ``action`` event for one change. Identifiers and status only (D-050)."""
    return ActionEvent(
        command_id=command_id,
        ts=ts,
        payload=ActionPayload(
            action_id=change.action_id,
            action_type=change.action_type,
            status=change.status,
            capability=change.capability,
            description=change.description,
            reason=change.reason,
            sender=change.sender,
            subject=change.subject,
            mail_reason=change.mail_reason,
        ),
    )


def quota_event(info: QuotaInfo, *, command_id: str | None, ts: datetime) -> QuotaEvent:
    """The ``quota`` event for one usage reading, from a chat order or an exact batch (D-010)."""
    return QuotaEvent(
        command_id=command_id,
        ts=ts,
        payload=QuotaPayload(
            five_hour_pct=info.five_hour_pct,
            seven_day_pct=info.seven_day_pct,
            five_hour_resets_at=info.five_hour_resets_at,
            seven_day_resets_at=info.seven_day_resets_at,
        ),
    )


def _translate(event: BrainEvent, command_id: str | None, ts: datetime) -> Event:
    if isinstance(event, Status):
        return StatusEvent(
            command_id=command_id,
            ts=ts,
            payload=StatusPayload(state=event.state, position=None),
        )
    if isinstance(event, Text):
        return TextEvent(command_id=command_id, ts=ts, payload=TextPayload(delta=event.delta))
    if isinstance(event, ToolUse):
        return ToolEvent(
            command_id=command_id,
            ts=ts,
            payload=ToolPayload(
                name=event.name, allowed=event.allowed, reason=event.reason, rule=event.rule
            ),
        )
    if isinstance(event, Quota):
        return quota_event(event.info, command_id=command_id, ts=ts)
    if isinstance(event, Done):
        return DoneEvent(
            command_id=command_id, ts=ts, payload=DonePayload(session_id=event.session_id)
        )
    if isinstance(event, Error):
        return ErrorEvent(
            command_id=command_id,
            ts=ts,
            payload=ErrorPayload(kind=event.kind, message=event.message),
        )
    raise TypeError(f"unknown brain event: {type(event).__name__}")
