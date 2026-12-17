"""The handlers of the TO-DO local tools (plan § 6, D-056). The brain calls them for
``mcp__jarvis__todos_list``, ``todo_set_status`` and ``todos_refresh``.

They run inside an order, so they never wait for Notion: a refresh is only scheduled (D-057).
A bad argument raises; the brain turns that into an error result for the model.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from jarvis.brain.local_tools import LocalHandler
from jarvis.todos.service import TodosService


def todo_handlers(service: TodosService) -> dict[str, LocalHandler]:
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
        service.schedule_refresh()
        return {"text": "refresh scheduled"}

    handlers: dict[str, Callable[[dict[str, Any]], Awaitable[Any]]] = {
        "todos_list": todos_list,
        "todo_set_status": todo_set_status,
        "todos_refresh": todos_refresh,
    }
    return handlers
