"""The mail local tools (D-056, D-080): ``mail_triage`` schedules a pass only when the profile
releases mail and the days are a whole number; ``mail_read`` answers from the state, with a
one-line summary that names counts only."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from jarvis.mail.classify import BatchClassifier
from jarvis.mail.handlers import mail_handlers
from jarvis.mail.service import summary_text


class _Service:
    def __init__(self, *, enabled: bool) -> None:
        self.enabled = enabled
        self.refreshed: list[object] = []

    def panel_data(self) -> dict[str, Any]:
        return {
            "updated_at": "2026-12-22T09:00:00+00:00",
            "status": "done",
            "counts": {"read": 1, "trashed": 2, "labeled": 0, "doubtful": 3, "important": 4},
            "more": True,
            "missing_labels": [],
        }

    def refresh(self, days: int | None) -> Awaitable[None]:
        self.refreshed.append(days)

        async def done() -> None:
            return None

        return done()


def _handlers(service: _Service) -> tuple[dict[str, Any], list[Callable[[], Awaitable[object]]]]:
    scheduled: list[Callable[[], Awaitable[object]]] = []
    handlers = mail_handlers(service, BatchClassifier(), scheduled.append)  # type: ignore[arg-type]
    return handlers, scheduled


async def test_triage_schedules_the_pass_after_the_order_and_runs_nothing_now() -> None:
    service = _Service(enabled=True)
    handlers, scheduled = _handlers(service)

    answer = await handlers["mail_triage"]({"days": 7})
    await scheduled[0]()

    assert answer == {"text": "mail triage scheduled"}
    assert service.refreshed == [7]


async def test_triage_refuses_a_profile_without_mail_and_bad_days() -> None:
    handlers, scheduled = _handlers(_Service(enabled=False))
    with pytest.raises(ValueError):
        await handlers["mail_triage"]({})
    with pytest.raises(ValueError):
        await handlers["mail_triage"]({"days": 0})

    enabled, _ = _handlers(_Service(enabled=True))
    with pytest.raises(ValueError):
        await enabled["mail_triage"]({"days": True})
    assert scheduled == []


async def test_read_answers_the_state_and_a_summary_of_counts() -> None:
    handlers, _ = _handlers(_Service(enabled=True))

    answer = await handlers["mail_read"]({})

    assert answer["status"] == "done"
    assert answer["summary"] == (
        "Marked 1 as read, moved 2 to trash, labeled 0; 3 doubtful. "
        "More unread mail is waiting for the next triage."
    )


def test_the_summary_without_more_has_no_waiting_sentence() -> None:
    data = {
        "updated_at": datetime(2026, 12, 22, tzinfo=UTC).isoformat(),
        "status": "done",
        "counts": {"read": 0, "trashed": 0, "labeled": 0, "doubtful": 0, "important": 0},
        "more": False,
        "missing_labels": [],
    }

    assert summary_text(data) == "Marked 0 as read, moved 0 to trash, labeled 0; 0 doubtful."
