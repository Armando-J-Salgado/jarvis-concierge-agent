"""The ``summary_run`` local tool (phase 5, D-048, D-097): it schedules one summary after the order,
answers at once, and refuses a second one while the first holds the slot."""

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from jarvis.summary.handlers import summary_handlers


class FakeService:
    def __init__(self) -> None:
        self.free = True
        self.run_claimed = object()

    def claim(self) -> bool:
        if not self.free:
            return False
        self.free = False
        return True

    def release(self) -> None:
        self.free = True


def _handler(
    service: FakeService, scheduled: list[object]
) -> Callable[[dict[str, Any]], Awaitable[Any]]:
    def schedule(work: Callable[[], Awaitable[object]]) -> None:
        scheduled.append(work)

    handlers = summary_handlers(service, schedule)  # type: ignore[arg-type]
    return handlers["summary_run"]


def test_summary_run_schedules_the_summary_once() -> None:
    service = FakeService()
    scheduled: list[object] = []
    handler = _handler(service, scheduled)

    answer = _run(handler({}))

    assert answer == {"text": "daily summary scheduled"}
    assert scheduled == [service.run_claimed]


def test_a_second_request_is_answered_and_not_queued() -> None:
    service = FakeService()
    scheduled: list[object] = []
    handler = _handler(service, scheduled)
    _run(handler({}))

    answer = _run(handler({}))

    assert answer == {"text": "a daily summary is already running"}
    assert len(scheduled) == 1


def test_a_refused_schedule_frees_the_slot_and_raises() -> None:
    service = FakeService()

    def full(_work: Callable[[], Awaitable[object]]) -> None:
        raise RuntimeError("queue full")

    handlers = summary_handlers(service, full)  # type: ignore[arg-type]

    with pytest.raises(RuntimeError):
        _run(handlers["summary_run"]({}))
    assert service.free is True


def _run(awaitable: Awaitable[Any]) -> Any:
    async def go() -> Any:
        return await awaitable

    return asyncio.run(go())
