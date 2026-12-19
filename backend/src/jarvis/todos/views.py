"""Today and tomorrow (plan § 6, D-001, D-062). Pure: the clock and the zone are arguments.

"Today" holds the TO-DOs whose estimated end is today or earlier (overdue ones included) and the
``in_progress`` ones without an estimated end. "Tomorrow" holds the ones whose estimated end is the
next day. Finished TO-DOs never show, except the ones with a change still waiting to reach Notion
(D-062): those are classified as they were before the change (``originals``: id -> status before
the queued change). ``now`` is an aware datetime; ``tz`` is the zone of the day (``None`` for the
zone of the PC).
"""

from collections.abc import Iterable, Mapping
from dataclasses import replace
from datetime import date, datetime, timedelta, tzinfo

from jarvis.todos.model import Todo, TodoStatus


def local_day(now: datetime, tz: tzinfo | None = None) -> date:
    return now.astimezone(tz).date()


def effective(todo: Todo, originals: Mapping[str, TodoStatus] | None = None) -> Todo:
    """The TO-DO as the views classify it: a finished one with a change waiting to sync (D-062)
    reads with the status it had before that change."""
    if originals and todo.status == "finished" and todo.id in originals:
        return replace(todo, status=originals[todo.id])
    return todo


def is_overdue(todo: Todo, day: date) -> bool:
    return todo.status != "finished" and todo.end_estimated is not None and todo.end_estimated < day


def today(
    todos: Iterable[Todo],
    now: datetime,
    tz: tzinfo | None = None,
    originals: Mapping[str, TodoStatus] | None = None,
) -> list[Todo]:
    day = local_day(now, tz)
    selected: list[Todo] = []
    for todo in todos:
        viewed = effective(todo, originals)
        if viewed.status == "finished":
            continue
        due = viewed.end_estimated is not None and viewed.end_estimated <= day
        undated_in_progress = viewed.status == "in_progress" and viewed.end_estimated is None
        if due or undated_in_progress:
            selected.append(todo)
    return _sorted(selected)


def tomorrow(
    todos: Iterable[Todo],
    now: datetime,
    tz: tzinfo | None = None,
    originals: Mapping[str, TodoStatus] | None = None,
) -> list[Todo]:
    next_day = local_day(now, tz) + timedelta(days=1)
    selected: list[Todo] = []
    for todo in todos:
        viewed = effective(todo, originals)
        if viewed.status != "finished" and viewed.end_estimated == next_day:
            selected.append(todo)
    return _sorted(selected)


def _sorted(todos: list[Todo]) -> list[Todo]:
    return sorted(todos, key=lambda todo: (todo.end_estimated or date.max, todo.name))
