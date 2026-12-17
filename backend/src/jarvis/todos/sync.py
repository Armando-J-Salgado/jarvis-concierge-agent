"""Sync of the local TO-DO queue to Notion (plan § 6, D-003, D-049, D-055).

Each open change becomes one ``update_properties`` call: the Notion status name, plus the real date
that the change implies when it is still empty (``Start (actual)`` when the TO-DO starts,
``End (actual)`` when it finishes; a real date already in Notion is never overwritten). The inverse
of the call sets the previous status and clears the dates this call wrote, built from the
``Original`` the queue kept (the cache's values before the change).

The batches are exact (up to ``batch_size`` calls per brain turn). A call that is not executed,
or whose response is a connector error, leaves its change ``failed`` (or pending) for the next
sync; the others are not affected. Each uploaded change is recorded once, with its inverse.
"""

from collections.abc import Awaitable, Callable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date
from typing import Any

from jarvis.actions.registry import ActionsRegistry, is_connector_error
from jarvis.brain.base import ExactResult
from jarvis.config.schemas import NotionDateProperties, NotionStatusMap
from jarvis.store.repositories import QueueItem, QueueRepository
from jarvis.todos.calls import STATUS_PROPERTY, update_call
from jarvis.todos.model import QueuedChange, TodoStatus, change_from_json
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
        results = await deps.run_exact([plan.call for plan in chunk])
        for plan, result in zip(chunk, results, strict=True):
            ok = result.status == "executed" and not is_connector_error(result.response)
            with deps.transaction():
                if ok:
                    _settle_uploaded(deps, plan)
                    uploaded += 1
                else:
                    _settle_failed(deps, plan)
                    failed += 1
    return SyncOutcome(uploaded=uploaded, failed=failed)


def _plan_of(item: QueueItem, deps: SyncDeps) -> SyncPlan | None:
    try:
        change = change_from_json(item.payload_json)
    except (ValueError, KeyError, TypeError):
        return None
    return build_plan(item.id, change, deps.names, deps.dates, deps.today())


def _settle_uploaded(deps: SyncDeps, plan: SyncPlan) -> None:
    if _still_same(deps.queue, plan):
        deps.queue.delete(plan.item_id)
    deps.registry.record_done(plan.call, plan.inverse)


def _settle_failed(deps: SyncDeps, plan: SyncPlan) -> None:
    if _still_same(deps.queue, plan):
        deps.queue.set_status(plan.item_id, "failed")


def _still_same(queue: QueueRepository, plan: SyncPlan) -> bool:
    """True if the queued change still has the status that was uploaded (the user may have
    changed it while the batch ran; then the row stays for the next sync)."""
    current = queue.get(plan.item_id)
    if current is None:
        return False
    try:
        return change_from_json(current.payload_json).status == plan.change.status
    except (ValueError, KeyError, TypeError):
        return False
