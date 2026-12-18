"""Turns the rows of the saved views into TO-DOs and Projects (plan § 6, § 1.4, D-060).

A row that cannot be interpreted (no name, a status that is not in ``status_map``, an
unreadable date) is discarded and only counted: its content is never logged (D-050). Finished
rows are dropped without being counted. A relation (``Project``) that does not resolve to a
known project leaves ``project`` empty; it does not discard the row.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

from jarvis.config.schemas import (
    NotionDateProperties,
    NotionProjects,
    NotionStatusMap,
    NotionTodos,
)
from jarvis.todos.model import Project, Todo, TodoStatus
from jarvis.tools.responses import (
    NotionDateValue,
    NotionRow,
    notion_relation_ids,
    notion_relation_or_none,
)

NAME_PROPERTY = "Name"
STATUS_PROPERTY = "Status"


@dataclass(frozen=True)
class ParsedTodos:
    items: tuple[Todo, ...]
    discarded: int


def parse_todos(
    rows: Sequence[NotionRow], config: NotionTodos, project_names: Mapping[str, str]
) -> ParsedTodos:
    items: list[Todo] = []
    discarded = 0
    for row in rows:
        if status_of(row.values.get(STATUS_PROPERTY), config.status_map) == "finished":
            continue  # the saved view leaves them out already; this keeps the panel right anyway
        todo = _todo(row, config, project_names)
        if todo is None:
            discarded += 1
        else:
            items.append(todo)
    return ParsedTodos(items=tuple(items), discarded=discarded)


def parse_projects(rows: Sequence[NotionRow], config: NotionProjects) -> tuple[Project, ...]:
    """The open projects, with their status and their TO-DO relation (plan § 7). A row without a
    readable name is left out; a relation that cannot be read is kept as None, not guessed."""
    projects: list[Project] = []
    for row in rows:
        name = row.values.get(NAME_PROPERTY)
        if not isinstance(name, str) or not name:
            continue
        relation = (
            notion_relation_or_none(row.values.get(config.todos_property))
            if config.todos_property is not None
            else None
        )
        projects.append(
            Project(
                id=row.id,
                name=name,
                status=status_of(row.values.get(STATUS_PROPERTY), config.status_map),
                todo_ids=relation,
            )
        )
    return tuple(projects)


def status_of(name: object, status_map: NotionStatusMap) -> TodoStatus | None:
    """The Jarvis state of a Notion status name, or None if the map does not list it."""
    if not isinstance(name, str):
        return None
    groups: tuple[tuple[TodoStatus, tuple[str, ...]], ...] = (
        ("pending", status_map.pending),
        ("in_progress", status_map.in_progress),
        ("finished", status_map.finished),
    )
    for state, names in groups:
        if name in names:
            return state
    return None


def _todo(row: NotionRow, config: NotionTodos, project_names: Mapping[str, str]) -> Todo | None:
    name = row.values.get(NAME_PROPERTY)
    status = status_of(row.values.get(STATUS_PROPERTY), config.status_map)
    if not isinstance(name, str) or not name or status is None:
        return None
    dates = _dates(row, config.dates)
    if dates is None:
        return None
    start_estimated, start_actual, end_estimated, end_actual = dates
    return Todo(
        id=row.id,
        database_id=config.database_id,
        project=_project(row, config.project_property, project_names),
        name=name,
        status=status,
        start_estimated=start_estimated,
        start_actual=start_actual,
        end_estimated=end_estimated,
        end_actual=end_actual,
        url=_url(row),
    )


def _project(row: NotionRow, property_name: str, project_names: Mapping[str, str]) -> str | None:
    for project_id in notion_relation_ids(row.values.get(property_name)):
        name = project_names.get(project_id)
        if name is not None:
            return name
    return None


def _dates(
    row: NotionRow, names: NotionDateProperties
) -> tuple[date | None, date | None, date | None, date | None] | None:
    """The four dates, or None if one of them is present but cannot be read."""
    values: list[date | None] = []
    for property_name in (
        names.start_estimated,
        names.start_actual,
        names.end_estimated,
        names.end_actual,
    ):
        raw = row.dates.get(property_name)
        if raw is None:
            values.append(None)
            continue
        day = _day(raw)
        if day is None:
            return None
        values.append(day)
    return values[0], values[1], values[2], values[3]


def _day(value: NotionDateValue) -> date | None:
    try:
        if value.is_datetime:
            moment = datetime.fromisoformat(value.start)
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
            return moment.date()
        return date.fromisoformat(value.start)
    except ValueError:
        return None


def _url(row: NotionRow) -> str:
    """Rows come without their url in the values; the id is the page id (plan § 1.4)."""
    return f"https://app.notion.com/p/{row.id}"
