"""Photos of calendar events (D-068): the editable fields, normalized the same way as Dates."""

import json
from datetime import timedelta, timezone
from typing import Any

from jarvis.dates.model import DEFAULT_ZONE_NAME
from jarvis.tools.photos import (
    EDITABLE_FIELDS,
    EventPhoto,
    photo_from_event,
    photo_from_json,
    photo_from_response,
    photo_to_json,
)
from jarvis.tools.responses import CalendarEvent

ZONE = timezone(timedelta(hours=-6))  # the principal's zone in these tests (UTC-6, as El Salvador)
EVENT_ID = "evt_team_sync"


def _timed(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "id": EVENT_ID,
        "summary": "Team sync",
        "status": "confirmed",
        "start": {"dateTime": "2026-12-23T16:00:00Z", "timeZone": "America/El_Salvador"},
        "end": {"dateTime": "2026-12-23T16:30:00Z", "timeZone": "America/El_Salvador"},
        "location": "Room 4",
        "description": "Agenda placeholder",
        "organizer": {"email": "owner@example.com", "self": True},
        "attendees": [{"email": "guest@example.com"}],
    }
    base.update(overrides)
    return base


def test_photo_from_a_utc_answer_is_normalized_to_the_principal_zone() -> None:
    photo = photo_from_response(_timed(), ZONE)

    assert photo is not None
    assert photo.fields["startTime"] == "2026-12-23T10:00:00-06:00"
    assert photo.fields["endTime"] == "2026-12-23T10:30:00-06:00"
    assert photo.fields["allDay"] is False
    assert photo.fields["summary"] == "Team sync"
    assert photo.fields["location"] == "Room 4"
    assert photo.fields["description"] == "Agenda placeholder"


def test_photo_from_the_cache_matches_the_one_from_an_answer() -> None:
    from_answer = photo_from_response(_timed(), ZONE)
    cached = CalendarEvent(
        id=EVENT_ID,
        calendar_id="primary",
        calendar_name="owner@example.com",
        title="Team sync",
        start="2026-12-23T10:00:00-06:00",
        end="2026-12-23T10:30:00-06:00",
        all_day=False,
        meet_url=None,
        html_link=None,
        location="Room 4",
        status="confirmed",
        recurring_event_id=None,
    )

    from_cache = photo_from_event(cached)

    assert from_answer is not None
    for field in ("summary", "startTime", "endTime", "allDay", "location"):
        assert from_cache.fields[field] == from_answer.fields[field]
    assert "description" not in from_cache.fields  # the cache keeps no description


def test_all_day_photo_keeps_dates_and_the_exclusive_end() -> None:
    raw = {
        "id": EVENT_ID,
        "summary": "Holiday",
        "start": {"date": "2026-12-24"},
        "end": {"date": "2026-12-25"},
    }

    photo = photo_from_response(raw, ZONE)

    assert photo is not None
    assert photo.fields["allDay"] is True
    assert photo.fields["startTime"] == "2026-12-24"
    assert photo.fields["endTime"] == "2026-12-25"


def test_description_is_absent_when_the_answer_has_no_description_key() -> None:
    raw = _timed()
    del raw["description"]

    photo = photo_from_response(raw, ZONE)

    assert photo is not None
    assert "description" not in photo.fields


def test_photo_stores_only_editable_fields() -> None:
    photo = photo_from_response(_timed(), ZONE)

    assert photo is not None
    assert set(photo.fields) <= set(EDITABLE_FIELDS)
    text = photo_to_json(photo)
    assert "guest@example.com" not in text
    assert "owner@example.com" not in text


def test_recurring_master_is_marked_as_a_series() -> None:
    photo = photo_from_response(_timed(recurrence=["RRULE:FREQ=DAILY;COUNT=3"]), ZONE)

    assert photo is not None
    assert photo.series is True


def test_instance_is_not_a_series() -> None:
    photo = photo_from_response(
        _timed(id=f"{EVENT_ID}_20261223T160000Z", recurringEventId=EVENT_ID), ZONE
    )

    assert photo is not None
    assert photo.series is False


def test_unreadable_answer_gives_no_photo() -> None:
    assert photo_from_response({"id": EVENT_ID}, ZONE) is None
    assert photo_from_response({"id": EVENT_ID, "status": "cancelled"}, ZONE) is None
    assert photo_from_response("not-json", ZONE) is None


def test_photo_json_round_trips() -> None:
    photo = photo_from_response(_timed(), ZONE)
    assert photo is not None

    restored = photo_from_json(photo_to_json(photo))

    assert restored == EventPhoto(fields=photo.fields, series=False)
    assert json.loads(photo_to_json(photo))["fields"]["summary"] == "Team sync"


def test_damaged_photo_json_raises_value_error() -> None:
    for text in ("[]", '{"fields": "x"}', "{nope"):
        try:
            photo_from_json(text)
        except (ValueError, KeyError, TypeError):
            continue
        raise AssertionError(f"accepted a damaged photo: {text}")


def test_default_zone_name_is_the_fallback_used_by_dates() -> None:
    assert DEFAULT_ZONE_NAME == "America/El_Salvador"
