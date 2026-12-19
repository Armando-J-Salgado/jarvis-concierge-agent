"""Batches of calls in one action (plan § 7): a proposal that deletes 25 pages runs as two exact
calls, is done only if every call executed, and its undo restores every page.

Uses the FakeBrain with the real filter (staging, sandbox pages observed) and a small brain that
executes only the first call, to cover a partial batch.
"""

import sqlite3
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path

import pytest
from support_actions import (
    FakeClock,
    make_observed,
    make_registry,
    make_service,
    open_store,
)

from jarvis.actions.changes import ActionChange
from jarvis.actions.registry import (
    ActionsRegistry,
    canonical_call_json,
    canonical_calls_json,
    parse_calls_json,
)
from jarvis.actions.service import ActionOutcome, ActionsService
from jarvis.brain.base import BrainEvent, BrainRequest, ToolUse
from jarvis.store.repositories import ActionRecord, ActionsRepository
from jarvis.tools.model import Context, ExactBudget, FilterContext, ToolCall
from jarvis.tools.names import NOTION_DELETE_PAGES, NOTION_RESTORE_PAGES


def page(number: int) -> str:
    return f"{number:032x}"


def delete_call(*numbers: int) -> ToolCall:
    return ToolCall(
        name=NOTION_DELETE_PAGES,
        input={"page_ids": [page(n) for n in numbers], "user_confirmed": True},
    )


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "store.db")
    yield connection
    connection.close()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def record_of(conn: sqlite3.Connection, action_id: int) -> ActionRecord:
    record = ActionsRepository(conn).get(action_id)
    assert record is not None
    return record


def confirmed_answer(call: ToolCall) -> dict[str, object]:
    """A delete answers with the captured confirmed shape of its pages (D-049); others with ok."""
    if call.name != NOTION_DELETE_PAGES:
        return {"ok": True}
    ids = call.input["page_ids"]
    return {
        "results": [
            {"id": pid, "url": f"https://app.notion.com/p/{pid}", "title": "Page"} for pid in ids
        ],
        "note": "Moved to Trash.",
    }


class ConfirmedBrain:
    """Runs every call of the exact batch, each answered by ``confirmed_answer``."""

    def __init__(
        self, registry: ActionsRegistry, answer: Callable[[ToolCall], object] = confirmed_answer
    ) -> None:
        self._registry = registry
        self._answer = answer

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        ctx = FilterContext(
            context=Context.EXACT,
            profile="staging",
            exact_budget=ExactBudget(list(request.exact_calls)),
        )
        for call in request.exact_calls:
            self._registry.record_executed(call, self._answer(call), ctx)
            yield ToolUse(name=call.name, allowed=True, reason="allowed", rule="allow")

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""


class PartialBrain:
    """Executes only the first call of the exact batch (the rest never reach the connector)."""

    def __init__(self, registry: ActionsRegistry) -> None:
        self._registry = registry

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        first = request.exact_calls[0]
        ctx = FilterContext(
            context=Context.EXACT,
            profile="staging",
            exact_budget=ExactBudget(list(request.exact_calls)),
        )
        self._registry.record_executed(first, confirmed_answer(first), ctx)
        yield ToolUse(name=first.name, allowed=True, reason="allowed", rule="allow")

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""


def test_one_call_keeps_the_single_call_text_so_old_records_still_read() -> None:
    call = delete_call(1)

    assert canonical_calls_json([call]) == canonical_call_json(call)
    assert parse_calls_json(canonical_call_json(call)) == [call]


def test_a_batch_round_trips_in_order() -> None:
    calls = [delete_call(1), delete_call(2, 3)]

    raw = canonical_calls_json(calls)

    assert raw.startswith("[")
    assert parse_calls_json(raw) == calls


def test_an_empty_batch_is_refused() -> None:
    with pytest.raises(ValueError):
        canonical_calls_json([])


async def test_accepting_a_batch_runs_every_call_and_undo_restores_them(
    conn: sqlite3.Connection, clock: FakeClock, tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    observed = make_observed(conn)
    for number in (1, 2):
        observed.add("notion", page(number), "test")
    brain = ConfirmedBrain(registry)
    changes: list[ActionChange] = []
    service = make_service(registry, brain, clock, changes)
    proposal = registry.propose_calls([delete_call(1), delete_call(2)], "Deleted two pages")

    accepted = await service.accept(proposal.id)

    assert accepted == ActionOutcome(ok=True, status="accepted", reason=None)
    stored = record_of(conn, proposal.id)
    assert stored.inverse_json is not None
    inverses = parse_calls_json(stored.inverse_json)
    assert [call.name for call in inverses] == [NOTION_RESTORE_PAGES, NOTION_RESTORE_PAGES]
    assert [call.input["page_ids"] for call in inverses] == [[page(1)], [page(2)]]

    undone = await service.undo(proposal.id)

    assert undone == ActionOutcome(ok=True, status="undone", reason=None)


async def test_a_partial_batch_is_failed_with_the_restore_of_what_ran(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    changes: list[ActionChange] = []
    service = make_service(registry, PartialBrain(registry), clock, changes)
    proposal = registry.propose_calls([delete_call(1), delete_call(2)], "Deleted two pages")

    outcome = await service.accept(proposal.id)

    assert outcome == ActionOutcome(ok=False, status="failed", reason="partial")
    stored = record_of(conn, proposal.id)
    assert stored.inverse_json is not None
    [restore] = parse_calls_json(stored.inverse_json)
    assert restore.name == NOTION_RESTORE_PAGES
    assert restore.input["page_ids"] == [page(1)]


async def test_a_partial_batch_can_be_undone_from_the_panel(
    conn: sqlite3.Connection, clock: FakeClock, tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    observed = make_observed(conn)
    observed.add("notion", page(1), "test")
    partial = make_service(registry, PartialBrain(registry), clock, [])
    proposal = registry.propose_calls([delete_call(1), delete_call(2)], "Deleted two pages")
    await partial.accept(proposal.id)
    service = make_service(registry, ConfirmedBrain(registry), clock, [])

    undone = await service.undo(proposal.id)

    assert undone == ActionOutcome(ok=True, status="undone", reason=None)
    assert record_of(conn, proposal.id).status == "undone"


async def test_settled_is_called_once_per_successful_accept_and_undo(
    conn: sqlite3.Connection, clock: FakeClock, tmp_path: Path
) -> None:
    registry = make_registry(conn, clock)
    observed = make_observed(conn)
    observed.add("notion", page(1), "test")
    settled: list[int] = []
    service = ActionsService(
        registry,
        ConfirmedBrain(registry),
        lambda change: None,
        clock=clock,
        settled=lambda record: settled.append(record.id),
    )
    proposal = registry.propose_calls([delete_call(1)], "Deleted a page")

    await service.accept(proposal.id)
    await service.undo(proposal.id)

    assert settled == [proposal.id, proposal.id]


async def test_a_delete_without_a_confirmed_answer_is_accepted_but_not_undoable(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    registry = make_registry(conn, clock)
    brain = ConfirmedBrain(registry, answer=lambda call: {"ok": True})
    service = make_service(registry, brain, clock, [])
    proposal = registry.propose_calls([delete_call(1)], "Deleted a page")

    accepted = await service.accept(proposal.id)

    assert accepted == ActionOutcome(ok=True, status="accepted", reason=None)
    assert record_of(conn, proposal.id).inverse_json is None
    assert (await service.undo(proposal.id)).reason == "not_undoable"
