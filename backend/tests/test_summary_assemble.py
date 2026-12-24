"""The summary sections (phase 5, D-095): fixed order, caps, today's events only, stale marks."""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from jarvis.mail.seen import SeenMessage
from jarvis.summary.assemble import (
    MAX_EVENTS,
    MAX_HEADLINES,
    MAX_INFORMATIONAL,
    MAX_MAIL,
    MAX_TODOS,
    SECTION_ORDER,
    assemble,
    informational_section,
    mark_stale,
)

TODAY = date(2026, 12, 23)


def _event(index: int, start: str, **extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "id": f"e{index}",
        "title": f"Event {index}",
        "start": start,
        "end": start,
        "all_day": False,
        "meet_url": None,
    }
    base.update(extra)
    return base


def _message(index: int, subject: str = "Subject") -> SeenMessage:
    return SeenMessage(
        message_id=f"m{index}",
        klass="important",
        sender_name=f"Sender {index}",
        sender=f"s{index}@example.com",
        subject=subject,
        snippet="Snippet",
        date=datetime(2026, 12, 23, 8, tzinfo=UTC),
    )


def _assemble(**overrides: object) -> dict[str, Any]:
    args: dict[str, object] = {
        "today": TODAY,
        "dates": {"events": []},
        "important": [],
        "todos": [],
        "counts": {},
        "questions": 0,
        "news": {"topics": []},
    }
    args.update(overrides)
    return assemble(**args)  # type: ignore[arg-type]


def test_sections_come_in_the_fixed_order() -> None:
    sections = _assemble()

    assert list(sections) == list(SECTION_ORDER) == ["dates", "mail", "todos", "cleanup", "news"]


def test_dates_keep_only_today_with_time_title_and_meet() -> None:
    panel = {
        "events": [
            _event(1, "2026-12-23T10:00:00-06:00", meet_url="https://meet.google.com/x"),
            _event(2, "2026-12-24T09:00:00-06:00"),
            _event(3, "2026-12-23", all_day=True),
        ]
    }

    section = _assemble(dates=panel)["dates"]

    assert section["items"] == [
        {"time": "10:00", "title": "Event 1", "meet": True},
        {"time": "all day", "title": "Event 3", "meet": False},
    ]
    assert section["total"] == 2


def test_dates_are_capped_but_the_total_is_kept() -> None:
    events = [_event(i, f"2026-12-23T{8 + i % 10:02d}:00:00-06:00") for i in range(12)]

    section = _assemble(dates={"events": events})["dates"]

    assert len(section["items"]) == MAX_EVENTS == 10
    assert section["total"] == 12


def test_mail_is_capped_at_eight_with_sender_subject_and_snippet() -> None:
    important = [_message(i, f"Subject {i}") for i in range(10)]

    section = _assemble(important=important)["mail"]

    assert len(section["items"]) == MAX_MAIL == 8
    assert section["items"][0] == {
        "sender": "Sender 0",
        "subject": "Subject 0",
        "snippet": "Snippet",
    }
    assert section["total"] == 10


def test_todos_are_capped_at_fifteen() -> None:
    todos: list[dict[str, Any]] = [
        {"name": f"Task {i}", "project": None, "status": "pending"} for i in range(20)
    ]

    section = _assemble(todos=todos)["todos"]

    assert len(section["items"]) == MAX_TODOS == 15
    assert section["total"] == 20


def test_cleanup_counts_and_questions() -> None:
    section = _assemble(
        counts={"read": 3, "trashed": 2, "labeled": 1, "doubtful": 4, "important": 9},
        questions=2,
    )["cleanup"]

    assert section == {"read": 3, "trashed": 2, "labeled": 1, "doubtful": 4, "questions": 2}


def test_news_keeps_three_headlines_per_topic_and_the_failed_topics() -> None:
    news = {
        "topics": [
            {
                "name": "Tennis",
                "error": None,
                "headlines": [
                    {"title": f"T{i}", "url": "https://x", "source": "a.com"} for i in range(5)
                ],
            },
            {"name": "Games", "error": "read_failed", "headlines": []},
        ]
    }

    topics = _assemble(news=news)["news"]["topics"]

    assert len(topics) == 2
    assert len(topics[0]["headlines"]) == MAX_HEADLINES == 3
    assert topics[0]["headlines"][0] == {"title": "T0", "url": "https://x", "source": "a.com"}
    assert topics[1] == {"name": "Games", "error": "read_failed", "headlines": []}


def test_mark_stale_adds_the_flag_and_reason_to_each_section() -> None:
    sections = _assemble()

    marked = mark_stale(sections, {"dates": "failed"})

    assert marked["dates"]["stale"] is True
    assert marked["dates"]["stale_reason"] == "failed"
    assert marked["mail"]["stale"] is False
    assert marked["mail"]["stale_reason"] is None
    assert "stale" not in sections["dates"]  # the input is not changed


def test_news_headlines_keep_their_url_for_the_detail_view() -> None:
    news = {
        "topics": [
            {
                "name": "Tennis",
                "error": None,
                "headlines": [
                    {"title": "Final", "url": "https://example.com/a", "source": "a.com"}
                ],
            }
        ]
    }

    topics = _assemble(news=news)["news"]["topics"]

    assert topics[0]["headlines"] == [
        {"title": "Final", "url": "https://example.com/a", "source": "a.com"}
    ]


def test_informational_mail_lists_sender_subject_and_date_capped_at_fifty() -> None:
    messages = [
        SeenMessage(
            message_id=f"i{index}",
            klass="informational",
            sender_name=f"Shop {index}",
            sender=f"s{index}@example.com",
            subject=f"Offer {index}",
            snippet="x",
            date=datetime(2026, 12, 23, 9, 30, tzinfo=UTC),
        )
        for index in range(60)
    ]

    items = informational_section(messages)

    assert len(items) == MAX_INFORMATIONAL == 50
    assert items[0] == {
        "sender": "Shop 0",
        "subject": "Offer 0",
        "date": "2026-12-23T09:30:00+00:00",
    }


def test_informational_mail_is_empty_when_there_is_none() -> None:
    assert informational_section([]) == []


def test_todos_carry_their_due_date_and_how_late_they_are() -> None:
    late = (TODAY - timedelta(days=3)).isoformat()
    todos: list[dict[str, Any]] = [
        # The name says something else on purpose: the dates are the truth.
        {
            "name": "Due tomorrow",
            "project": "Work",
            "status": "pending",
            "end_estimated": late,
            "overdue": True,
        },
        {
            "name": "Pay the rent",
            "project": None,
            "status": "pending",
            "end_estimated": TODAY.isoformat(),
            "overdue": False,
        },
        {
            "name": "No date",
            "project": None,
            "status": "in_progress",
            "end_estimated": None,
            "overdue": False,
        },
    ]

    section = _assemble(todos=todos)["todos"]

    assert section["overdue"] == 1
    assert [(item["due"], item["days_overdue"]) for item in section["items"]] == [
        (late, 3),
        (TODAY.isoformat(), 0),
        (None, 0),
    ]
