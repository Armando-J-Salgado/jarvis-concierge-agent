"""The TO-DO as Jarvis keeps it (plan § 6, D-002, D-003).

A TO-DO is one row of the global TO-DOs base. Its status is one of the three states Jarvis uses,
whatever the Notion names are (``fuentes-notion`` maps them, see ``parse.py``). Dates are days:
the estimated end is what "today" and "tomorrow" read; the actual ones are set by the sync.
"""

import json
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

TodoStatus = Literal["pending", "in_progress", "finished"]
TODO_STATUSES: tuple[TodoStatus, ...] = ("pending", "in_progress", "finished")


@dataclass(frozen=True)
class Todo:
    id: str
    database_id: str
    project: str | None
    name: str
    status: TodoStatus
    start_estimated: date | None
    start_actual: date | None
    end_estimated: date | None
    end_actual: date | None
    url: str


def todo_to_json(todo: Todo) -> dict[str, Any]:
    """The cache form of a TO-DO: plain values, dates as ISO days."""
    return {
        "id": todo.id,
        "database_id": todo.database_id,
        "project": todo.project,
        "name": todo.name,
        "status": todo.status,
        "start_estimated": _day(todo.start_estimated),
        "start_actual": _day(todo.start_actual),
        "end_estimated": _day(todo.end_estimated),
        "end_actual": _day(todo.end_actual),
        "url": todo.url,
    }


def todo_from_json(raw: dict[str, Any]) -> Todo:
    """Inverse of ``todo_to_json``. Raises ``ValueError`` or ``KeyError`` on a damaged entry."""
    return Todo(
        id=str(raw["id"]),
        database_id=str(raw["database_id"]),
        project=_text(raw["project"]),
        name=str(raw["name"]),
        status=_state(raw["status"]),
        start_estimated=_read_day(raw["start_estimated"]),
        start_actual=_read_day(raw["start_actual"]),
        end_estimated=_read_day(raw["end_estimated"]),
        end_actual=_read_day(raw["end_actual"]),
        url=str(raw["url"]),
    )


def _day(value: date | None) -> str | None:
    return value.isoformat() if value is not None else None


def _read_day(value: object) -> date | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("stored date is not text")
    return date.fromisoformat(value)


def _text(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("stored project is not text")
    return value


@dataclass(frozen=True)
class Original:
    """What Notion had for the TO-DO when its first queued change was made (the "before").

    The sync builds the inverse of a change from these values (plan § 6, D-049).
    """

    status: TodoStatus
    start_actual: date | None
    end_actual: date | None


@dataclass(frozen=True)
class QueuedChange:
    """The one open change of a TO-DO in the local queue: the last status wins (plan § 6)."""

    todo_id: str
    status: TodoStatus
    original: Original


def change_to_json(change: QueuedChange) -> str:
    return json.dumps(
        {
            "todo_id": change.todo_id,
            "status": change.status,
            "original": {
                "status": change.original.status,
                "start_actual": _day(change.original.start_actual),
                "end_actual": _day(change.original.end_actual),
            },
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


def change_from_json(raw: str) -> QueuedChange:
    """Inverse of ``change_to_json``. Raises ``ValueError`` or ``KeyError`` on a damaged payload."""
    data: dict[str, Any] = json.loads(raw)
    original: dict[str, Any] = data["original"]
    return QueuedChange(
        todo_id=str(data["todo_id"]),
        status=_state(data["status"]),
        original=Original(
            status=_state(original["status"]),
            start_actual=_read_day(original["start_actual"]),
            end_actual=_read_day(original["end_actual"]),
        ),
    )


def _state(value: object) -> TodoStatus:
    state = as_status(value)
    if state is None:
        raise ValueError("unknown TO-DO status")
    return state


def as_status(value: object) -> TodoStatus | None:
    """The state named by ``value``, or None if it is not one of the three states."""
    for state in TODO_STATUSES:
        if value == state:
            return state
    return None


@dataclass(frozen=True)
class Project:
    """An open project as the Projects refresh read it (plan § 7).

    ``status`` is None when the Notion name is not in the status map. ``todo_ids`` lists every
    TO-DO of the relation, finished ones included; None means the relation could not be read,
    so finishing the project must not propose its deletion (NFR: no orphans without saying so).
    """

    id: str
    name: str
    status: TodoStatus | None
    todo_ids: tuple[str, ...] | None


def project_to_json(project: Project) -> dict[str, Any]:
    return {
        "id": project.id,
        "name": project.name,
        "status": project.status,
        "todos": list(project.todo_ids) if project.todo_ids is not None else None,
    }


def project_from_json(raw: dict[str, Any]) -> Project:
    """Inverse of ``project_to_json``. Raises ``ValueError`` or ``KeyError`` on a damaged entry."""
    todos = raw["todos"]
    if todos is not None and not isinstance(todos, list):
        raise ValueError("stored project relation is not a list")
    return Project(
        id=str(raw["id"]),
        name=str(raw["name"]),
        status=as_status(raw["status"]),
        todo_ids=None if todos is None else tuple(str(item) for item in todos),
    )
