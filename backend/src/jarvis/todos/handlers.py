"""The handlers of the TO-DO local tools (plan § 6, D-056). The brain calls them for
``mcp__jarvis__todos_list``, ``todo_set_status`` and ``todos_refresh``.

They run inside an order. A refresh is not waited for here: ``todos_refresh`` asks the order in
progress to wait for it (D-118), so the order answers with the new data. A refresh that fails
is reported as a failed read (``ReadFailedError``). A bad argument raises; the brain turns that
into an error result for the model.
"""

from collections.abc import Awaitable, Callable
from datetime import date
from typing import Any

from jarvis.brain.local_tools import LocalHandler, ReadDefer, ReadFailedError
from jarvis.todos.projects import ProjectsService
from jarvis.todos.service import TodosService


def todo_handlers(service: TodosService, defer: ReadDefer) -> dict[str, LocalHandler]:
    async def todos_list(_arguments: dict[str, Any]) -> Any:
        return {"text": service.summary_text()}

    async def todo_set_status(arguments: dict[str, Any]) -> Any:
        todo_id = arguments.get("todo_id")
        status = arguments.get("status")
        if not isinstance(todo_id, str) or not isinstance(status, str):
            raise ValueError("todo_id and status must be text")
        service.set_status(todo_id, status)
        return {"text": "status queued"}

    async def todos_refresh(_arguments: dict[str, Any]) -> Any:
        # Reads Notion and stores the result in one transaction at the end: cutting it short
        # leaves the cache as it was (cancellable).
        text = defer("todos_refresh", lambda: _read_todos(service), cancellable=True)
        return {"text": text}

    handlers: dict[str, LocalHandler] = {
        "todos_list": todos_list,
        "todo_set_status": todo_set_status,
        "todos_refresh": todos_refresh,
    }
    return handlers


async def _read_todos(service: TodosService) -> None:
    """The read of a ``todos_refresh``: a refresh that did not read its data is a failed read."""
    outcome = await service.refresh()
    if not outcome.ok:
        raise ReadFailedError(outcome.reason)


def project_handlers(
    projects: ProjectsService,
    schedule: Callable[[Callable[[], Awaitable[object]]], None],
) -> dict[str, LocalHandler]:
    """The project tools (plan § 7). Both only schedule the work after the order in progress
    (D-048): ``schedule`` queues a job. ``project_finish`` answers an error at once when the id is
    not in the cache of open projects."""

    async def project_create(arguments: dict[str, Any]) -> Any:
        name = arguments.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("name must be text")
        end_raw = arguments.get("end_estimated")
        end: date | None = None
        if end_raw is not None:
            if not isinstance(end_raw, str):
                raise ValueError("end_estimated must be a date text")
            end = date.fromisoformat(end_raw)
        title = name.strip()
        schedule(lambda: projects.create(title, end))
        return {"text": "project creation scheduled"}

    async def project_finish(arguments: dict[str, Any]) -> Any:
        project_id = arguments.get("project_id")
        if not isinstance(project_id, str):
            raise ValueError("project_id must be text")
        if projects.find(project_id) is None:
            return {"error": "project not found in the cache; ask for todos_list first"}
        schedule(lambda: projects.finish(project_id))
        return {"text": "project finish scheduled"}

    handlers: dict[str, LocalHandler] = {
        "project_create": project_create,
        "project_finish": project_finish,
    }
    return handlers
