"""Today and tomorrow views (plan § 6, D-001): pure functions over TO-DOs and a clock."""

from datetime import UTC, date, datetime, timedelta, timezone

from jarvis.todos.model import Todo, TodoStatus
from jarvis.todos.views import is_overdue, today, tomorrow

TZ = timezone(timedelta(hours=-3))
DAY = date(2026, 12, 17)


def _todo(
    name: str,
    status: TodoStatus = "pending",
    end: date | None = None,
    end_actual: date | None = None,
) -> Todo:
    return Todo(
        id=name,
        database_id="db",
        project=None,
        name=name,
        status=status,
        start_estimated=None,
        start_actual=None,
        end_estimated=end,
        end_actual=end_actual,
        url=f"https://app.notion.com/p/{name}",
    )


SANDBOX = [
    _todo("hoy", end=DAY),
    _todo("manana", end=DAY + timedelta(days=1)),
    _todo("atrasado", end=DAY - timedelta(days=3)),
    _todo("en curso", status="in_progress"),
    _todo("terminado", status="finished", end=DAY, end_actual=DAY),
]
NOON = datetime(2026, 12, 17, 12, 0, tzinfo=TZ)


def test_today_has_due_overdue_and_in_progress_without_date_but_not_finished() -> None:
    names = [todo.name for todo in today(SANDBOX, NOON, TZ)]

    assert names == ["atrasado", "hoy", "en curso"]


def test_tomorrow_has_only_the_tasks_due_the_next_day() -> None:
    assert [todo.name for todo in tomorrow(SANDBOX, NOON, TZ)] == ["manana"]


def test_finished_todos_never_appear_even_if_due_today() -> None:
    finished = [_todo("fin", status="finished", end=DAY)]

    assert today(finished, NOON, TZ) == []
    assert tomorrow(finished, NOON, TZ) == []


def test_in_progress_with_a_future_end_is_not_in_today() -> None:
    later = [_todo("despues", status="in_progress", end=DAY + timedelta(days=5))]

    assert today(later, NOON, TZ) == []


def test_midnight_moves_the_day_in_the_given_timezone() -> None:
    before = datetime(2026, 12, 17, 23, 59, tzinfo=TZ)
    after = datetime(2026, 12, 18, 0, 0, tzinfo=TZ)

    assert [t.name for t in today(SANDBOX, before, TZ)] == ["atrasado", "hoy", "en curso"]
    assert [t.name for t in today(SANDBOX, after, TZ)] == [
        "atrasado",
        "hoy",
        "manana",
        "en curso",
    ]
    assert [t.name for t in tomorrow(SANDBOX, before, TZ)] == ["manana"]
    assert [t.name for t in tomorrow(SANDBOX, after, TZ)] == []


def test_utc_instant_is_converted_to_the_local_day() -> None:
    # 02:30 UTC on the 18th is still the evening of the 17th in UTC-3.
    instant = datetime(2026, 12, 18, 2, 30, tzinfo=UTC)

    assert [t.name for t in today(SANDBOX, instant, TZ)] == ["atrasado", "hoy", "en curso"]


def test_is_overdue_marks_only_open_todos_whose_estimate_passed() -> None:
    assert is_overdue(_todo("a", end=DAY - timedelta(days=1)), DAY)
    assert not is_overdue(_todo("b", end=DAY), DAY)
    assert not is_overdue(_todo("c", status="finished", end=DAY - timedelta(days=1)), DAY)
    assert not is_overdue(_todo("d"), DAY)


def test_finished_with_a_change_waiting_to_sync_shows_as_before_the_change() -> None:
    # D-062: the queue says finished, but Notion still has it pending and due today.
    queued = [_todo("cambio", status="finished", end=DAY)]

    names = [todo.name for todo in today(queued, NOON, TZ, {"cambio": "pending"})]

    assert names == ["cambio"]
    assert [todo.name for todo in today(queued, NOON, TZ)] == []


def test_waiting_change_keeps_its_day_in_tomorrow() -> None:
    queued = [_todo("manana", status="finished", end=DAY + timedelta(days=1))]

    assert [todo.name for todo in tomorrow(queued, NOON, TZ, {"manana": "in_progress"})] == [
        "manana"
    ]


def test_effective_only_changes_a_finished_todo_that_has_an_open_change() -> None:
    from jarvis.todos.views import effective

    finished = _todo("fin", status="finished", end=DAY)
    pending = _todo("pen", status="pending", end=DAY)

    assert effective(finished, {"fin": "pending"}).status == "pending"
    assert effective(finished, {}).status == "finished"
    assert effective(pending, {"pen": "in_progress"}).status == "pending"
