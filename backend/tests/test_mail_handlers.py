"""The mail local tools (D-056, D-080, D-118): ``mail_triage`` asks the order to wait for a pass
only when the profile releases mail and the days are a whole number; a failed pass is a failed
read. ``mail_read`` answers from the state, with a one-line summary that names counts only."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import pytest

from jarvis.brain.local_tools import ReadFailedError
from jarvis.mail.classify import BatchClassifier
from jarvis.mail.handlers import mail_handlers
from jarvis.mail.service import summary_text

STARTED = "started"
Deferred = tuple[str, Callable[[], Awaitable[object]], bool]


class _Service:
    def __init__(self, *, enabled: bool) -> None:
        self.enabled = enabled
        self.refreshed: list[object] = []
        self.fail_next = False
        self.status = "done"
        self.updated_at = "2026-12-22T09:00:00+00:00"

    def panel_data(self) -> dict[str, Any]:
        return {
            "updated_at": self.updated_at,
            "status": self.status,
            "counts": {"read": 1, "trashed": 2, "labeled": 0, "doubtful": 3, "important": 4},
            "more": True,
            "missing_labels": [],
        }

    async def refresh(self, days: int | None) -> None:
        self.refreshed.append(days)
        if self.fail_next:
            # The service saves a failed pass instead of raising (D-079).
            self.status = "failed"
            self.updated_at = "2026-12-22T09:05:00+00:00"


class _Defer:
    def __init__(self) -> None:
        self.calls: list[Deferred] = []

    def __call__(
        self, key: str, work: Callable[[], Awaitable[object]], *, cancellable: bool
    ) -> str:
        self.calls.append((key, work, cancellable))
        return STARTED


def _handlers(service: _Service) -> tuple[dict[str, Any], _Defer]:
    defer = _Defer()
    handlers = mail_handlers(service, BatchClassifier(), defer)  # type: ignore[arg-type]
    return handlers, defer


async def test_triage_asks_the_order_to_wait_and_runs_the_pass_only_when_the_read_runs() -> None:
    service = _Service(enabled=True)
    handlers, defer = _handlers(service)

    answer = await handlers["mail_triage"]({"days": 7})

    assert answer == {"text": STARTED}
    assert [(key, cancellable) for key, _, cancellable in defer.calls] == [("mail_triage", False)]
    assert service.refreshed == []
    await defer.calls[0][1]()
    assert service.refreshed == [7]


async def test_a_failed_pass_is_a_failed_read() -> None:
    service = _Service(enabled=True)
    handlers, defer = _handlers(service)
    await handlers["mail_triage"]({"days": 7})
    service.fail_next = True

    with pytest.raises(ReadFailedError):
        await defer.calls[0][1]()


async def test_triage_refuses_a_profile_without_mail_and_bad_days() -> None:
    handlers, defer = _handlers(_Service(enabled=False))
    with pytest.raises(ValueError):
        await handlers["mail_triage"]({})
    with pytest.raises(ValueError):
        await handlers["mail_triage"]({"days": 0})

    enabled, enabled_defer = _handlers(_Service(enabled=True))
    with pytest.raises(ValueError):
        await enabled["mail_triage"]({"days": True})
    assert defer.calls == []
    assert enabled_defer.calls == []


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
