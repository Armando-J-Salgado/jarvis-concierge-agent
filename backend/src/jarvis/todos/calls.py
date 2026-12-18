"""The exact calls of the TO-DO reads and writes (plan § 1.4, § 6, D-055).

Each function returns the ``ToolCall`` the backend dictates; the brain runs it as is. The forms are
the ones captured in the sandbox. Reads use the saved views (mode ``view``, D-060) because the
``rows`` and ``sql`` modes share a workspace allowance that runs out. Pagination uses
``start_cursor`` inside ``data``, the same level as ``page_size``.
"""

from collections.abc import Mapping
from typing import Any

from jarvis.config.schemas import NotionProjects, NotionTodos
from jarvis.tools.model import ToolCall
from jarvis.tools.names import NOTION_FETCH, NOTION_PREFIX, NOTION_QUERY_DATA_SOURCES

NOTION_UPDATE_PAGE = f"{NOTION_PREFIX}notion-update-page"
PAGE_LIMIT = 100
STATUS_PROPERTY = "Status"


def _view_query(view_url: str, cursor: str | None) -> ToolCall:
    """One page of a saved view (D-060). The view filters out the finished rows; the parser
    drops them again, so a changed view in Notion does not show them."""
    data: dict[str, Any] = {"mode": "view", "view_url": view_url, "page_size": PAGE_LIMIT}
    if cursor is not None:
        data["start_cursor"] = cursor
    return ToolCall(name=NOTION_QUERY_DATA_SOURCES, input={"data": data})


def todos_query(config: NotionTodos, cursor: str | None) -> ToolCall:
    """One page of the saved "Jarvis · Open" view of the global TO-DOs base (D-060)."""
    return _view_query(config.open_view_url, cursor)


def projects_query(config: NotionProjects, cursor: str | None) -> ToolCall:
    """One page of the saved "Jarvis · Open" view of the Projects base (D-060)."""
    return _view_query(config.open_view_url, cursor)


def fetch_call(database_id: str) -> ToolCall:
    """Registers a base and its data sources as observed in staging (plan § 6)."""
    return ToolCall(name=NOTION_FETCH, input={"id": database_id})


def update_call(todo_id: str, properties: Mapping[str, Any]) -> ToolCall:
    """Sets properties of one TO-DO row. The inverse of a change is built with the same form."""
    return ToolCall(
        name=NOTION_UPDATE_PAGE,
        input={
            "page_id": todo_id,
            "command": "update_properties",
            "properties": dict(properties),
        },
    )
