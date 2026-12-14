"""ActionsService: undo, accept, reject and expiry of actions (D-048, D-049, D-050).

Every operation runs under one ``asyncio.Lock``. Undo and accept run the authorized call in the
``exact`` context, so it goes through every filter layer again (D-049). A brain or store
failure becomes an ``ActionOutcome`` with ``ok=False``; nothing is raised to the caller.

Known gap: the brain executes the call before the status changes, so a crash between the two
(a store error right after a successful call) leaves the action in its previous status.
"""

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from jarvis.actions.registry import (
    ACTIONS_LOGGER,
    ActionsRegistry,
    canonical_call_json,
    parse_call_json,
)
from jarvis.brain.base import Brain, BrainRequest, Error, ToolUse
from jarvis.store.repositories import ActionRecord, ActionStatus, ActionType
from jarvis.tools.model import Context, ToolCall

# Undo is allowed from these statuses (D-049; undo_failed may retry).
_UNDOABLE: frozenset[ActionStatus] = frozenset({"done", "accepted", "undo_failed"})
_BRAIN_ERROR = "brain_error"
_NOT_EXECUTED = "not_executed"


@dataclass(frozen=True)
class ActionChange:
    """What the bus receives on each transition: identifiers and status, never content (D-050)."""

    action_id: int
    action_type: ActionType
    status: ActionStatus
    capability: str
    description: str
    reason: str | None


@dataclass(frozen=True)
class ActionOutcome:
    ok: bool
    status: ActionStatus | None
    reason: str | None


@dataclass(frozen=True)
class _ExactRun:
    ok: bool
    reason: str | None
    response: Any = None


Publish = Callable[[ActionChange], Awaitable[None] | None]
BrainSource = Brain | Callable[[], Brain]
Clock = Callable[[], Any]


class ActionsService:
    def __init__(
        self,
        registry: ActionsRegistry,
        brain: BrainSource,
        publish: Publish,
        *,
        clock: Clock,
    ) -> None:
        self._registry = registry
        self._brain_source = brain
        self._brain: Brain | None = None
        self._publish = publish
        self._clock = clock
        self._lock = asyncio.Lock()
        self._logger = logging.getLogger(ACTIONS_LOGGER)

    # ---- public operations (each serialized by the lock) --------------------

    async def undo(self, action_id: int) -> ActionOutcome:
        async with self._lock:
            return await self._guarded(self._undo, action_id)

    async def accept(self, action_id: int) -> ActionOutcome:
        async with self._lock:
            return await self._guarded(self._accept, action_id)

    async def reject(self, action_id: int) -> ActionOutcome:
        async with self._lock:
            return await self._guarded(self._reject, action_id)

    async def expire_stale(self) -> int:
        """Expire every pending proposal past its deadline. Returns how many changed."""
        async with self._lock:
            try:
                expired = 0
                for record in self._registry.pending_expired():
                    if self._registry.transition(record.id, "pending", "expired"):
                        await self._notify(record, "expired", "expired")
                        expired += 1
                return expired
            except Exception as exc:
                self._log_failure("expire_stale", exc)
                return 0

    # ---- operations -----------------------------------------------------------

    async def _undo(self, action_id: int) -> ActionOutcome:
        record = self._registry.get(action_id)
        if record is None:
            return ActionOutcome(ok=False, status=None, reason="not_found")
        if record.status not in _UNDOABLE:
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        inverse = _parse_or_none(record.inverse_json)
        if inverse is None:
            return ActionOutcome(ok=False, status=record.status, reason="not_undoable")

        run = await self._run_exact(inverse, f"undo action {record.id}")
        if run.ok:
            return await self._move(record, "undone", None, ok=True)
        return await self._move(record, "undo_failed", run.reason, ok=False)

    async def _accept(self, action_id: int) -> ActionOutcome:
        record = self._registry.get(action_id)
        if record is None:
            return ActionOutcome(ok=False, status=None, reason="not_found")
        if record.status != "pending":
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        if self._registry.is_expired(record):
            return await self._move(record, "expired", "expired", ok=False)

        call = _parse_or_none(record.call_json)
        if call is None:
            return await self._move(record, "failed", "invalid_call", ok=False)

        run = await self._run_exact(call, f"accept action {record.id}")
        if not run.ok:
            return await self._move(record, "failed", run.reason, ok=False)

        inverse = self._inverse(call, run.response)
        outcome = await self._move(record, "accepted", None, ok=True)
        if outcome.ok and inverse is not None:
            self._registry.set_inverse(record.id, canonical_call_json(inverse))
        return outcome

    async def _reject(self, action_id: int) -> ActionOutcome:
        record = self._registry.get(action_id)
        if record is None:
            return ActionOutcome(ok=False, status=None, reason="not_found")
        if record.status != "pending":
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        return await self._move(record, "rejected", None, ok=True)

    # ---- helpers ----------------------------------------------------------------

    async def _run_exact(self, call: ToolCall, text: str) -> _ExactRun:
        """Run ``call`` in the exact context and tell whether it executed."""
        self._registry.start_exact()
        allowed_seen = False
        denied_rule: str | None = None
        brain_error = False
        try:
            brain = self._get_brain()
            async for event in brain.run(
                BrainRequest(text=text, context=Context.EXACT, exact_call=call)
            ):
                if isinstance(event, ToolUse):
                    if not event.allowed:
                        denied_rule = denied_rule or event.rule
                    elif event.name == call.name:
                        allowed_seen = True
                elif isinstance(event, Error):
                    brain_error = True
        except Exception as exc:
            self._log_failure("exact run", exc)
            brain_error = True
        result = self._registry.take_exact()

        if denied_rule is not None:
            return _ExactRun(ok=False, reason=denied_rule)
        if brain_error:
            return _ExactRun(ok=False, reason=_BRAIN_ERROR)
        if not allowed_seen or result is None:
            return _ExactRun(ok=False, reason=_NOT_EXECUTED)
        if canonical_call_json(result.call) != canonical_call_json(call):
            return _ExactRun(ok=False, reason=_NOT_EXECUTED)
        return _ExactRun(ok=True, reason=None, response=result.response)

    def _get_brain(self) -> Brain:
        if self._brain is None:
            source = self._brain_source
            self._brain = source() if callable(source) else source
        return self._brain

    def _inverse(self, call: ToolCall, response: Any) -> ToolCall | None:
        try:
            return self._registry.inverse_for(call, response)
        except Exception as exc:
            self._log_failure("inverse", exc)
            return None

    async def _move(
        self, record: ActionRecord, new: ActionStatus, reason: str | None, *, ok: bool
    ) -> ActionOutcome:
        """Compare-and-set from the status we read; on success, publish the change."""
        if not self._registry.transition(record.id, record.status, new):
            current = self._registry.get(record.id)
            status = current.status if current is not None else None
            return ActionOutcome(ok=False, status=status, reason="state_changed")
        await self._notify(record, new, reason)
        return ActionOutcome(ok=ok, status=new, reason=reason)

    async def _notify(self, record: ActionRecord, status: ActionStatus, reason: str | None) -> None:
        change = ActionChange(
            action_id=record.id,
            action_type=record.action_type,
            status=status,
            capability=record.capability,
            description=record.description,
            reason=reason,
        )
        try:
            result = self._publish(change)
            if inspect.isawaitable(result):
                await result
        except Exception as exc:
            self._log_failure("publish", exc)

    async def _guarded(
        self, operation: Callable[[int], Awaitable[ActionOutcome]], action_id: int
    ) -> ActionOutcome:
        try:
            return await operation(action_id)
        except Exception as exc:
            self._log_failure("operation", exc)
            return ActionOutcome(ok=False, status=None, reason="internal_error")

    def _log_failure(self, where: str, exc: BaseException) -> None:
        self._logger.error(
            "action operation failed",
            extra={"event": "action", "where": where, "error": type(exc).__name__},
        )


def _parse_or_none(raw: str | None) -> ToolCall | None:
    if raw is None:
        return None
    try:
        return parse_call_json(raw)
    except ValueError:
        return None
