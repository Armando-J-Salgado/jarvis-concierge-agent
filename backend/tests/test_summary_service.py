"""SummaryService (phase 5, D-092, D-097) with fake sources: the news freshness rule, the first
triage with no baseline, a failed read that does not stop the run, a failure that still ends the
summary, one run at a time, and the store's rows."""

import asyncio
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from support_actions import open_store

from jarvis.dates.service import RefreshOutcome as DatesOutcome
from jarvis.events.schema import Event, PanelEvent
from jarvis.mail.seen import SeenStore
from jarvis.summary.compose import Writer
from jarvis.summary.service import FAILED_TEXT, SummaryService, _is_fresh
from jarvis.summary.store import FAILED, RESTART_REASON, RUNNING, SummaryStore
from jarvis.todos.service import RefreshOutcome as TodosOutcome

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)
ZONE = ZoneInfo("America/El_Salvador")
WORDS = " ".join(["word"] * 70)
BRIEFING = "\n\n".join(
    f"[[{name}]]\n{WORDS}" for name in ("dates", "mail", "todos", "cleanup", "news")
)


class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


class Dates:
    def __init__(self, outcome: DatesOutcome | Exception) -> None:
        self._outcome = outcome
        self.calls = 0

    async def refresh(self) -> DatesOutcome:
        self.calls += 1
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome

    def panel_data(self) -> dict[str, Any]:
        return {"events": [], "timezone": "America/El_Salvador"}

    def zone(self) -> ZoneInfo:
        return ZONE


class Todos:
    def __init__(self) -> None:
        self.calls = 0

    async def refresh(self) -> TodosOutcome:
        self.calls += 1
        return TodosOutcome(ok=True, reason="ok")

    def panel_data(self) -> dict[str, Any]:
        return {"today": []}


class Mail:
    """Answers ``no_baseline`` until a refresh with days, as the real triage does (D-083)."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.calls: list[int | None] = []
        self._status = "no_baseline"

    async def refresh(self, days: int | None = None) -> None:
        self.calls.append(days)
        if days is not None:
            self._status = "done"

    def panel_data(self) -> dict[str, Any]:
        counts = {"read": 0, "trashed": 0, "labeled": 0, "doubtful": 0, "important": 0}
        return {"status": self._status, "counts": counts}


class News:
    def __init__(self, updated_at: str | None) -> None:
        self.updated_at = updated_at
        self.calls = 0

    async def refresh(self) -> None:
        self.calls += 1

    def panel_data(self) -> dict[str, Any]:
        return {"updated_at": self.updated_at, "topics": []}


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


def _service(
    conn: sqlite3.Connection,
    *,
    dates: Dates | None = None,
    todos: Todos | None = None,
    mail: Mail | None = None,
    news: News | None = None,
    write: Writer | None = None,
    clock: Clock | None = None,
    steps: list[str] | None = None,
) -> tuple[SummaryService, list[str], list[Event]]:
    replies: list[str] = []
    events: list[Event] = []

    async def ok_writer(_prompt: str) -> str | None:
        return BRIEFING

    service = SummaryService(
        conn,
        dates=dates or Dates(DatesOutcome(ok=True, reason="ok")),  # type: ignore[arg-type]
        todos=todos or Todos(),  # type: ignore[arg-type]
        mail=mail or Mail(),  # type: ignore[arg-type]
        news=news or News(None),  # type: ignore[arg-type]
        seen=SeenStore(conn),
        write=write or ok_writer,
        reply=replies.append,
        publish=events.append,
        clock=clock or Clock(),
        quota=lambda: None,
        pending_questions=lambda: 0,
        progress=(steps if steps is not None else []).append,
    )
    return service, replies, events


def test_the_run_reports_each_part_in_order(conn: sqlite3.Connection) -> None:
    steps: list[str] = []
    service, _, _ = _service(conn, steps=steps)

    asyncio.run(service.run())

    assert steps == ["calendar", "todos", "mail", "news", "writing"]


def test_a_failed_read_does_not_stop_the_steps_after_it(conn: sqlite3.Connection) -> None:
    steps: list[str] = []
    service, _, _ = _service(conn, dates=Dates(RuntimeError("boom")), steps=steps)

    asyncio.run(service.run())

    assert steps == ["calendar", "todos", "mail", "news", "writing"]


def test_the_recent_news_is_not_reported_as_a_step(conn: sqlite3.Connection) -> None:
    steps: list[str] = []
    news = News((NOW - timedelta(hours=1)).isoformat())
    service, _, _ = _service(conn, news=news, steps=steps)

    asyncio.run(service.run())

    assert steps == ["calendar", "todos", "mail", "writing"]


def test_the_mail_is_not_reported_when_it_is_not_released(conn: sqlite3.Connection) -> None:
    steps: list[str] = []
    service, _, _ = _service(conn, mail=Mail(enabled=False), steps=steps)

    asyncio.run(service.run())

    assert steps == ["calendar", "todos", "news", "writing"]


def test_news_read_less_than_three_hours_ago_is_reused() -> None:
    assert _is_fresh((NOW - timedelta(hours=1)).isoformat(), NOW) is True


def test_news_read_more_than_three_hours_ago_is_read_again() -> None:
    assert _is_fresh((NOW - timedelta(hours=4)).isoformat(), NOW) is False


def test_news_never_read_is_read() -> None:
    assert _is_fresh(None, NOW) is False


def test_news_is_not_searched_when_its_reading_is_recent(conn: sqlite3.Connection) -> None:
    news = News((NOW - timedelta(hours=1)).isoformat())
    service, _, _ = _service(conn, news=news)

    asyncio.run(service.run())

    assert news.calls == 0


def test_news_is_searched_when_its_reading_is_four_hours_old(conn: sqlite3.Connection) -> None:
    news = News((NOW - timedelta(hours=4)).isoformat())
    service, _, _ = _service(conn, news=news)

    asyncio.run(service.run())

    assert news.calls == 1


def test_a_first_triage_without_baseline_reads_one_day(conn: sqlite3.Connection) -> None:
    mail = Mail()
    service, _, _ = _service(conn, mail=mail)

    asyncio.run(service.run())

    assert mail.calls == [None, 1]


def test_no_triage_when_mail_is_not_released(conn: sqlite3.Connection) -> None:
    mail = Mail(enabled=False)
    service, _, _ = _service(conn, mail=mail)

    asyncio.run(service.run())

    assert mail.calls == []


def test_a_failed_dates_read_is_stale_and_the_summary_still_ends(conn: sqlite3.Connection) -> None:
    service, replies, _ = _service(conn, dates=Dates(DatesOutcome(ok=False, reason="failed")))

    asyncio.run(service.run())

    stored = service.latest()
    assert stored is not None
    assert stored["status"] == "done"
    assert stored["stale_sections"] == [{"section": "dates", "reason": "failed"}]
    assert stored["sections"]["dates"]["stale"] is True
    assert replies == [stored["text"]]


def test_an_exception_in_a_read_is_stale_too(conn: sqlite3.Connection) -> None:
    service, _, _ = _service(conn, dates=Dates(RuntimeError("boom")))

    asyncio.run(service.run())

    stored = service.latest()
    assert stored is not None
    assert stored["status"] == "done"
    assert stored["stale_sections"] == [{"section": "dates", "reason": "error"}]


def test_a_failed_wording_ends_as_failed_and_says_so(conn: sqlite3.Connection) -> None:
    async def broken(_prompt: str) -> str | None:
        raise RuntimeError("brain exploded")

    service, replies, _ = _service(conn, write=broken)

    asyncio.run(service.run_claimed())

    stored = service.latest()
    assert stored is not None
    assert stored["status"] == "failed"
    assert stored["reason"] == "error"
    assert replies == [FAILED_TEXT]
    assert service.claim() is True  # the slot is free again after the run


def test_the_summary_panel_carries_the_stored_body(conn: sqlite3.Connection) -> None:
    service, _, events = _service(conn)

    asyncio.run(service.run())

    panels = [e for e in events if isinstance(e, PanelEvent) and e.payload.panel == "summary"]
    assert panels[-1].payload.data["status"] == "done"
    assert panels[-1].payload.data["text"] == service.latest()["text"]  # type: ignore[index]


def test_one_summary_at_a_time(conn: sqlite3.Connection) -> None:
    service, _, _ = _service(conn)

    assert service.claim() is True
    assert service.claim() is False
    service.release()
    assert service.claim() is True


def test_a_summary_left_running_by_a_dead_process_is_failed(conn: sqlite3.Connection) -> None:
    store = SummaryStore(conn)
    store.start(NOW.isoformat(), None)
    service, _, _ = _service(conn)

    assert service.recover_interrupted() == 1

    row = conn.execute("SELECT status, reason FROM summaries").fetchone()
    assert (row["status"], row["reason"]) == (FAILED, RESTART_REASON)
    assert RUNNING != FAILED


def test_latest_is_none_before_the_first_summary(conn: sqlite3.Connection) -> None:
    service, _, _ = _service(conn)

    assert service.latest() is None


def test_informational_mail_is_listed_in_the_summary_and_never_sent_to_the_model(
    conn: sqlite3.Connection,
) -> None:
    now = datetime.now(UTC)
    conn.execute(
        "INSERT INTO mail_seen (message_id, pass_id, klass, sender_name, sender, subject, snippet, "
        "date_epoch, date, read_at) VALUES ('i1', 'p1', 'informational', 'Shop', "
        "'shop@example.com', "
        "'Winter sale', 'Snippet', ?, ?, NULL)",
        (int(now.timestamp()), now.isoformat()),
    )
    prompts: list[str] = []

    async def recording(prompt: str) -> str | None:
        prompts.append(prompt)
        return BRIEFING

    service, _, _ = _service(conn, write=recording)
    asyncio.run(service.run())

    stored = service.latest()
    assert stored is not None
    assert stored["informational"] == [
        {"sender": "Shop", "subject": "Winter sale", "date": stored["informational"][0]["date"]}
    ]
    assert stored["informational"][0]["date"].startswith(now.strftime("%Y-%m-%dT%H:%M"))
    assert "Winter sale" not in prompts[0]
    assert stored["sections"] is not None
    assert "informational" not in stored["sections"]
