"""The exact calls of the TO-DO reads and writes (plan § 1.4, § 6, D-055).

Each function returns the ``ToolCall`` the backend dictates; the brain runs it as is. The forms are
the ones captured in the sandbox. Pagination uses ``start_cursor`` inside ``data``, the same level
as ``limit``.
"""

from collections.abc import Mapping
from typing import Any

from jarvis.config.schemas import NotionProjects, NotionTodos
from jarvis.tools.model import ToolCall
from jarvis.tools.names import NOTION_FETCH, NOTION_PREFIX, NOTION_QUERY_DATA_SOURCES

NOTION_UPDATE_PAGE = f"{NOTION_PREFIX}notion-update-page"
PAGE_LIMIT = 100
STATUS_PROPERTY = "Status"


def _not_complete_filter() -> dict[str, Any]:
    return {
        "type": "group",
        "operator": "and",
        "filters": [
            {
                "type": "property",
                "property": STATUS_PROPERTY,
                "propertyType": "status",
                "operator": "status_is_not",
                "value": {"type": "is_group", "value": "complete"},
            }
        ],
    }


def _rows_query(data_source_id: str, cursor: str | None) -> ToolCall:
    data: dict[str, Any] = {
        "mode": "rows",
        "data_source_url": f"collection://{data_source_id}",
        "filter": _not_complete_filter(),
        "limit": PAGE_LIMIT,
    }
    if cursor is not None:
        data["start_cursor"] = cursor
    return ToolCall(name=NOTION_QUERY_DATA_SOURCES, input={"data": data})


def todos_query(config: NotionTodos, cursor: str | None) -> ToolCall:
    """Rows of the global TO-DOs base that are not finished (one page)."""
    return _rows_query(config.data_source_id, cursor)


def projects_query(config: NotionProjects, cursor: str | None) -> ToolCall:
    """Rows of the Projects base that are not finished (one page)."""
    return _rows_query(config.data_source_id, cursor)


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
