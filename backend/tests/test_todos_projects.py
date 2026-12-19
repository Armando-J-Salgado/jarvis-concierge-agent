"""Notion projects (plan § 7): create with its board, finish with a deletion proposal, accept,
reject and undo. Runs against a real SQLite store, a scripted exact runner (no connector) and,
for accept and undo, a brain that executes the authorized calls and records them.
"""

import json
import sqlite3
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from support_actions import (
    FakeClock,
    exact_cassette,
    make_brain,
    make_observed,
    make_service,
    open_store,
)
from support_todos import (
    PROJECT_DS,
    PROJECT_ID,
    PROJECT_VIEW_URL,
    TODO_VIEW_URL,
    Answer,
    Harness,
    answer,
    query_response,
    sources,
    todo_id,
)

from jarvis.actions.changes import ActionChange
from jarvis.actions.registry import parse_calls_json
from jarvis.actions.service import ActionOutcome, ActionsService
from jarvis.brain.base import BrainEvent, BrainRequest, ToolUse
from jarvis.config.schemas import NotionSources
from jarvis.store.repositories import ActionRecord, ActionsRepository
from jarvis.todos.calls import NOTION_UPDATE_PAGE
from jarvis.todos.handlers import project_handlers
from jarvis.todos.projects import DELETE_CHUNK, ProjectOutcome, ProjectsService
from jarvis.tools.model import Context, ExactBudget, FilterContext, ToolCall
from jarvis.tools.names import (
    NOTION_CREATE_PAGES,
    NOTION_CREATE_VIEW,
    NOTION_DELETE_PAGES,
    NOTION_RESTORE_PAGES,
)

NEW_PAGE = "9" * 32
PROJECT_URL = f"https://app.notion.com/p/{PROJECT_ID}"
PROJECT_ROW = {
    "Name": "Sandbox Project A",
    "Status": "Active",
    "TO-DOs": "",
    "url": PROJECT_URL,
}


def project_sources() -> NotionSources:
    base = sources()
    assert base.projects is not None
    projects = base.projects.model_copy(update={"todos_property": "TO-DOs"})
    return base.model_copy(update={"projects": projects})


def relation(*numbers: int) -> str:
    return json.dumps([f"https://app.notion.com/p/{todo_id(n)}" for n in numbers])


def project_row(*numbers: int) -> dict[str, Any]:
    return {**PROJECT_ROW, "TO-DOs": relation(*numbers)}


def responder(
    *,
    project: dict[str, Any] | None = None,
    create_pages: Answer | None = None,
    create_view: Answer | None = None,
    update: Answer | None = None,
) -> Callable[[ToolCall], Answer]:
    """Answers queries with one project row, and the writes with the given answers."""

    def respond(call: ToolCall) -> Answer:
        data = call.input.get("data")
        if call.name.endswith("notion-query-data-sources") and isinstance(data, dict):
            if data.get("view_url") == PROJECT_VIEW_URL:
                return answer(query_response([project if project is not None else PROJECT_ROW]))
            if data.get("view_url") == TODO_VIEW_URL:
                return answer(query_response([]))
        if call.name == NOTION_CREATE_PAGES:
            return create_pages or answer({"pages": [{"id": NEW_PAGE, "url": "u"}]})
        if call.name == NOTION_CREATE_VIEW:
            return create_view or answer({"result": 'Created view "TO-DOs" (board)'})
        if call.name == NOTION_UPDATE_PAGE:
            return update or answer({"page_id": call.input["page_id"]})
        return answer({})

    return respond


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


def build(
    conn: sqlite3.Connection,
    clock: FakeClock,
    *,
    respond: Callable[[ToolCall], Answer] | None = None,
    writes_allowed: bool = True,
) -> tuple[Harness, ProjectsService]:
    harness = Harness(
        conn,
        clock,
        sources=project_sources(),
        respond=respond or responder(project=project_row(1, 2, 3)),
        writes_allowed=writes_allowed,
    )
    projects = ProjectsService(
        todos=harness.service,
        sources=project_sources(),
        writes_allowed=writes_allowed,
        run_exact=harness.exact,
        registry=harness.registry,
        schedule_refresh=lambda: harness.scheduled.append("refresh"),
    )
    return harness, projects


def pending(conn: sqlite3.Connection) -> list[ActionRecord]:
    return ActionsRepository(conn).list_by_status("pending")


def done(conn: sqlite3.Connection) -> list[ActionRecord]:
    return ActionsRepository(conn).list_by_status("done")


# ---- create -----------------------------------------------------------------


async def test_create_runs_the_row_then_the_board_with_the_new_id(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock)

    outcome = await projects.create("Sandbox Project B", None)

    assert outcome == ProjectOutcome(ok=True)
    first, second = harness.exact.batches[-2:]
    assert [call.name for call in first] == [NOTION_CREATE_PAGES]
    assert first[0].input["parent"] == {
        "type": "data_source_id",
        "data_source_id": PROJECT_DS,
    }
    assert first[0].input["pages"][0]["properties"]["Status"] == "Active"
    assert [call.name for call in second] == [NOTION_CREATE_VIEW]
    assert second[0].input["parent_page_id"] == NEW_PAGE
    assert second[0].input["type"] == "board"
    assert second[0].input["name"] == "TO-DOs"
    assert second[0].input["configure"] == (
        f'FILTER "Project" = "https://app.notion.com/p/{NEW_PAGE}"; GROUP BY "Status"'
    )


async def test_create_with_an_end_date_writes_the_estimated_end(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock)

    await projects.create("Sandbox Project B", date(2026, 12, 31))

    properties = harness.exact.batches[-2][0].input["pages"][0]["properties"]
    assert properties["date:End (estimated):start"] == "2026-12-31"
    assert properties["date:End (estimated):is_datetime"] == 0


async def test_create_is_undoable_by_trashing_the_row(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    _harness, projects = build(conn, clock)

    await projects.create("Sandbox Project B", None)

    [record] = done(conn)
    assert record.inverse_json is not None
    [inverse] = parse_calls_json(record.inverse_json)
    assert inverse.name == NOTION_DELETE_PAGES
    assert inverse.input == {"page_ids": [NEW_PAGE], "user_confirmed": True}


async def test_failed_board_keeps_the_project_and_reports_it(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    respond = responder(
        project=project_row(),
        create_view=("executed", {"code": "validation_error", "message": "bad view"}),
    )
    _harness, projects = build(conn, clock, respond=respond)

    outcome = await projects.create("Sandbox Project B", None)

    assert outcome == ProjectOutcome(ok=False, reason="board_failed")
    assert len(done(conn)) == 1


async def test_failed_row_creates_nothing(conn: sqlite3.Connection, clock: FakeClock) -> None:
    respond = responder(project=project_row(), create_pages=("not_executed", None))
    harness, projects = build(conn, clock, respond=respond)

    outcome = await projects.create("Sandbox Project B", None)

    assert outcome == ProjectOutcome(ok=False, reason="failed")
    assert done(conn) == []
    assert all(call.name != NOTION_CREATE_VIEW for batch in harness.exact.batches for call in batch)


async def test_create_is_blocked_without_the_release(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock, writes_allowed=False)

    outcome = await projects.create("Sandbox Project B", None)

    assert outcome == ProjectOutcome(ok=False, reason="blocked")
    assert harness.exact.batches == []


# ---- finish -----------------------------------------------------------------


async def _refreshed(harness: Harness) -> None:
    """Fills the cache of open projects from the Refresh (plan § 7)."""
    assert (await harness.service.refresh()).ok


async def test_finish_sets_the_status_undoably_and_proposes_the_whole_relation(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    # Relation: three TO-DOs, one of them finished (absent from the cache, still in the relation).
    harness, projects = build(conn, clock)
    await _refreshed(harness)

    outcome = await projects.finish(PROJECT_ID)

    assert outcome == ProjectOutcome(ok=True, reason="proposed")
    update = harness.exact.batches[-1][0]
    assert update.name == NOTION_UPDATE_PAGE
    assert update.input["properties"] == {"Status": "Finished"}
    [executed] = done(conn)
    assert executed.inverse_json is not None
    [previous] = parse_calls_json(executed.inverse_json)
    assert previous.input["properties"] == {"Status": "Active"}
    [proposal] = pending(conn)
    assert proposal.description == "Delete Sandbox Project A and its 3 TO-DOs"
    [delete] = parse_calls_json(proposal.call_json)
    assert delete.name == NOTION_DELETE_PAGES
    assert delete.input == {
        "page_ids": [PROJECT_ID, todo_id(1), todo_id(2), todo_id(3)],
        "user_confirmed": True,
    }


async def test_a_proposal_over_twenty_pages_is_several_calls_in_one_batch(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    numbers = list(range(1, 22))
    harness, projects = build(conn, clock, respond=responder(project=project_row(*numbers)))
    await _refreshed(harness)

    await projects.finish(PROJECT_ID)

    [proposal] = pending(conn)
    calls = parse_calls_json(proposal.call_json)
    assert [len(call.input["page_ids"]) for call in calls] == [DELETE_CHUNK, 2]
    all_ids = [pid for call in calls for pid in call.input["page_ids"]]
    assert len(all_ids) == 22
    assert len(set(all_ids)) == 22


async def test_unknown_relation_finishes_the_project_and_proposes_nothing(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock, respond=responder(project=PROJECT_ROW))
    await _refreshed(harness)

    outcome = await projects.finish(PROJECT_ID)

    assert outcome == ProjectOutcome(ok=True, reason="no_relation")
    assert pending(conn) == []
    assert len(done(conn)) == 1


async def test_finish_of_an_id_outside_the_cache_changes_nothing(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock)

    outcome = await projects.finish(todo_id(99))

    assert outcome == ProjectOutcome(ok=False, reason="unknown_project")
    assert harness.exact.batches == []


async def test_finish_is_blocked_without_the_release(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock, writes_allowed=False)

    outcome = await projects.finish(PROJECT_ID)

    assert outcome == ProjectOutcome(ok=False, reason="blocked")
    assert harness.exact.batches == []


# ---- local tools ------------------------------------------------------------


async def test_local_project_tools_only_schedule_the_work(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock)
    await _refreshed(harness)
    jobs: list[Callable[[], Any]] = []
    handlers = project_handlers(projects, jobs.append)
    batches_before = len(harness.exact.batches)

    created = await handlers["project_create"]({"name": "Sandbox Project B"})
    finished = await handlers["project_finish"]({"project_id": PROJECT_ID})

    assert created == {"text": "project creation scheduled"}
    assert finished == {"text": "project finish scheduled"}
    assert len(jobs) == 2
    assert len(harness.exact.batches) == batches_before


async def test_local_project_finish_answers_an_error_for_an_unknown_id(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    _harness, projects = build(conn, clock)
    jobs: list[Callable[[], Any]] = []
    handlers = project_handlers(projects, jobs.append)

    answer_text = await handlers["project_finish"]({"project_id": todo_id(42)})

    assert "error" in answer_text
    assert jobs == []


async def test_local_project_create_rejects_bad_arguments(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    _harness, projects = build(conn, clock)
    handlers = project_handlers(projects, lambda work: None)

    with pytest.raises(ValueError):
        await handlers["project_create"]({"name": "   "})
    with pytest.raises(ValueError):
        await handlers["project_create"]({"name": "A", "end_estimated": "31/12/2026"})


# ---- accept, reject and undo of the deletion proposal -----------------------


def _confirmed_answer(call: ToolCall) -> dict[str, Any]:
    """A delete answers with the captured confirmed shape (D-049); any other call with ok."""
    if call.name != NOTION_DELETE_PAGES:
        return {"ok": True}
    results = [
        {"id": pid, "url": f"https://app.notion.com/p/{pid}", "title": "Page"}
        for pid in call.input["page_ids"]
    ]
    return {"results": results, "note": "Moved to Trash."}


class RecordingExactBrain:
    """Executes every authorized call of an exact order and records it (no connector)."""

    def __init__(self, harness: Harness) -> None:
        self._registry = harness.registry
        self.requests: list[BrainRequest] = []

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.requests.append(request)
        ctx = FilterContext(
            context=Context.EXACT,
            profile="staging",
            exact_budget=ExactBudget(list(request.exact_calls)),
        )
        for call in request.exact_calls:
            self._registry.record_executed(call, _confirmed_answer(call), ctx)
            yield ToolUse(name=call.name, allowed=True, reason="allowed", rule="allow")

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""


async def _finished_project_with_proposal(
    conn: sqlite3.Connection, clock: FakeClock
) -> tuple[Harness, ActionsService, RecordingExactBrain, list[ActionChange], ActionRecord]:
    harness, projects = build(conn, clock)
    await _refreshed(harness)
    await projects.finish(PROJECT_ID)
    [proposal] = pending(conn)
    brain = RecordingExactBrain(harness)
    changes: list[ActionChange] = []
    service = make_service(harness.registry, brain, clock, changes)
    return harness, service, brain, changes, proposal


async def test_accept_runs_the_proposed_calls_with_identical_arguments(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    _harness, service, brain, _changes, proposal = await _finished_project_with_proposal(
        conn, clock
    )
    proposed = parse_calls_json(proposal.call_json)

    outcome = await service.accept(proposal.id)

    assert outcome == ActionOutcome(ok=True, status="accepted", reason=None)
    assert [request.exact_calls for request in brain.requests] == [tuple(proposed)]


async def test_accept_then_undo_restores_every_page(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    _harness, service, _brain, _changes, proposal = await _finished_project_with_proposal(
        conn, clock
    )
    await service.accept(proposal.id)

    stored = ActionsRepository(conn).get(proposal.id)
    assert stored is not None and stored.inverse_json is not None
    restores = parse_calls_json(stored.inverse_json)
    assert [call.name for call in restores] == [NOTION_RESTORE_PAGES]
    assert restores[0].input["page_ids"] == [PROJECT_ID, todo_id(1), todo_id(2), todo_id(3)]

    outcome = await service.undo(proposal.id)

    assert outcome == ActionOutcome(ok=True, status="undone", reason=None)


async def test_reject_deletes_nothing(conn: sqlite3.Connection, clock: FakeClock) -> None:
    _harness, service, brain, _changes, proposal = await _finished_project_with_proposal(
        conn, clock
    )

    outcome = await service.reject(proposal.id)

    assert outcome == ActionOutcome(ok=True, status="rejected", reason=None)
    assert brain.requests == []


async def test_accepting_and_undoing_a_deletion_asks_for_a_refresh(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, _service, brain, changes, proposal = await _finished_project_with_proposal(conn, clock)
    settled: list[int] = []
    service = ActionsService(
        harness.registry,
        brain,
        changes.append,
        clock=clock,
        settled=lambda record: settled.append(record.id),
    )

    await service.accept(proposal.id)
    await service.undo(proposal.id)

    assert settled == [proposal.id, proposal.id]


async def test_todos_list_text_names_the_open_projects_with_their_ids(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, _projects = build(conn, clock)
    await _refreshed(harness)

    text = harness.service.summary_text()

    assert f"Open projects (1):\n- Sandbox Project A (id {PROJECT_ID}), in_progress" in text
    assert PROJECT_DS in text


async def test_accepting_the_deletion_in_production_without_the_release_is_rejected(
    conn: sqlite3.Connection, clock: FakeClock, tmp_path: Path
) -> None:
    """D-028: the deletion is an exact write; in production without todos_notion released the
    filter rejects every call, so nothing is deleted even when the user accepts."""
    harness, projects = build(conn, clock)
    await _refreshed(harness)
    await projects.finish(PROJECT_ID)
    [proposal] = pending(conn)
    exact_cassette(tmp_path, profile="production", response={"ok": True})
    brain = make_brain(tmp_path, harness.registry, make_observed(conn), sandbox=None)
    service = make_service(harness.registry, brain, clock, [])

    outcome = await service.accept(proposal.id)

    assert outcome == ActionOutcome(ok=False, status="failed", reason="profile")
    stored = ActionsRepository(conn).get(proposal.id)
    assert stored is not None and stored.inverse_json is None


async def test_create_names_the_project_in_its_record(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    _, projects = build(conn, clock)

    await projects.create("Review Smoke", None)

    assert [action.description for action in done(conn)] == ["Created project Review Smoke"]


async def test_finish_names_the_project_and_the_proposal_counts_its_todos(
    conn: sqlite3.Connection, clock: FakeClock
) -> None:
    harness, projects = build(conn, clock, respond=responder(project=project_row(1)))
    await _refreshed(harness)

    await projects.finish(PROJECT_ID)

    assert [action.description for action in done(conn)] == ["Finished project Sandbox Project A"]
    [proposal] = pending(conn)
    assert proposal.description == "Delete Sandbox Project A and its 1 TO-DO"
