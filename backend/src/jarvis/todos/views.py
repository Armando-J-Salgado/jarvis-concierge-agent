"""Today and tomorrow (plan § 6, D-001). Pure: the clock and the zone are arguments.

"Today" holds the TO-DOs whose estimated end is today or earlier (overdue ones included) and the
``in_progress`` ones without an estimated end. "Tomorrow" holds the ones whose estimated end is the
next day. Finished TO-DOs never show. ``now`` is an aware datetime; ``tz`` is the zone of the day
(``None`` for the zone of the PC).
"""

from collections.abc import Iterable
from datetime import date, datetime, timedelta, tzinfo

from jarvis.todos.model import Todo


def local_day(now: datetime, tz: tzinfo | None = None) -> date:
    return now.astimezone(tz).date()


def is_overdue(todo: Todo, day: date) -> bool:
    return todo.status != "finished" and todo.end_estimated is not None and todo.end_estimated < day


def today(todos: Iterable[Todo], now: datetime, tz: tzinfo | None = None) -> list[Todo]:
    day = local_day(now, tz)
    selected = [
        todo
        for todo in todos
        if todo.status != "finished"
        and (
            (todo.end_estimated is not None and todo.end_estimated <= day)
            or (todo.status == "in_progress" and todo.end_estimated is None)
        )
    ]
    return _sorted(selected)


def tomorrow(todos: Iterable[Todo], now: datetime, tz: tzinfo | None = None) -> list[Todo]:
    next_day = local_day(now, tz) + timedelta(days=1)
    selected = [
        todo for todo in todos if todo.status != "finished" and todo.end_estimated == next_day
    ]
    return _sorted(selected)


def _sorted(todos: list[Todo]) -> list[Todo]:
    return sorted(todos, key=lambda todo: (todo.end_estimated or date.max, todo.name))
