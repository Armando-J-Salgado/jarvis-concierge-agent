"""Photos of calendar events (D-068): saved from answers, read for edits and undo, with the Dates
cache as the fallback. Nothing here touches a connector; a failing save never breaks a write."""

import logging
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from jarvis.dates.model import CalendarState, Snapshot, snapshot_to_json
from jarvis.dates.photos import EventPhotos
from jarvis.dates.service import DatesService
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import CacheRepository, CalendarSnapshotsRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_GET_EVENT,
    CALENDAR_LIST_EVENTS,
    CALENDAR_UPDATE_EVENT,
)
from jarvis.tools.responses import CalendarEvent

NOW = datetime(2026, 12, 22, 15, 0, tzinfo=timezone(timedelta(hours=-6)))
PRINCIPAL = "principal@example.com"
JARVIS = "jarvis-test@group.calendar.google.com"
EVENT = "evt_team_sync"
# The organizer of an answer is the calendar it landed in, when that calendar is the user's own.
ORGANIZER_OF_JARVIS = {"email": JARVIS, "self": True}
ORGANIZER_OF_PRINCIPAL = {"email": PRINCIPAL, "self": True}


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def _service(conn: sqlite3.Connection) -> DatesService:
    return DatesService(conn, run_exact=_no_run, publish=lambda _event: None, clock=lambda: NOW)


async def _no_run(calls: Any) -> list[Any]:
    return []


def _seed_cache(conn: sqlite3.Connection, events: tuple[CalendarEvent, ...] = ()) -> None:
    snapshot = Snapshot(
        refreshed_at=NOW.isoformat(),
        timezone="America/El_Salvador",
        principal_id=PRINCIPAL,
        window_start=datetime(2026, 12, 22, tzinfo=timezone(timedelta(hours=-6))).isoformat(),
        window_end=datetime(2026, 12, 29, tzinfo=timezone(timedelta(hours=-6))).isoformat(),
        calendars=(CalendarState(id=PRINCIPAL, name=PRINCIPAL, primary=True, error=None),),
        events=events,
    )
    CacheRepository(conn).put("dates", snapshot_to_json(snapshot))


def _answer(**overrides: Any) -> dict[str, Any]:
    answer: dict[str, Any] = {
        "id": EVENT,
        "summary": "Team sync",
        "status": "confirmed",
        "start": {"dateTime": "2026-12-23T16:00:00Z"},
        "end": {"dateTime": "2026-12-23T16:30:00Z"},
        "location": "Room 4",
        "description": "Agenda placeholder",
        "organizer": ORGANIZER_OF_JARVIS,
        "htmlLink": "https://calendar.example/placeholder",
        "attendees": [{"email": "guest@example.com"}],
    }
    answer.update(overrides)
    return answer


def _cached(**overrides: Any) -> CalendarEvent:
    values: dict[str, Any] = {
        "id": EVENT,
        "calendar_id": PRINCIPAL,
        "calendar_name": PRINCIPAL,
        "title": "Team sync",
        "start": "2026-12-23T10:00:00-06:00",
        "end": "2026-12-23T10:30:00-06:00",
        "all_day": False,
        "meet_url": None,
        "html_link": None,
        "location": "Room 4",
        "status": "confirmed",
        "recurring_event_id": None,
    }
    values.update(overrides)
    return CalendarEvent(**values)


def _photos(conn: sqlite3.Connection) -> EventPhotos:
    return EventPhotos(conn, _service(conn))


def test_an_answer_of_get_event_is_saved_and_read_back_normalized(
    conn: sqlite3.Connection,
) -> None:
    photos = _photos(conn)

    photos.note(ToolCall(CALENDAR_GET_EVENT, {"calendarId": JARVIS, "eventId": EVENT}), _answer())

    photo = photos.lookup(JARVIS, EVENT)
    assert photo is not None
    assert photo.fields["startTime"] == "2026-12-23T10:00:00-06:00"
    assert photo.fields["description"] == "Agenda placeholder"


def test_the_saved_photo_keeps_only_editable_fields(conn: sqlite3.Connection) -> None:
    photos = _photos(conn)

    photos.note(ToolCall(CALENDAR_GET_EVENT, {"calendarId": JARVIS, "eventId": EVENT}), _answer())

    stored = CalendarSnapshotsRepository(conn).get(JARVIS, EVENT)
    assert stored is not None
    assert "guest@example.com" not in stored
    assert "calendar.example" not in stored


def test_a_create_without_calendar_is_saved_under_the_principal_alias(
    conn: sqlite3.Connection,
) -> None:
    _seed_cache(conn)
    photos = _photos(conn)

    photos.note(
        ToolCall(CALENDAR_CREATE_EVENT, {"summary": "x"}),
        _answer(organizer=ORGANIZER_OF_PRINCIPAL),
    )

    assert photos.lookup(None, EVENT) is not None
    assert photos.lookup("primary", EVENT) is not None
    assert photos.lookup(PRINCIPAL, EVENT) is not None


def test_an_edit_answer_replaces_the_saved_photo(conn: sqlite3.Connection) -> None:
    photos = _photos(conn)
    call = ToolCall(CALENDAR_UPDATE_EVENT, {"calendarId": JARVIS, "eventId": EVENT})
    photos.note(call, _answer())

    photos.note(call, _answer(summary="Renamed"))

    photo = photos.lookup(JARVIS, EVENT)
    assert photo is not None
    assert photo.fields["summary"] == "Renamed"


def test_other_tools_save_nothing(conn: sqlite3.Connection) -> None:
    photos = _photos(conn)

    photos.note(ToolCall(CALENDAR_LIST_EVENTS, {"calendarId": JARVIS}), _answer())

    assert photos.lookup(JARVIS, EVENT) is None


def test_without_a_saved_photo_the_dates_cache_is_the_fallback(conn: sqlite3.Connection) -> None:
    _seed_cache(conn, (_cached(calendar_id=JARVIS),))

    photo = _photos(conn).lookup(JARVIS, EVENT)

    assert photo is not None
    assert photo.fields["startTime"] == "2026-12-23T10:00:00-06:00"
    assert "description" not in photo.fields


def test_a_saved_photo_wins_over_the_cache(conn: sqlite3.Connection) -> None:
    _seed_cache(conn, (_cached(calendar_id=JARVIS),))
    photos = _photos(conn)
    photos.note(ToolCall(CALENDAR_GET_EVENT, {"calendarId": JARVIS, "eventId": EVENT}), _answer())

    photo = photos.lookup(JARVIS, EVENT)

    assert photo is not None
    assert "description" in photo.fields


def test_a_damaged_saved_photo_reads_as_none_without_cache(conn: sqlite3.Connection) -> None:
    CalendarSnapshotsRepository(conn).put(JARVIS, EVENT, "{not json")

    assert _photos(conn).lookup(JARVIS, EVENT) is None


def test_an_unknown_event_has_no_photo(conn: sqlite3.Connection) -> None:
    assert _photos(conn).lookup(JARVIS, "evt_unknown") is None


def test_a_failed_save_does_not_raise_and_logs_no_content(
    conn: sqlite3.Connection, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    photos = _photos(conn)

    def broken_put(*_args: object) -> None:
        raise sqlite3.OperationalError("disk I/O error near Team sync")

    monkeypatch.setattr(CalendarSnapshotsRepository, "put", lambda self, *a: broken_put(*a))
    with caplog.at_level(logging.ERROR, logger="jarvis.dates"):
        photos.note(
            ToolCall(CALENDAR_GET_EVENT, {"calendarId": JARVIS, "eventId": EVENT}), _answer()
        )

    assert "Team sync" not in caplog.text
    assert "Agenda placeholder" not in caplog.text
    assert any(record.levelno == logging.ERROR for record in caplog.records)


def test_a_create_without_calendar_teaches_the_principal_and_its_photo_is_read_as_primary(
    conn: sqlite3.Connection,
) -> None:
    service = _service(conn)
    photos = EventPhotos(conn, service)
    call = ToolCall(CALENDAR_CREATE_EVENT, {"summary": "x"})
    answer = _answer(organizer=ORGANIZER_OF_PRINCIPAL)

    # The same order as the hooks: the principal is learned before the photo is saved (D-072).
    service.learn_principal(call, answer)
    photos.note(call, answer)

    assert service.principal_id() == PRINCIPAL
    assert photos.lookup("primary", EVENT) is not None
    assert photos.lookup(None, EVENT) is not None
    assert photos.lookup(PRINCIPAL, EVENT) is not None


def test_a_photo_saved_as_primary_before_the_principal_is_known_is_still_found(
    conn: sqlite3.Connection,
) -> None:
    service = _service(conn)
    photos = EventPhotos(conn, service)
    photos.note(
        ToolCall(CALENDAR_CREATE_EVENT, {"summary": "x"}),
        _answer(organizer={"email": PRINCIPAL, "self": False}),
    )

    service.learn_principal(
        ToolCall(CALENDAR_GET_EVENT, {"eventId": EVENT}), _answer(organizer=ORGANIZER_OF_PRINCIPAL)
    )

    assert photos.lookup(None, EVENT) is not None
    assert photos.lookup("primary", EVENT) is not None
