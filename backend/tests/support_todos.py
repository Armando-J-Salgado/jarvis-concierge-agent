"""Helpers for the TO-DO tests: a scripted exact runner, Notion-shaped rows and a service builder.

A plain module (not conftest). Nothing here touches a connector, the Agent SDK or ``data/``. The
rows use the shape of the sandbox (plan § 1.4): no ``id``, the id comes from ``url``.
"""

import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from support_actions import FakeClock, make_registry

from jarvis.actions.registry import ActionsRegistry
from jarvis.brain.base import ExactResult, ExactStatus
from jarvis.config.schemas import (
    NotionDateProperties,
    NotionProjects,
    NotionSources,
    NotionStatusMap,
    NotionTodos,
)
from jarvis.events.schema import Event, PanelEvent
from jarvis.todos.service import TodosService
from jarvis.tools.model import ToolCall

TODO_DB = "1111111111111111111111111111aaaa"
TODO_DS = "2222222222222222222222222222bbbb"
PROJECT_DB = "3333333333333333333333333333cccc"
PROJECT_DS = "4444444444444444444444444444dddd"
TODO_VIEW_URL = (
    "https://app.notion.com/p/1111111111111111111111111111aaaa?v=5555555555555555555555555555eeee"
)
PROJECT_VIEW_URL = (
    "https://app.notion.com/p/3333333333333333333333333333cccc?v=6666666666666666666666666666ffff"
)
PROJECT_ID = "1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b"

TODO_STATUS_MAP = NotionStatusMap(
    pending=("Pending",), in_progress=("In progress",), finished=("Finished",)
)
PROJECT_STATUS_MAP = NotionStatusMap(
    pending=("Planned",), in_progress=("Active",), finished=("Finished",)
)
DATES = NotionDateProperties(
    start_estimated="Start (estimated)",
    start_actual="Start (actual)",
    end_estimated="End (estimated)",
    end_actual="End (actual)",
)
TODAY = date(2026, 12, 17)

SOURCES_YAML = f"""
root_page_id: "5555555555555555555555555555eeee"
projects:
  database_id: "{PROJECT_DB}"
  data_source_id: "{PROJECT_DS}"
  open_view_url: "{PROJECT_VIEW_URL}"
  status_map:
    pending: ["Planned"]
    in_progress: ["Active"]
    finished: ["Finished"]
todos:
  database_id: "{TODO_DB}"
  data_source_id: "{TODO_DS}"
  open_view_url: "{TODO_VIEW_URL}"
  project_property: "Project"
  status_map:
    pending: ["Pending"]
    in_progress: ["In progress"]
    finished: ["Finished"]
  dates:
    start_estimated: "Start (estimated)"
    start_actual: "Start (actual)"
    end_estimated: "End (estimated)"
    end_actual: "End (actual)"
"""


def todo_id(number: int) -> str:
    return f"{number:032x}"


def sources(*, todos: bool = True, projects: bool = True) -> NotionSources:
    return NotionSources(
        root_page_id="5555555555555555555555555555eeee",
        projects=(
            NotionProjects(
                database_id=PROJECT_DB,
                data_source_id=PROJECT_DS,
                open_view_url=PROJECT_VIEW_URL,
                status_map=PROJECT_STATUS_MAP,
            )
            if projects
            else None
        ),
        todos=(
            NotionTodos(
                database_id=TODO_DB,
                data_source_id=TODO_DS,
                open_view_url=TODO_VIEW_URL,
                project_property="Project",
                status_map=TODO_STATUS_MAP,
                dates=DATES,
            )
            if todos
            else None
        ),
    )


def todo_row(
    number: int,
    name: str,
    status: str = "Pending",
    *,
    end: str | None = None,
    start_actual: str | None = None,
    end_actual: str | None = None,
    project: str | None = None,
) -> dict[str, Any]:
    row: dict[str, Any] = {
        "Name": name,
        "Status": status,
        "url": f"https://app.notion.com/p/{todo_id(number)}",
    }
    if project is not None:
        row["Project"] = f'["https://app.notion.com/p/{project}"]'
    for prop, value in (
        ("End (estimated)", end),
        ("Start (actual)", start_actual),
        ("End (actual)", end_actual),
    ):
        if value is not None:
            row[f"date:{prop}:start"] = value
            row[f"date:{prop}:is_datetime"] = 0
    return row


def project_row(name: str = "Sandbox Project A") -> dict[str, Any]:
    return {"Name": name, "Status": "Active", "url": f"https://app.notion.com/p/{PROJECT_ID}"}


def query_response(
    rows: Sequence[dict[str, Any]], *, has_more: bool = False, next_cursor: str | None = None
) -> dict[str, Any]:
    response: dict[str, Any] = {"results": list(rows), "has_more": has_more}
    if next_cursor is not None:
        response["next_cursor"] = next_cursor
    return response


Answer = tuple[ExactStatus, Any]
Responder = Callable[[ToolCall], Answer]


def answer(response: Any) -> Answer:
    return ("executed", response)


@dataclass
class ScriptedExact:
    """Stands for ``SdkBrain.run_exact``: answers each call with ``respond`` and records batches."""

    respond: Responder
    batches: list[list[ToolCall]] = field(default_factory=list)

    async def __call__(self, calls: Sequence[ToolCall]) -> list[ExactResult]:
        self.batches.append(list(calls))
        results: list[ExactResult] = []
        for call in calls:
            status, response = self.respond(call)
            results.append(ExactResult(call=call, status=status, response=response))
        return results


def notion_script(
    todos: Sequence[dict[str, Any]] = (),
    projects: Sequence[dict[str, Any]] = (project_row(),),
    *,
    update_status: ExactStatus = "executed",
) -> Responder:
    """Answers queries from the given rows and updates with ``update_status``."""

    def respond(call: ToolCall) -> Answer:
        data = call.input.get("data")
        if call.name.endswith("notion-query-data-sources") and isinstance(data, dict):
            if data.get("view_url") == TODO_VIEW_URL:
                return answer(query_response(todos))
            return answer(query_response(projects))
        if call.name.endswith("notion-update-page"):
            return (update_status, {"page_id": call.input["page_id"]})
        return answer({"metadata": {"type": "database"}})

    return respond


class Harness:
    """A service over a real SQLite store with a fake clock, a recorder of events and schedules."""

    def __init__(self, conn: sqlite3.Connection, clock: FakeClock, **options: Any) -> None:
        self.conn = conn
        self.clock = clock
        self.events: list[Event] = []
        self.scheduled: list[str] = []
        self.registry: ActionsRegistry = make_registry(conn, clock)
        self.exact = ScriptedExact(options.pop("respond", notion_script()))
        self.service = TodosService(
            conn,
            sources=options.pop("sources", sources()),
            writes_allowed=options.pop("writes_allowed", True),
            run_exact=options.pop("run_exact", self.exact),
            registry=self.registry,
            publish=self.events.append,
            clock=clock,
            schedule=lambda: self.scheduled.append("refresh"),
            tz=None,
            batch_size=options.pop("batch_size", 5),
            observed=options.pop("observed", None),
        )
        if options:
            raise TypeError(f"unknown options: {sorted(options)}")

    def panels(self) -> list[dict[str, Any]]:
        return [dict(e.payload.data) for e in self.events if isinstance(e, PanelEvent)]
