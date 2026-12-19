"""Parsing of TO-DO and Project rows (plan § 6) with the real fixture of the sandbox."""

import json
from datetime import date
from pathlib import Path
from typing import Any

from jarvis.config.schemas import NotionDateProperties, NotionProjects, NotionStatusMap, NotionTodos
from jarvis.todos.parse import parse_projects, parse_todos
from jarvis.tools.responses import notion_query_rows

FIXTURE = Path(__file__).parent / "fixtures" / "notion" / "query_rows_todos.json"
DATABASE_ID = "ffffffffffffffffffffffffffffffff"
PROJECT_ID = "1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b"

CONFIG = NotionTodos(
    database_id=DATABASE_ID,
    data_source_id="collection-todos",
    open_view_url="https://app.notion.com/p/ffffffffffffffffffffffffffffffff?v=0123456789abcdef0123456789abcdef",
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


def _rows(raw: dict[str, Any]) -> tuple[Any, ...]:
    rows = notion_query_rows(raw)
    assert rows is not None
    return rows


def _fixture_rows() -> tuple[Any, ...]:
    raw: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return _rows(raw)


def test_fixture_row_becomes_a_todo_and_the_unreadable_project_becomes_none() -> None:
    parsed = parse_todos(_fixture_rows(), CONFIG, {PROJECT_ID: "Sandbox Project A"})

    assert parsed.discarded == 0
    first, second = parsed.items
    assert first.id == "9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f"
    assert first.database_id == DATABASE_ID
    assert first.name == "Tarea con proyecto"
    assert first.project == "Sandbox Project A"
    assert first.status == "in_progress"
    assert first.end_estimated == date(2026, 12, 10)
    assert first.end_actual is None
    assert first.url == "https://app.notion.com/p/9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f"
    assert second.project is None
    assert second.status == "pending"
    assert second.end_estimated is None


def test_row_with_unknown_status_is_discarded_and_counted() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Estado raro",
                "Status": "Archived",
                "url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5b",
            }
        ],
        "has_more": False,
    }

    parsed = parse_todos(_rows(raw), CONFIG, {})

    assert parsed.items == ()
    assert parsed.discarded == 1


def test_row_with_unreadable_date_is_discarded_and_counted() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Fecha rota",
                "Status": "Pending",
                "date:End (estimated):start": "not-a-date",
                "date:End (estimated):is_datetime": 0,
                "url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5c",
            }
        ],
        "has_more": False,
    }

    parsed = parse_todos(_rows(raw), CONFIG, {})

    assert parsed.items == ()
    assert parsed.discarded == 1


def test_row_without_name_is_discarded() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Status": "Pending",
                "url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5d",
            }
        ],
        "has_more": False,
    }

    assert parse_todos(_rows(raw), CONFIG, {}).discarded == 1


def test_datetime_dates_are_read_as_their_local_day() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Con hora",
                "Status": "Pending",
                "date:End (estimated):start": "2026-12-18T09:30:00-03:00",
                "date:End (estimated):is_datetime": 1,
                "url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5e",
            }
        ],
        "has_more": False,
    }

    parsed = parse_todos(_rows(raw), CONFIG, {})

    assert parsed.items[0].end_estimated == date(2026, 12, 18)


PROJECTS = NotionProjects(
    database_id="3333333333333333333333333333cccc",
    data_source_id="4444444444444444444444444444dddd",
    open_view_url="https://app.notion.com/p/3333333333333333333333333333cccc?v=6666666666666666666666666666ffff",
    status_map=NotionStatusMap(
        pending=("Planned",), in_progress=("Active",), finished=("Finished",)
    ),
    todos_property="TO-DOs",
)
TODO_URL = "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5f"


def test_projects_map_their_id_to_their_name_status_and_relation() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Sandbox Project A",
                "Status": "Active",
                "TO-DOs": json.dumps([TODO_URL]),
                "url": f"https://app.notion.com/p/{PROJECT_ID}",
            },
            {"url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5e"},
        ],
        "has_more": False,
    }

    projects = parse_projects(_rows(raw), PROJECTS)

    assert [(p.id, p.name, p.status) for p in projects] == [
        (PROJECT_ID, "Sandbox Project A", "in_progress")
    ]
    assert projects[0].todo_ids == ("0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5f",)


def test_project_relation_is_none_when_absent_or_unreadable() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Without relation",
                "Status": "Active",
                "url": f"https://app.notion.com/p/{PROJECT_ID}",
            },
            {
                "Name": "Broken relation",
                "Status": "Active",
                "TO-DOs": "[not json",
                "url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5e",
            },
        ],
        "has_more": False,
    }

    projects = parse_projects(_rows(raw), PROJECTS)

    assert [p.todo_ids for p in projects] == [None, None]


def test_project_relation_is_unknown_when_the_config_has_no_property() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Sandbox Project A",
                "Status": "Active",
                "TO-DOs": json.dumps([TODO_URL]),
                "url": f"https://app.notion.com/p/{PROJECT_ID}",
            }
        ],
        "has_more": False,
    }
    config = PROJECTS.model_copy(update={"todos_property": None})

    assert parse_projects(_rows(raw), config)[0].todo_ids is None


def test_project_with_an_empty_relation_is_known_to_have_no_todos() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Empty",
                "Status": "Active",
                "TO-DOs": "[]",
                "url": f"https://app.notion.com/p/{PROJECT_ID}",
            }
        ],
        "has_more": False,
    }

    assert parse_projects(_rows(raw), PROJECTS)[0].todo_ids == ()


def test_finished_row_is_dropped_without_counting_it_as_discarded() -> None:
    raw: dict[str, Any] = {
        "results": [
            {
                "Name": "Ya terminada",
                "Status": "Finished",
                "url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5e",
            },
            {
                "Name": "Pendiente",
                "Status": "Pending",
                "url": "https://app.notion.com/p/0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5f",
            },
        ],
        "has_more": False,
    }

    parsed = parse_todos(_rows(raw), CONFIG, {})

    assert [item.name for item in parsed.items] == ["Pendiente"]
    assert parsed.discarded == 0
