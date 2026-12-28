"""The five sections of the daily summary, assembled in code (phase 5, D-095). Pure: no I/O, no
clock. The model only writes the words; what goes in each section is decided here.

The order is fixed: dates, mail, todos, cleanup, news. Each section has a cap (10 events, 8 mail
messages, 15 TO-DOs, 3 headlines per topic) and keeps its ``total`` so the text can say there is
more. Sections are plain JSON values. Nothing here logs; the caller decides what to log (D-050).
"""

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any

from jarvis.mail.seen import SeenMessage

SECTION_ORDER: tuple[str, ...] = ("dates", "mail", "todos", "cleanup", "news")
MAX_EVENTS = 10
MAX_MAIL = 8
MAX_TODOS = 15
MAX_HEADLINES = 3
MAX_INFORMATIONAL = 50
ALL_DAY = "all day"


def assemble(
    *,
    today: date,
    dates: Mapping[str, Any],
    important: Sequence[SeenMessage],
    todos: Sequence[Mapping[str, Any]],
    counts: Mapping[str, int],
    questions: int,
    news: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    """The five sections, keyed by name, in ``SECTION_ORDER``."""
    return {
        "dates": dates_section(dates, today),
        "mail": mail_section(important),
        "todos": todos_section(todos, today),
        "cleanup": cleanup_section(counts, questions),
        "news": news_section(news),
    }


def dates_section(panel: Mapping[str, Any], today: date) -> dict[str, Any]:
    """The events that start today, in the calendar's zone (the panel's own zone). Each one has
    its time (``HH:MM`` or ``all day``), its title and whether it has a Meet link."""
    day = today.isoformat()
    events = [event for event in panel.get("events", []) if str(event["start"])[:10] == day]
    items = [
        {
            "time": ALL_DAY if event.get("all_day") else str(event["start"])[11:16],
            "title": str(event["title"]),
            "meet": bool(event.get("meet_url")),
        }
        for event in events[:MAX_EVENTS]
    ]
    return {"items": items, "total": len(events)}


def mail_section(important: Sequence[SeenMessage]) -> dict[str, Any]:
    """The important mail of the last 24 hours: sender, subject and snippet (D-093)."""
    items = [
        {"sender": message.sender_name, "subject": message.subject, "snippet": message.snippet}
        for message in important[:MAX_MAIL]
    ]
    return {"items": items, "total": len(important)}


def todos_section(todos: Sequence[Mapping[str, Any]], today: date) -> dict[str, Any]:
    """The TO-DOs of today and the overdue ones: name, project, status, due date and how many days
    late each one is (0 when it is not overdue). Without the dates the model guesses them."""
    items = [
        {
            "name": str(todo["name"]),
            "project": todo.get("project"),
            "status": str(todo["status"]),
            "due": todo.get("end_estimated"),
            "days_overdue": _days_overdue(todo, today),
        }
        for todo in todos[:MAX_TODOS]
    ]
    overdue = sum(1 for todo in todos if todo.get("overdue"))
    return {"items": items, "total": len(todos), "overdue": overdue}


def _days_overdue(todo: Mapping[str, Any], today: date) -> int:
    due = todo.get("end_estimated")
    if not todo.get("overdue") or not isinstance(due, str):
        return 0
    return (today - date.fromisoformat(due[:10])).days


def cleanup_section(counts: Mapping[str, int], questions: int) -> dict[str, Any]:
    """What the last triage did (its counts) and the questions still waiting for the user."""
    return {
        "read": int(counts.get("read", 0)),
        "trashed": int(counts.get("trashed", 0)),
        "labeled": int(counts.get("labeled", 0)),
        "doubtful": int(counts.get("doubtful", 0)),
        "questions": int(questions),
    }


def news_section(panel: Mapping[str, Any]) -> dict[str, Any]:
    """The headlines of each topic, at most three each: title, url and source. A topic whose search
    failed keeps its name and an empty list."""
    topics = []
    for topic in panel.get("topics", []):
        headlines = [
            {
                "title": str(item["title"]),
                "url": str(item.get("url", "")),
                "source": str(item["source"]),
            }
            for item in topic.get("headlines", [])[:MAX_HEADLINES]
        ]
        topics.append(
            {"name": str(topic["name"]), "error": topic.get("error"), "headlines": headlines}
        )
    return {"topics": topics}


def mark_stale(
    sections: Mapping[str, dict[str, Any]], stale: Mapping[str, str]
) -> dict[str, dict[str, Any]]:
    """Adds ``stale`` and ``stale_reason`` to each section. A section whose read failed keeps its
    cache and says so (D-092). Returns a new mapping; the input is not changed."""
    marked: dict[str, dict[str, Any]] = {}
    for name in SECTION_ORDER:
        reason = stale.get(name)
        marked[name] = {
            **sections[name],
            "stale": reason is not None,
            "stale_reason": reason,
        }
    return marked


def informational_section(messages: Sequence[SeenMessage]) -> list[dict[str, str]]:
    """Today's informational mail (D-096): sender, subject and date, capped. It is shown to the
    user only; the model never gets it (its wording sees the cleanup counts)."""
    return [
        {
            "sender": message.sender_name,
            "subject": message.subject,
            "date": message.date.isoformat(),
        }
        for message in messages[:MAX_INFORMATIONAL]
    ]
