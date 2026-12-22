"""Calendar readers (plan § 1.3, § 5 step 1): normalized events from the captured shapes.

The fixtures in ``fixtures/calendar`` are placeholders built from the captured forms. Nothing
here touches a connector.
"""

import json
from datetime import timedelta, timezone, tzinfo
from pathlib import Path
from typing import Any

import pytest

from jarvis.tools.responses import (
    calendar_event,
    calendar_event_id,
    calendar_events,
    calendar_list,
    calendar_organizer_email,
    calendar_written_to,
    learned_principal,
)

FIXTURES = Path(__file__).parent / "fixtures" / "calendar"
# El Salvador: UTC-6 all year (no DST since 2017). A fixed offset keeps the tests independent of
# the tz database of the machine.
ZONE: tzinfo = timezone(timedelta(hours=-6))
CALENDAR = "principal@example.com"


def _load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# ---- calendar_list -----------------------------------------------------------


def test_calendar_list_reads_id_name_and_zone() -> None:
    entries = calendar_list(_load("list_calendars.json"))

    assert entries is not None
    assert [entry.id for entry in entries] == [
        "principal@example.com",
        "es.sv#holiday@group.v.calendar.google.com",
        "jarvis-test@group.calendar.google.com",
    ]
    assert entries[1].name == "Festivos en El Salvador"
    assert entries[0].time_zone == "America/El_Salvador"


def test_calendar_list_accepts_a_bare_list() -> None:
    raw = [{"id": "a@example.com", "summary": "Trabajo", "timeZone": "UTC"}]

    entries = calendar_list(raw)

    assert entries is not None and entries[0].name == "Trabajo"


def test_calendar_list_defaults_name_to_id_and_zone_to_none() -> None:
    entries = calendar_list({"calendars": [{"id": "x@example.com"}]})

    assert entries is not None
    assert entries[0].name == "x@example.com"
    assert entries[0].time_zone is None


@pytest.mark.parametrize("raw", [None, "text", {"calendars": "no"}, {"calendars": [3]}])
def test_calendar_list_unreadable_is_none(raw: object) -> None:
    assert calendar_list(raw) is None


def test_calendar_list_without_id_is_unreadable() -> None:
    assert calendar_list({"calendars": [{"summary": "sin id"}]}) is None


# ---- calendar_events ---------------------------------------------------------


def test_events_are_normalized_to_the_principal_zone() -> None:
    page = calendar_events(
        _load("list_events_page1.json"),
        calendar_id=CALENDAR,
        calendar_name="principal",
        zone=ZONE,
    )

    assert page is not None
    timed = next(event for event in page.events if event.id == "evt_timed_offset")
    assert timed.start == "2026-12-23T10:00:00-06:00"
    assert timed.end == "2026-12-23T10:30:00-06:00"
    assert timed.all_day is False
    assert timed.calendar_id == CALENDAR
    assert timed.calendar_name == "principal"
    assert timed.title == "Reunion de placeholder"
    assert timed.meet_url == "https://meet.google.com/aaa-bbbb-ccc"
    assert timed.location == "Sala placeholder"
    assert timed.html_link is not None


def test_utc_datetime_is_converted_to_the_principal_zone() -> None:
    page = calendar_events(
        _load("list_events_page2.json"),
        calendar_id=CALENDAR,
        calendar_name="principal",
        zone=ZONE,
    )

    assert page is not None
    assert page.events[0].start == "2026-12-25T10:00:00-06:00"


def test_all_day_event_keeps_dates_and_exclusive_end() -> None:
    page = calendar_events(
        _load("list_events_page1.json"),
        calendar_id=CALENDAR,
        calendar_name="principal",
        zone=ZONE,
    )

    assert page is not None
    all_day = next(event for event in page.events if event.id == "evt_all_day")
    assert all_day.all_day is True
    assert all_day.start == "2026-12-24"
    assert all_day.end == "2026-12-25"
    assert all_day.meet_url is None


def test_cancelled_and_malformed_events_are_dropped_and_malformed_counted() -> None:
    page = calendar_events(
        _load("list_events_page1.json"),
        calendar_id=CALENDAR,
        calendar_name="principal",
        zone=ZONE,
    )

    assert page is not None
    ids = [event.id for event in page.events]
    assert "evt_cancelled" not in ids
    assert "evt_broken" not in ids
    assert page.discarded == 1


def test_recurring_instance_keeps_its_master_id() -> None:
    page = calendar_events(
        _load("list_events_page1.json"),
        calendar_id=CALENDAR,
        calendar_name="principal",
        zone=ZONE,
    )

    assert page is not None
    instance = next(event for event in page.events if event.recurring_event_id is not None)
    assert instance.id == "master_20261224T160000Z"
    assert instance.recurring_event_id == "master"


def test_next_page_token_is_read_and_absent_on_last_page() -> None:
    first = calendar_events(
        _load("list_events_page1.json"), calendar_id=CALENDAR, calendar_name="p", zone=ZONE
    )
    last = calendar_events(
        _load("list_events_page2.json"), calendar_id=CALENDAR, calendar_name="p", zone=ZONE
    )

    assert first is not None and first.next_page_token in {"page-2-placeholder"}
    assert last is not None and last.next_page_token is None


def test_missing_events_key_means_empty_list() -> None:
    page = calendar_events(
        _load("list_events_empty.json"), calendar_id=CALENDAR, calendar_name="p", zone=ZONE
    )

    assert page is not None
    assert page.events == ()
    assert page.discarded == 0


def test_events_that_are_not_a_list_make_the_page_unreadable() -> None:
    page = calendar_events({"events": "no"}, calendar_id=CALENDAR, calendar_name="p", zone=ZONE)

    assert page is None


def test_missing_optional_fields_take_defaults() -> None:
    raw = {
        "events": [
            {
                "id": "evt_min",
                "start": {"dateTime": "2026-12-23T10:00:00-06:00"},
                "end": {"dateTime": "2026-12-23T11:00:00-06:00"},
            }
        ]
    }

    page = calendar_events(raw, calendar_id=CALENDAR, calendar_name="p", zone=ZONE)

    assert page is not None
    event = page.events[0]
    assert event.title == ""
    assert event.meet_url is None
    assert event.location is None
    assert event.recurring_event_id is None


def test_naive_datetime_is_malformed() -> None:
    raw = {
        "events": [
            {
                "id": "evt_naive",
                "start": {"dateTime": "2026-12-23T10:00:00"},
                "end": {"dateTime": "2026-12-23T11:00:00"},
            }
        ]
    }

    page = calendar_events(raw, calendar_id=CALENDAR, calendar_name="p", zone=ZONE)

    assert page is not None
    assert page.events == ()
    assert page.discarded == 1


# ---- calendar_event (create, get, update) ------------------------------------


def test_created_event_with_utc_times_is_normalized() -> None:
    event = calendar_event(
        _load("create_event.json"), calendar_id=CALENDAR, calendar_name="Jarvis Test", zone=ZONE
    )

    assert event is not None
    assert event.id == "evt_created_placeholder"
    assert event.start == "2026-12-23T10:00:00-06:00"
    assert event.end == "2026-12-23T10:30:00-06:00"
    assert event.meet_url == "https://meet.google.com/ddd-eeee-fff"


def test_meet_falls_back_to_video_entry_point_and_empty_conference_is_none() -> None:
    raw = {
        "id": "evt_x",
        "start": {"dateTime": "2026-12-23T10:00:00Z"},
        "end": {"dateTime": "2026-12-23T11:00:00Z"},
        "conferenceData": {"videoEntryPoint": {"uri": "https://meet.google.com/zzz-zzzz-zzz"}},
    }
    event = calendar_event(raw, calendar_id=CALENDAR, calendar_name="p", zone=ZONE)

    assert event is not None and event.meet_url == "https://meet.google.com/zzz-zzzz-zzz"
    raw["conferenceData"] = {}
    event = calendar_event(raw, calendar_id=CALENDAR, calendar_name="p", zone=ZONE)
    assert event is not None and event.meet_url is None


def test_cancelled_or_broken_single_event_is_none() -> None:
    cancelled = {
        "id": "evt_c",
        "status": "cancelled",
        "start": {"dateTime": "2026-12-23T10:00:00Z"},
        "end": {"dateTime": "2026-12-23T11:00:00Z"},
    }

    assert calendar_event(cancelled, calendar_id=CALENDAR, calendar_name="p", zone=ZONE) is None
    assert (
        calendar_event({"id": "evt_b"}, calendar_id=CALENDAR, calendar_name="p", zone=ZONE) is None
    )


# ---- ids and the written calendar --------------------------------------------


def test_calendar_event_id_reads_the_root_id() -> None:
    assert calendar_event_id(_load("create_event.json")) == "evt_created_placeholder"
    assert calendar_event_id({"id": ""}) is None
    assert calendar_event_id("texto") is None


def test_organizer_email_only_when_organizer_is_self() -> None:
    assert calendar_organizer_email(_load("create_event.json")) == (
        "jarvis-test@group.calendar.google.com"
    )
    assert calendar_organizer_email({"organizer": {"email": "a@x.com", "self": False}}) is None
    assert calendar_organizer_email({}) is None


def test_written_calendar_comes_from_the_call_then_the_organizer() -> None:
    created = _load("create_event.json")

    assert calendar_written_to(
        {"calendarId": "jarvis-test@group.calendar.google.com"}, created
    ) == ("jarvis-test@group.calendar.google.com")
    assert calendar_written_to({}, created) == "jarvis-test@group.calendar.google.com"
    assert calendar_written_to({"calendarId": "primary"}, created) == (
        "jarvis-test@group.calendar.google.com"
    )


def test_written_calendar_without_organizer_stays_primary() -> None:
    assert calendar_written_to({}, {"id": "evt_x"}) == "primary"
    assert calendar_written_to({"calendarId": "primary"}, {"id": "evt_x"}) == "primary"
    assert calendar_written_to({"calendarId": "other@x.com"}, {"id": "evt_x"}) == "other@x.com"


def test_written_calendar_of_an_explicit_id_is_that_id_even_when_the_organizer_is_self() -> None:
    answer = {"id": "evt_x", "organizer": {"email": CALENDAR, "self": True}}

    assert calendar_written_to({"calendarId": "shared@x.com"}, answer) == "shared@x.com"


def test_learned_principal_comes_from_an_answer_to_primary_only() -> None:
    answer = {"id": "evt_x", "organizer": {"email": CALENDAR, "self": True}}

    assert learned_principal({}, answer) == CALENDAR
    assert learned_principal({"calendarId": "primary"}, answer) == CALENDAR
    assert learned_principal({"calendarId": "shared@x.com"}, answer) is None
    assert learned_principal({}, {"id": "evt_x"}) is None
    assert learned_principal({}, {"organizer": {"email": "a@x.com", "self": False}}) is None
