"""Sync of the local TO-DO queue to Notion (plan § 6, D-003, D-049, D-055).

Each open change becomes one ``update_properties`` call: the Notion status name, plus the real date
that the change implies when it is still empty (``Start (actual)`` when the TO-DO starts,
``End (actual)`` when it finishes; a real date already in Notion is never overwritten). The inverse
of the call sets the previous status and clears the dates this call wrote, built from the
``Original`` the queue kept (the cache's values before the change).

The batches are exact (up to ``batch_size`` calls per brain turn). A call that is not executed,
or whose response is a connector error, leaves its change ``failed`` (or pending) for the next
sync; the others are not affected. Each uploaded change is recorded once, with its inverse.
A change is ``syncing`` while its batch is in flight (plan § 6). A new change made meanwhile waits
in its own row, computed against what that batch will leave in Notion (``expected_after``).
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from jarvis.actions.describe import describe_todo_status
from jarvis.actions.registry import ActionsRegistry, is_connector_error
from jarvis.brain.base import ExactResult
from jarvis.config.schemas import NotionDateProperties, NotionStatusMap
from jarvis.store.repositories import QueueItem, QueueRepository
from jarvis.todos.calls import STATUS_PROPERTY, update_call
from jarvis.todos.model import Original, QueuedChange, TodoStatus, change_from_json
from jarvis.tools.model import ToolCall

SYNC_BATCH_SIZE = 5
PENDING_KIND = "todo_status"

ExactRunner = Callable[[Sequence[ToolCall]], Awaitable[list[ExactResult]]]


@dataclass(frozen=True)
class SyncOutcome:
    uploaded: int
    failed: int
    blocked: bool = False


@dataclass(frozen=True)
class SyncPlan:
    item_id: int
    change: QueuedChange
    call: ToolCall
    inverse: ToolCall


@dataclass(frozen=True)
class SyncDeps:
    queue: QueueRepository
    transaction: Callable[[], AbstractContextManager[None]]
    registry: ActionsRegistry
    run_exact: ExactRunner
    names: Mapping[TodoStatus, str]
    dates: NotionDateProperties
    today: Callable[[], date]
    batch_size: int = SYNC_BATCH_SIZE
    # TO-DO id -> cached name, for the description of each record (F-03).
    titles: Mapping[str, str] = field(default_factory=dict)


def status_names(status_map: NotionStatusMap) -> dict[TodoStatus, str]:
    """The Notion name written for each state: the first name of each group (plan § 6)."""
    groups: tuple[tuple[TodoStatus, tuple[str, ...]], ...] = (
        ("pending", status_map.pending),
        ("in_progress", status_map.in_progress),
        ("finished", status_map.finished),
    )
    return {state: names[0] for state, names in groups if names}


def build_plan(
    item_id: int,
    change: QueuedChange,
    names: Mapping[TodoStatus, str],
    dates: NotionDateProperties,
    today: date,
) -> SyncPlan | None:
    """The call and its inverse for one change, or None if a state has no Notion name."""
    status_name = names.get(change.status)
    original_name = names.get(change.original.status)
    if status_name is None or original_name is None:
        return None
    properties: dict[str, Any] = {STATUS_PROPERTY: status_name}
    inverse: dict[str, Any] = {STATUS_PROPERTY: original_name}
    if change.status == "in_progress" and change.original.start_actual is None:
        _write_day(properties, inverse, dates.start_actual, today)
    if change.status == "finished" and change.original.end_actual is None:
        _write_day(properties, inverse, dates.end_actual, today)
    return SyncPlan(
        item_id=item_id,
        change=change,
        call=update_call(change.todo_id, properties),
        inverse=update_call(change.todo_id, inverse),
    )


def _write_day(properties: dict[str, Any], inverse: dict[str, Any], name: str, day: date) -> None:
    properties[f"date:{name}:start"] = day.isoformat()
    properties[f"date:{name}:is_datetime"] = 0
    inverse[f"date:{name}:start"] = None
    inverse[f"date:{name}:is_datetime"] = 0


async def sync_pending(deps: SyncDeps) -> SyncOutcome:
    """Sends the open changes in batches. A batch's rows are ``syncing`` while it is in flight; when
    it settles they are deleted (uploaded) or ``failed``. If the batch is cancelled or fails, its
    rows go back to ``failed`` before the error goes on, so nothing stays ``syncing``."""
    uploaded = 0
    failed = 0
    plans: list[SyncPlan] = []
    for item in deps.queue.list_open(PENDING_KIND):
        plan = _plan_of(item, deps)
        if plan is None:
            with deps.transaction():
                deps.queue.set_status(item.id, "failed")
            failed += 1
        else:
            plans.append(plan)

    for start in range(0, len(plans), deps.batch_size):
        chunk = plans[start : start + deps.batch_size]
        with deps.transaction():
            for plan in chunk:
                deps.queue.set_status(plan.item_id, "syncing")
        try:
            results = await deps.run_exact([plan.call for plan in chunk])
        except BaseException:
            with deps.transaction():
                for plan in chunk:
                    deps.queue.set_status(plan.item_id, "failed")
            raise
        for plan, result in zip(chunk, results, strict=True):
            ok = result.status == "executed" and not is_connector_error(result.response)
            with deps.transaction():
                if ok:
                    deps.queue.delete(plan.item_id)
                    deps.registry.record_done(
                        plan.call,
                        plan.inverse,
                        describe_todo_status(
                            deps.titles.get(plan.change.todo_id), plan.change.status
                        ),
                    )
                    uploaded += 1
                else:
                    deps.queue.set_status(plan.item_id, "failed")
                    failed += 1
    return SyncOutcome(uploaded=uploaded, failed=failed)


def expected_after(change: QueuedChange, today: date) -> Original:
    """What Notion holds once the batch of ``change`` has succeeded: the target status, and each
    date that the batch writes (only where it was empty)."""
    start = change.original.start_actual
    end = change.original.end_actual
    if change.status == "in_progress" and start is None:
        start = today
    if change.status == "finished" and end is None:
        end = today
    return Original(status=change.status, start_actual=start, end_actual=end)


def _plan_of(item: QueueItem, deps: SyncDeps) -> SyncPlan | None:
    try:
        change = change_from_json(item.payload_json)
    except (ValueError, KeyError, TypeError):
        return None
    return build_plan(item.id, change, deps.names, deps.dates, deps.today())
