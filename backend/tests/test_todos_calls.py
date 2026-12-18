"""The Refresh queries are saved-view reads (D-060): mode ``view``, no filter, the cursor inside
``data``."""

from jarvis.config.schemas import NotionProjects, NotionTodos
from jarvis.todos.calls import projects_query, todos_query
from jarvis.tools.names import NOTION_QUERY_DATA_SOURCES

TODO_VIEW = (
    "https://app.notion.com/p/1111111111111111111111111111aaaa?v=5555555555555555555555555555eeee"
)
PROJECT_VIEW = (
    "https://app.notion.com/p/3333333333333333333333333333cccc?v=6666666666666666666666666666ffff"
)


def _todos_config() -> NotionTodos:
    from jarvis.config.schemas import NotionDateProperties, NotionStatusMap

    return NotionTodos(
        database_id="1111111111111111111111111111aaaa",
        data_source_id="2222222222222222222222222222bbbb",
        open_view_url=TODO_VIEW,
        project_property="Project",
        status_map=NotionStatusMap(
            pending=("Pending",), in_progress=("In progress",), finished=("Finished",)
        ),
        dates=NotionDateProperties(
            start_estimated="Start (estimated)",
            start_actual="Start (actual)",
            end_estimated="End (estimated)",
            end_actual="End (actual)",
        ),
    )


def _projects_config() -> NotionProjects:
    from jarvis.config.schemas import NotionStatusMap

    return NotionProjects(
        database_id="3333333333333333333333333333cccc",
        data_source_id="4444444444444444444444444444dddd",
        open_view_url=PROJECT_VIEW,
        status_map=NotionStatusMap(
            pending=("Planned",), in_progress=("Active",), finished=("Finished",)
        ),
    )


def test_todos_query_reads_the_saved_view_in_pages_of_one_hundred() -> None:
    call = todos_query(_todos_config(), None)

    assert call.name == NOTION_QUERY_DATA_SOURCES
    assert call.input == {"data": {"mode": "view", "view_url": TODO_VIEW, "page_size": 100}}


def test_todos_query_carries_the_cursor_inside_data() -> None:
    call = todos_query(_todos_config(), "s:mcp_non_archived_cursor")

    assert call.input["data"]["start_cursor"] == "s:mcp_non_archived_cursor"
    assert "filter" not in call.input["data"]
    assert "data_source_url" not in call.input["data"]


def test_projects_query_reads_its_own_saved_view() -> None:
    call = projects_query(_projects_config(), None)

    assert call.input == {"data": {"mode": "view", "view_url": PROJECT_VIEW, "page_size": 100}}
