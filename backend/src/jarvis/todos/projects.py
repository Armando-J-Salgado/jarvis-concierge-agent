"""Notion projects: create, finish and the proposal to delete a finished project (plan § 7).

Create writes the project row and then its board of TO-DOs (two exact batches, in that order).
Finish sets the project to its finished status (undoable) and proposes deleting the project with
every TO-DO of its relation; the deletion runs only if the user accepts it (D-037, D-049). Nothing
here logs names or content (D-050): only reason codes and identifiers reach the logs.

The outcome of each operation is a ``ProjectOutcome``; the local tools (``handlers.py``) run these
operations later, through the command queue, so they never block an order (D-048).
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

from jarvis.actions.describe import named
from jarvis.actions.registry import ActionsRegistry, is_connector_error
from jarvis.brain.base import ExactResult
from jarvis.config.schemas import NotionSources
from jarvis.todos.calls import STATUS_PROPERTY, update_call
from jarvis.todos.model import Project
from jarvis.todos.service import TODOS_LOGGER, TodosService
from jarvis.todos.sync import ExactRunner, status_names
from jarvis.tools.model import ToolCall
from jarvis.tools.names import NOTION_CREATE_PAGES, NOTION_CREATE_VIEW, NOTION_DELETE_PAGES
from jarvis.tools.responses import notion_created_ids
from jarvis.tools.targets import TargetError, normalize_notion_id

# Notion names of the Projects base that Jarvis writes (plan § 1.4, § 7).
PROJECT_NAME_PROPERTY = "Name"
PROJECT_END_PROPERTY = "End (estimated)"
BOARD_NAME = "TO-DOs"
BOARD_TYPE = "board"
PAGE_URL = "https://app.notion.com/p/{page_id}"
# A delete call carries at most this many pages (plan § 7).
DELETE_CHUNK = 20


@dataclass(frozen=True)
class ProjectOutcome:
    """``ok`` says the operation did what it was asked; ``reason`` is a fixed code otherwise
    (or a note, e.g. ``no_relation`` when the project is finished but no deletion was proposed)."""

    ok: bool
    reason: str | None = None


class ProjectsService:
    def __init__(
        self,
        *,
        todos: TodosService,
        sources: NotionSources,
        writes_allowed: bool,
        run_exact: ExactRunner,
        registry: ActionsRegistry,
        schedule_refresh: Callable[[], None],
    ) -> None:
        self._todos = todos
        self._sources = sources
        self._writes_allowed = writes_allowed
        self._exact = run_exact
        self._registry = registry
        self._schedule_refresh = schedule_refresh
        self._logger = logging.getLogger(TODOS_LOGGER)

    def find(self, project_id: str) -> Project | None:
        """The cached open project with this id, or None (also for a malformed id)."""
        try:
            wanted = normalize_notion_id(project_id)
        except TargetError:
            return None
        return next((p for p in self._todos.cached_projects() if p.id == wanted), None)

    # ---- create (plan § 7) -------------------------------------------------

    async def create(self, name: str, end_estimated: date | None) -> ProjectOutcome:
        """The project row (Status: the first in-progress name), then its board of TO-DOs."""
        blocked = self._blocked()
        if blocked is not None:
            return self._report("create", blocked)
        projects = self._sources.projects
        todos = self._sources.todos
        if projects is None or todos is None or not projects.status_map.in_progress:
            return self._report("create", ProjectOutcome(False, "not_configured"))

        properties: dict[str, object] = {
            PROJECT_NAME_PROPERTY: name,
            STATUS_PROPERTY: projects.status_map.in_progress[0],
        }
        if end_estimated is not None:
            properties[f"date:{PROJECT_END_PROPERTY}:start"] = end_estimated.isoformat()
            properties[f"date:{PROJECT_END_PROPERTY}:is_datetime"] = 0
        page = ToolCall(
            name=NOTION_CREATE_PAGES,
            input={
                "parent": {"type": "data_source_id", "data_source_id": projects.data_source_id},
                "pages": [{"properties": properties}],
            },
        )
        ran = await self._run([page])
        if ran is None:
            return self._report("create", ProjectOutcome(False, "failed"))
        response = ran[0].response
        self._registry.record_done(
            page,
            self._registry.inverse_for(page, response),
            named("Created project {name}", name),
        )
        page_ids = notion_created_ids(response)
        if page_ids is None or len(page_ids) != 1:
            return self._report("create", ProjectOutcome(False, "unreadable"))

        board = ToolCall(
            name=NOTION_CREATE_VIEW,
            input={
                "data_source_id": todos.data_source_id,
                "parent_page_id": page_ids[0],
                "name": BOARD_NAME,
                "type": BOARD_TYPE,
                "configure": (
                    f'FILTER "{todos.project_property}" = '
                    f'"{PAGE_URL.format(page_id=page_ids[0])}"; GROUP BY "{STATUS_PROPERTY}"'
                ),
            },
        )
        board_ran = await self._run([board])
        self._schedule_refresh()
        if board_ran is None:
            # The project exists and its undo is recorded; only the board is missing.
            return self._report("create", ProjectOutcome(False, "board_failed"))
        return self._report("create", ProjectOutcome(True))

    # ---- finish (plan § 7) -------------------------------------------------

    async def finish(self, project_id: str) -> ProjectOutcome:
        """Sets the project to its finished status (undoable), then proposes deleting it with
        every TO-DO of its relation. If the relation is unknown, nothing is proposed and the
        outcome says so."""
        blocked = self._blocked()
        if blocked is not None:
            return self._report("finish", blocked)
        projects = self._sources.projects
        if projects is None or not projects.status_map.finished:
            return self._report("finish", ProjectOutcome(False, "not_configured"))
        project = self.find(project_id)
        if project is None:
            return self._report("finish", ProjectOutcome(False, "unknown_project"))
        names = status_names(projects.status_map)
        previous = names.get(project.status) if project.status is not None else None
        if previous is None:
            return self._report("finish", ProjectOutcome(False, "unknown_status"))

        finished_name = projects.status_map.finished[0]
        update = update_call(project.id, {STATUS_PROPERTY: finished_name})
        inverse = update_call(project.id, {STATUS_PROPERTY: previous})
        if await self._run([update]) is None:
            return self._report("finish", ProjectOutcome(False, "failed"))
        self._registry.record_done(update, inverse, named("Finished project {name}", project.name))
        self._schedule_refresh()

        if project.todo_ids is None:
            return self._report("finish", ProjectOutcome(True, "no_relation"))
        self._propose_deletion(project)
        return self._report("finish", ProjectOutcome(True, "proposed"))

    def _propose_deletion(self, project: Project) -> None:
        """One proposal: the project and every TO-DO of its relation, in calls of 20 pages."""
        todo_ids = project.todo_ids or ()
        page_ids = list(dict.fromkeys([project.id, *todo_ids]))
        calls = [
            ToolCall(
                name=NOTION_DELETE_PAGES,
                input={"page_ids": page_ids[start : start + DELETE_CHUNK], "user_confirmed": True},
            )
            for start in range(0, len(page_ids), DELETE_CHUNK)
        ]
        count = len(todo_ids)
        todos_text = "1 TO-DO" if count == 1 else f"{count} TO-DOs"
        label = named("Delete {name}", project.name) or "Delete the project"
        self._registry.propose_calls(calls, f"{label} and its {todos_text}")

    # ---- helpers -----------------------------------------------------------

    def _blocked(self) -> ProjectOutcome | None:
        if not self._writes_allowed:
            return ProjectOutcome(False, "blocked")
        return None

    async def _run(self, calls: list[ToolCall]) -> list[ExactResult] | None:
        """Runs one exact batch. None unless every call executed and none is a connector error."""
        results = await self._exact(calls)
        if any(r.status != "executed" or is_connector_error(r.response) for r in results):
            return None
        return results

    def _report(self, operation: str, outcome: ProjectOutcome) -> ProjectOutcome:
        # Codes and the operation name only (D-050): never a project name or an id.
        self._logger.info(
            "project operation",
            extra={"event": "todos", "reason": f"{operation}:{outcome.reason or 'ok'}"},
        )
        return outcome
