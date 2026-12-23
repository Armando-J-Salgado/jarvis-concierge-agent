"""ActionsService: undo, accept, reject and expiry of actions (D-048, D-049, D-050).

Every operation runs under one ``asyncio.Lock``. Undo and accept run the authorized calls in the
``exact`` context, so they go through every filter layer again (D-049). An action can hold a
batch of calls (plan § 7: deletions in chunks of 20); the batch is one exact order and it counts
as done only if every call executed. A brain or store failure becomes an ``ActionOutcome`` with
``ok=False``; nothing is raised to the caller.

Known gap: the brain executes the calls before the status changes, so a crash between the two
(a store error right after a successful call) leaves the action in its previous status.
"""

import asyncio
import inspect
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from jarvis.actions.changes import ActionChange, change_of
from jarvis.actions.registry import (
    ACTIONS_LOGGER,
    ActionsRegistry,
    ExactResult,
    as_calls,
    canonical_call_json,
    canonical_calls_json,
    parse_calls_json,
)
from jarvis.brain.base import Brain, BrainRequest, Error, ToolUse
from jarvis.store.repositories import ActionRecord, ActionStatus
from jarvis.tools.model import Context, ToolCall

QUESTION_TYPE = "question"
# Most inverse calls of one undo batch (plan phase 4, § 7): the exact batch limit of the cleanup.
MAX_GROUP_CALLS = 20

# Undo is allowed from these statuses (D-049; undo_failed may retry).
_UNDOABLE: frozenset[ActionStatus] = frozenset({"done", "accepted", "undo_failed"})
_BRAIN_ERROR = "brain_error"
_NOT_EXECUTED = "not_executed"
_PARTIAL = "partial"


@dataclass(frozen=True)
class ActionOutcome:
    ok: bool
    status: ActionStatus | None
    reason: str | None


@dataclass(frozen=True)
class _ExactRun:
    ok: bool
    reason: str | None
    executed: tuple[ExactResult, ...] = ()


Publish = Callable[[ActionChange], Awaitable[None] | None]
Settled = Callable[[ActionRecord], None]
BrainSource = Brain | Callable[[], Brain]
Clock = Callable[[], Any]


class RuleChangeError(Exception):
    """A rule change that cannot be applied or undone; ``code`` is the reason (no content)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class RuleChanges(Protocol):
    """Accept and undo of a proposal that changes reglas-correo.yaml (D-087). Not a batch in the
    exact context: it writes the file, so the brain never runs for it."""

    def is_change(self, record: ActionRecord) -> bool: ...

    def apply(self, record: ActionRecord) -> str:
        """Apply the change; returns the inverse to store. Raises ``RuleChangeError``."""
        ...

    def revert(self, record: ActionRecord) -> None:
        """Undo the change. Raises ``RuleChangeError``."""
        ...


class ActionsService:
    def __init__(
        self,
        registry: ActionsRegistry,
        brain: BrainSource,
        publish: Publish,
        *,
        clock: Clock,
        settled: Settled | None = None,
        rule_changes: RuleChanges | None = None,
    ) -> None:
        self._registry = registry
        self._brain_source = brain
        self._brain: Brain | None = None
        self._publish = publish
        self._clock = clock
        self._settled = settled
        self._rule_changes = rule_changes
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

    async def undo_batch(self, action_ids: Sequence[int]) -> ActionOutcome:
        """Undoes the actions of one inbox cleanup batch (plan phase 4, § 7). Their inverses run in
        exact batches of at most ``MAX_GROUP_CALLS`` calls, in order (D-049, D-055); the undo of a
        trash is allowed outside a pass (D-086). A batch whose run fails stops there: its actions
        become ``undo_failed`` and the later ones keep their status."""
        async with self._lock:
            try:
                return await self._undo_batch(action_ids)
            except Exception as exc:
                self._log_failure("undo batch", exc)
                return ActionOutcome(ok=False, status=None, reason="internal_error")

    async def keep(self, action_id: int) -> ActionOutcome:
        """Keeps a done action: it leaves the panel and can no longer be undone. Runs no connector
        (D-091)."""
        async with self._lock:
            return await self._guarded(self._keep, action_id)

    async def keep_all(self) -> int:
        """Keeps every done action Keep can settle (D-091). Returns how many changed."""
        async with self._lock:
            try:
                kept = 0
                for record in self._registry.keepable_records():
                    if self._registry.transition(record.id, "done", "kept"):
                        await self._notify(record, "kept", None)
                        kept += 1
                return kept
            except Exception as exc:
                self._log_failure("keep_all", exc)
                return 0

    async def expire_stale(self) -> int:
        """Expire every pending proposal past its deadline. Returns how many changed."""
        async with self._lock:
            try:
                expired = 0
                for record in self._registry.pending_expired():
                    if self._registry.transition(record.id, "pending", "expired", "expired"):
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
        if not _undoable(record):
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        changes = self._rule_changes
        if changes is not None and changes.is_change(record):
            return await self._undo_rule_change(record, changes)
        inverses = _parse_or_none(record.inverse_json)
        if inverses is None:
            return ActionOutcome(ok=False, status=record.status, reason="not_undoable")

        run = await self._run_exact(inverses, f"undo action {record.id}", undo=True)
        if run.ok:
            outcome = await self._move(record, "undone", None, ok=True)
            if outcome.ok:
                self._after_settle(record)
            return outcome
        return await self._move(record, "undo_failed", run.reason, ok=False)

    async def _undo_batch(self, action_ids: Sequence[int]) -> ActionOutcome:
        plans: list[tuple[ActionRecord, list[ToolCall]]] = []
        for action_id in action_ids:
            record = self._registry.get(action_id)
            if record is None:
                return ActionOutcome(ok=False, status=None, reason="not_found")
            if not _undoable(record):
                return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
            inverses = _parse_or_none(record.inverse_json)
            if inverses is None:
                return ActionOutcome(ok=False, status=record.status, reason="not_undoable")
            plans.append((record, inverses))
        for chunk in _group_by_calls(plans, MAX_GROUP_CALLS):
            calls = [call for _, inverses in chunk for call in inverses]
            run = await self._run_exact(calls, "undo batch", undo=True)
            new_status: ActionStatus = "undone" if run.ok else "undo_failed"
            for record, _ in chunk:
                self._registry.transition(record.id, record.status, new_status, run.reason)
            if not run.ok:
                return ActionOutcome(ok=False, status=None, reason=run.reason)
        return ActionOutcome(ok=True, status=None, reason=None)

    async def _accept(self, action_id: int) -> ActionOutcome:
        record = self._registry.get(action_id)
        if record is None:
            return ActionOutcome(ok=False, status=None, reason="not_found")
        if record.status != "pending" or record.action_type == QUESTION_TYPE:
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        if self._registry.is_expired(record):
            return await self._move(record, "expired", "expired", ok=False)
        changes = self._rule_changes
        if changes is not None and changes.is_change(record):
            return await self._accept_rule_change(record, changes)

        calls = _parse_or_none(record.call_json)
        if calls is None:
            return await self._move(record, "failed", "invalid_call", ok=False)

        run = await self._run_exact(calls, f"accept action {record.id}")
        if not run.ok and run.reason == _PARTIAL:
            return await self._settle_partial(record, run)
        if not run.ok:
            return await self._move(record, "failed", run.reason, ok=False)

        inverses = self._inverse_batch(run.executed)
        outcome = await self._move(record, "accepted", None, ok=True)
        if outcome.ok:
            self._after_settle(record)
            if inverses:
                self._registry.set_inverse(record.id, canonical_calls_json(inverses))
        return outcome

    async def _settle_partial(self, record: ActionRecord, run: _ExactRun) -> ActionOutcome:
        """A batch that ran only in part: ``failed`` with reason ``partial``, and the inverse of the
        calls that did run, so the user can undo what was changed (plan § 7)."""
        inverses = self._inverse_batch(run.executed)
        outcome = await self._move(record, "failed", _PARTIAL, ok=False)
        moved = outcome.reason == _PARTIAL
        if moved and inverses:
            self._registry.set_inverse(record.id, canonical_calls_json(inverses))
        return outcome

    async def _keep(self, action_id: int) -> ActionOutcome:
        """Only a done executed write with an inverse, outside a cleanup batch, can be kept. A batch
        is kept or undone by the cleanup view (D-091)."""
        record = self._registry.get(action_id)
        if record is None:
            return ActionOutcome(ok=False, status=None, reason="not_found")
        if record.status != "done" or record.action_type != "executed":
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        if record.batch_id is not None:
            return ActionOutcome(ok=False, status=record.status, reason="batch")
        if record.inverse_json is None:
            return ActionOutcome(ok=False, status=record.status, reason="not_undoable")
        return await self._move(record, "kept", None, ok=True)

    async def _reject(self, action_id: int) -> ActionOutcome:
        record = self._registry.get(action_id)
        if record is None:
            return ActionOutcome(ok=False, status=None, reason="not_found")
        if record.status != "pending" or record.action_type == QUESTION_TYPE:
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        return await self._move(record, "rejected", None, ok=True)

    async def _accept_rule_change(
        self, record: ActionRecord, changes: RuleChanges
    ) -> ActionOutcome:
        """Write the rule (D-087). The file is written before the status moves: if the move
        loses a race, the rule is in the file and the action stays pending (lock: one at a time)."""
        try:
            inverse = changes.apply(record)
        except RuleChangeError as exc:
            return await self._move(record, "failed", exc.code, ok=False)
        outcome = await self._move(record, "accepted", None, ok=True)
        if outcome.ok:
            self._registry.set_inverse(record.id, inverse)
        return outcome

    async def _undo_rule_change(self, record: ActionRecord, changes: RuleChanges) -> ActionOutcome:
        try:
            changes.revert(record)
        except RuleChangeError as exc:
            return await self._move(record, "undo_failed", exc.code, ok=False)
        return await self._move(record, "undone", None, ok=True)

    # ---- helpers ----------------------------------------------------------------

    async def _run_exact(
        self, calls: Sequence[ToolCall], text: str, *, undo: bool = False
    ) -> _ExactRun:
        """Run ``calls`` in the exact context and tell whether all of them executed. ``undo`` marks
        the inverse of an executed action (D-086), which the mail gate admits outside a pass."""
        self._registry.start_exact()
        denied_rule: str | None = None
        brain_error = False
        tool_uses = 0
        try:
            brain = self._get_brain()
            async for event in brain.run(
                BrainRequest(text=text, context=Context.EXACT, exact_calls=tuple(calls), undo=undo)
            ):
                if isinstance(event, ToolUse):
                    tool_uses += 1
                    if not event.allowed:
                        denied_rule = denied_rule or event.rule
                elif isinstance(event, Error):
                    brain_error = True
        except Exception as exc:
            self._log_failure("exact run", exc)
            brain_error = True
        executed = tuple(self._registry.take_exact())

        if denied_rule is not None:
            return _ExactRun(ok=False, reason=denied_rule)
        if brain_error:
            return _ExactRun(ok=False, reason=_BRAIN_ERROR)
        if not _same_calls(executed, calls):
            self._log_unrun(len(calls), len(executed), tool_uses)
            if executed:
                return _ExactRun(ok=False, reason=_PARTIAL, executed=executed)
            return _ExactRun(ok=False, reason=_NOT_EXECUTED)
        return _ExactRun(ok=True, reason=None, executed=executed)

    def _get_brain(self) -> Brain:
        if self._brain is None:
            source = self._brain_source
            self._brain = source() if callable(source) else source
        return self._brain

    def _inverse_batch(self, executed: Sequence[ExactResult]) -> list[ToolCall] | None:
        """The inverse of every executed call, in order, as one batch. None unless every call has an
        inverse: a partly undoable batch is not undoable (D-049)."""
        batch: list[ToolCall] = []
        for done in executed:
            try:
                calls = as_calls(self._registry.inverse_for(done.call, done.response))
            except Exception as exc:
                self._log_failure("inverse", exc)
                return None
            if calls is None:
                return None
            batch.extend(calls)
        return batch

    def _after_settle(self, record: ActionRecord) -> None:
        """Tells the owner of a settled action (e.g. the TO-DO refresh, D-057). Never raises."""
        if self._settled is None:
            return
        try:
            self._settled(record)
        except Exception as exc:
            self._log_failure("settled", exc)

    async def _move(
        self, record: ActionRecord, new: ActionStatus, reason: str | None, *, ok: bool
    ) -> ActionOutcome:
        """Compare-and-set from the status we read; on success, publish the change."""
        if not self._registry.transition(record.id, record.status, new, reason):
            current = self._registry.get(record.id)
            status = current.status if current is not None else None
            return ActionOutcome(ok=False, status=status, reason="state_changed")
        await self._notify(record, new, reason)
        return ActionOutcome(ok=ok, status=new, reason=reason)

    async def _notify(self, record: ActionRecord, status: ActionStatus, reason: str | None) -> None:
        change = change_of(record, status, reason)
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

    def _log_unrun(self, planned: int, executed: int, tool_uses: int) -> None:
        """An exact order that did not run all its calls: the counts only, never the calls (D-050).
        ``tool_uses`` tells whether the model asked for any tool at all."""
        self._logger.warning(
            "exact order did not run all its calls",
            extra={
                "event": "action",
                "reason": f"planned={planned} executed={executed} tool_uses={tool_uses}",
            },
        )

    def _log_failure(self, where: str, exc: BaseException) -> None:
        # The exception name goes in ``reason``: the formatter writes no other field (D-050).
        self._logger.error(
            "action operation failed: %s",
            where,
            extra={"event": "action", "reason": type(exc).__name__},
        )


def _same_calls(executed: Sequence[ExactResult], planned: Sequence[ToolCall]) -> bool:
    """True if the executed calls are exactly the planned ones (each once, any order)."""
    done = sorted(canonical_call_json(item.call) for item in executed)
    return done == sorted(canonical_call_json(call) for call in planned)


def _group_by_calls(
    plans: Sequence[tuple[ActionRecord, list[ToolCall]]], limit: int
) -> list[list[tuple[ActionRecord, list[ToolCall]]]]:
    """Groups the actions, in order, so that each group has at most ``limit`` inverse calls. An
    action's own inverses never go to two groups (a trash has two)."""
    groups: list[list[tuple[ActionRecord, list[ToolCall]]]] = []
    size = 0
    for plan in plans:
        cost = len(plan[1])
        if not groups or size + cost > limit:
            groups.append([])
            size = 0
        groups[-1].append(plan)
        size += cost
    return groups


def _parse_or_none(raw: str | None) -> list[ToolCall] | None:
    if raw is None:
        return None
    try:
        return parse_calls_json(raw)
    except ValueError:
        return None


def _undoable(record: ActionRecord) -> bool:
    """Undo is allowed from the undoable statuses, and from ``failed`` only for a partial batch
    that kept its inverse (plan § 7)."""
    if record.status in _UNDOABLE:
        return True
    return (
        record.status == "failed" and record.reason == _PARTIAL and record.inverse_json is not None
    )
