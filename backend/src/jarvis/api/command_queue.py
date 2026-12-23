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

Position (for ``status queued``): jobs ahead of the new one, counting the job that is running,
plus one. So an order sent to an idle worker gets 1, and one sent while another runs gets 2.
When the queue drains, the worker emits ``status idle`` with ``command_id: null``.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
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
    ) -> None:
        """``order_scope`` wraps each chat order (the mail pass of D-086); None wraps nothing."""
        self._order_scope = order_scope
        self._bus = bus
        self._brain = brain
        self._actions = actions
        self._clock = clock
        self._maxsize: Final = maxsize
        self._jobs: asyncio.Queue[_Job] = asyncio.Queue(maxsize=maxsize)
        self._running = False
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
        command_id = current_command_id()
        with self._order_scope() if self._order_scope is not None else nullcontext():
            async for event in self._brain.run(BrainRequest(text=text)):
                self._publish(_translate(event, command_id, self._clock()))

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
