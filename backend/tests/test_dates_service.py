"""Dates (plan phase 3, § 5 steps 2, 3 and 5; D-065, D-067, D-071, D-072).

The exact runner is scripted from the calendar fixtures: nothing touches a connector.
Every test uses a fixed clock on 2026-12-22 (UTC-6), so the window is 22 to 29 December.
"""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from jarvis.brain.base import ExactResult, ExactStatus
from jarvis.dates.service import DatesService
from jarvis.events.schema import Event, PanelEvent
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import CacheRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    CALENDAR_GET_EVENT,
    CALENDAR_LIST_CALENDARS,
    CALENDAR_LIST_EVENTS,
    CALENDAR_UPDATE_EVENT,
)

FIXTURES = Path(__file__).parent / "fixtures" / "calendar"
NOW = datetime(2026, 12, 22, 15, 0, tzinfo=timezone(timedelta(hours=-6)))
PRINCIPAL = "principal@example.com"
JARVIS = "jarvis-test@group.calendar.google.com"
HOLIDAYS = "es.sv#holiday@group.v.calendar.google.com"


def _json(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class Script:
    """Answers each call of a batch from a table keyed by (tool, calendarId, pageToken)."""

    def __init__(self) -> None:
        self.batches: list[list[ToolCall]] = []
        self.answers: dict[tuple[str, str | None, str | None], tuple[ExactStatus, Any]] = {}

    def answer(
        self,
        tool: str,
        response: Any,
        *,
        calendar: str | None = None,
        page: str | None = None,
        status: ExactStatus = "executed",
    ) -> None:
        self.answers[(tool, calendar, page)] = (status, response)

    async def run(self, calls: Sequence[ToolCall]) -> list[ExactResult]:
        self.batches.append(list(calls))
        results: list[ExactResult] = []
        for call in calls:
            key = (call.name, call.input.get("calendarId"), call.input.get("pageToken"))
            default: tuple[ExactStatus, Any] = ("failed", None)
            status, response = self.answers.get((call.name, key[1], key[2]), default)
            results.append(ExactResult(call=call, status=status, response=response))
        return results

    def calls_to(self, tool: str) -> list[ToolCall]:
        return [call for batch in self.batches for call in batch if call.name == tool]


def _standard_script() -> Script:
    script = Script()
    script.answer(CALENDAR_LIST_CALENDARS, _json("list_calendars.json"))
    script.answer(CALENDAR_LIST_EVENTS, _json("list_events_empty.json"), calendar=HOLIDAYS)
    script.answer(CALENDAR_LIST_EVENTS, _json("list_events_page1.json"), calendar=PRINCIPAL)
    script.answer(
        CALENDAR_LIST_EVENTS,
        _json("list_events_page2.json"),
        calendar=PRINCIPAL,
        page="page-2-placeholder",
    )
    script.answer(CALENDAR_LIST_EVENTS, _json("list_events_empty.json"), calendar=JARVIS)
    return script


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def _service(
    conn: sqlite3.Connection, script: Script, exclude: tuple[str, ...] = ()
) -> tuple[DatesService, list[Event]]:
    published: list[Event] = []
    service = DatesService(
        conn,
        run_exact=script.run,
        publish=published.append,
        clock=lambda: NOW,
        exclude=exclude,
    )
    return service, published


async def _refresh(service: DatesService) -> None:
    outcome = await service.refresh()
    assert outcome.ok, outcome.reason


def _event_of(day: str, calendar: str = PRINCIPAL) -> dict[str, Any]:
    return {
        "id": "evt_written",
        "summary": "Escrito placeholder",
        "status": "confirmed",
        "start": {"dateTime": f"{day}T09:00:00-06:00"},
        "end": {"dateTime": f"{day}T09:30:00-06:00"},
    }


def _create_call(calendar: str | None = None) -> ToolCall:
    tool_input: dict[str, Any] = {"summary": "Escrito placeholder"}
    if calendar is not None:
        tool_input["calendarId"] = calendar
    return ToolCall(CALENDAR_CREATE_EVENT, tool_input)


def _delete_call(event_id: str, calendar: str | None) -> ToolCall:
    tool_input: dict[str, Any] = {"eventId": event_id}
    if calendar is not None:
        tool_input["calendarId"] = calendar
    return ToolCall(CALENDAR_DELETE_EVENT, tool_input)


def _panels(published: list[Event]) -> list[PanelEvent]:
    return [event for event in published if isinstance(event, PanelEvent)]


# ---- refresh: the two exact steps, the window and the exclusions ---------------


async def test_refresh_reads_the_calendars_in_two_exact_steps(conn: sqlite3.Connection) -> None:
    script = _standard_script()
    service, _ = _service(conn, script)

    await _refresh(service)

    assert [[call.name for call in batch] for batch in script.batches] == [
        [CALENDAR_LIST_CALENDARS],
        [CALENDAR_LIST_EVENTS, CALENDAR_LIST_EVENTS, CALENDAR_LIST_EVENTS],
        [CALENDAR_LIST_EVENTS],
    ]


async def test_list_events_gets_the_local_window_and_order(conn: sqlite3.Connection) -> None:
    script = _standard_script()
    service, _ = _service(conn, script)

    await _refresh(service)

    first = script.calls_to(CALENDAR_LIST_EVENTS)[0].input
    assert first["startTime"] == "2026-12-22T00:00:00"
    assert first["endTime"] == "2026-12-29T00:00:00"
    assert first["orderBy"] == "startTime"
    assert "pageToken" not in first


async def test_cache_holds_the_events_of_the_visible_calendars(conn: sqlite3.Connection) -> None:
    script = _standard_script()
    service, _ = _service(conn, script)

    await _refresh(service)
    panel = service.panel_data()

    assert set(panel) == {"updated_at", "timezone", "window", "calendars", "events"}
    assert panel["updated_at"] == NOW.isoformat()
    assert panel["timezone"] == "America/El_Salvador"
    assert panel["window"] == {
        "start": "2026-12-22T00:00:00-06:00",
        "end": "2026-12-29T00:00:00-06:00",
    }
    assert [(c["id"], c["primary"], c["error"]) for c in panel["calendars"]] == [
        (PRINCIPAL, True, None),
        (HOLIDAYS, False, None),
        (JARVIS, False, None),
    ]
    titles = [event["title"] for event in panel["events"]]
    assert "Dia completo placeholder" in titles
    assert "Reunion de placeholder" in titles
    assert "Evento con Z placeholder" in titles
    assert "Cancelado placeholder" not in titles
    assert "Sin inicio placeholder" not in titles


async def test_events_are_sorted_with_all_day_first_within_its_day(
    conn: sqlite3.Connection,
) -> None:
    script = _standard_script()
    service, _ = _service(conn, script)

    await _refresh(service)
    starts = [(event["start"], event["all_day"]) for event in service.panel_data()["events"]]

    assert starts == sorted(starts, key=lambda item: (item[0][:10], not item[1], item[0]))
    assert starts[0] == ("2026-12-23T10:00:00-06:00", False)


async def test_recurring_instance_and_meet_link_are_kept(conn: sqlite3.Connection) -> None:
    script = _standard_script()
    service, _ = _service(conn, script)

    await _refresh(service)
    events = {event["id"]: event for event in service.panel_data()["events"]}

    assert events["evt_timed_offset"]["meet_url"] == "https://meet.google.com/aaa-bbbb-ccc"
    assert events["master_20261224T160000Z"]["recurring_event_id"] == "master"
    assert events["evt_all_day"]["end"] == "2026-12-25"
    assert "description" not in events["evt_timed_offset"]


async def test_excluded_calendars_are_not_read_by_id_or_by_name(conn: sqlite3.Connection) -> None:
    script = _standard_script()
    service, _ = _service(conn, script, exclude=("Festivos en El Salvador", JARVIS))

    await _refresh(service)

    read = {call.input["calendarId"] for call in script.calls_to(CALENDAR_LIST_EVENTS)}
    assert read == {PRINCIPAL}
    assert [c["id"] for c in service.panel_data()["calendars"]] == [PRINCIPAL]


async def test_a_calendar_without_events_key_is_empty(conn: sqlite3.Connection) -> None:
    script = _standard_script()
    service, _ = _service(conn, script)

    await _refresh(service)

    assert all(event["calendar_id"] != HOLIDAYS for event in service.panel_data()["events"])


async def test_pagination_follows_the_token_up_to_three_pages(conn: sqlite3.Connection) -> None:
    script = Script()
    script.answer(
        CALENDAR_LIST_CALENDARS,
        {"calendars": [{"id": PRINCIPAL, "summary": PRINCIPAL, "timeZone": "America/El_Salvador"}]},
    )
    script.answer(
        CALENDAR_LIST_EVENTS,
        {"events": [_event_of("2026-12-23")], "nextPageToken": "t2"},
        calendar=PRINCIPAL,
    )
    script.answer(
        CALENDAR_LIST_EVENTS,
        {"events": [_event_of("2026-12-24")], "nextPageToken": "t3"},
        calendar=PRINCIPAL,
        page="t2",
    )
    script.answer(
        CALENDAR_LIST_EVENTS,
        {"events": [_event_of("2026-12-25")], "nextPageToken": "t4"},
        calendar=PRINCIPAL,
        page="t3",
    )
    script.answer(
        CALENDAR_LIST_EVENTS, {"events": [_event_of("2026-12-26")]}, calendar=PRINCIPAL, page="t4"
    )
    service, _ = _service(conn, script)

    await _refresh(service)

    pages = [call.input.get("pageToken") for call in script.calls_to(CALENDAR_LIST_EVENTS)]
    assert pages == [None, "t2", "t3"]
    assert len(service.panel_data()["events"]) == 3


async def test_a_failing_calendar_is_marked_and_the_others_are_shown(
    conn: sqlite3.Connection,
) -> None:
    script = _standard_script()
    script.answer(CALENDAR_LIST_EVENTS, None, calendar=JARVIS, status="failed")
    service, _ = _service(conn, script)

    await _refresh(service)
    panel = service.panel_data()

    by_id = {c["id"]: c for c in panel["calendars"]}
    assert by_id[JARVIS]["error"] == "read_failed"
    assert by_id[PRINCIPAL]["error"] is None
    assert any(event["calendar_id"] == PRINCIPAL for event in panel["events"])
    assert not any(event["calendar_id"] == JARVIS for event in panel["events"])


async def test_a_failing_list_of_calendars_keeps_the_cache(conn: sqlite3.Connection) -> None:
    script = _standard_script()
    service, _ = _service(conn, script)
    await _refresh(service)
    before = service.panel_data()
    script.answer(CALENDAR_LIST_CALENDARS, None, status="failed")

    outcome = await service.refresh()

    assert outcome.ok is False
    assert service.panel_data() == before


async def test_the_refresh_publishes_the_dates_panel(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, _standard_script())

    await _refresh(service)

    panel = _panels(published)[-1]
    assert panel.payload.panel == "dates"
    assert panel.payload.data == service.panel_data()


def test_an_empty_cache_reads_as_no_events(conn: sqlite3.Connection) -> None:
    service, _ = _service(conn, Script())

    panel = service.panel_data()

    assert panel["updated_at"] is None
    assert panel["calendars"] == []
    assert panel["events"] == []
    assert service.principal_id() is None


# ---- writes update the cache at once (D-071) ------------------------------------


async def test_create_inside_the_window_adds_the_event_and_publishes(
    conn: sqlite3.Connection,
) -> None:
    service, published = _service(conn, _standard_script())
    await _refresh(service)
    published.clear()

    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))

    events = service.panel_data()["events"]
    added = [event for event in events if event["id"] == "evt_written"]
    assert [event["calendar_id"] for event in added] == [JARVIS]
    assert len(_panels(published)) == 1


async def test_create_outside_the_window_leaves_the_cache(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, _standard_script())
    await _refresh(service)
    before = service.panel_data()
    published.clear()

    service.note_write(_create_call(JARVIS), _event_of("2027-01-10", JARVIS))

    assert service.panel_data() == before
    assert _panels(published) == []


async def test_delete_removes_the_event_and_publishes(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, _standard_script())
    await _refresh(service)
    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))
    published.clear()

    service.note_write(
        _delete_call("evt_written", JARVIS), {"id": "evt_written", "status": "cancelled"}
    )

    assert not any(e["id"] == "evt_written" for e in service.panel_data()["events"])
    assert len(_panels(published)) == 1


async def test_create_then_undo_adds_then_removes(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, _standard_script())
    await _refresh(service)
    base = len(service.panel_data()["events"])

    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))
    assert len(service.panel_data()["events"]) == base + 1
    service.note_write(
        _delete_call("evt_written", JARVIS), {"id": "evt_written", "status": "cancelled"}
    )

    assert len(service.panel_data()["events"]) == base
    assert len(_panels(published)) >= 3  # refresh, add, remove


async def test_delete_with_the_same_event_id_on_another_calendar_keeps_it(
    conn: sqlite3.Connection,
) -> None:
    service, _ = _service(conn, _standard_script())
    await _refresh(service)
    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))

    service.note_write(
        _delete_call("evt_written", PRINCIPAL), {"id": "evt_written", "status": "cancelled"}
    )

    assert any(e["id"] == "evt_written" for e in service.panel_data()["events"])


async def test_primary_and_the_resolved_id_are_the_same_calendar(
    conn: sqlite3.Connection,
) -> None:
    service, _ = _service(conn, _standard_script())
    await _refresh(service)
    created = _event_of("2026-12-27", PRINCIPAL) | {"organizer": {"email": PRINCIPAL, "self": True}}
    service.note_write(_create_call(None), created)
    assert service.principal_id() == PRINCIPAL

    service.note_write(
        _delete_call("evt_written", "primary"), {"id": "evt_written", "status": "cancelled"}
    )

    assert not any(e["id"] == "evt_written" for e in service.panel_data()["events"])


async def test_write_to_an_excluded_calendar_is_ignored(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, _standard_script(), exclude=(JARVIS,))
    await _refresh(service)
    before = service.panel_data()
    published.clear()

    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))

    assert service.panel_data() == before
    assert _panels(published) == []


def test_write_without_a_cache_changes_nothing(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, Script())

    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))

    assert service.panel_data()["events"] == []
    assert published == []


async def test_a_write_response_that_is_not_an_event_is_ignored(conn: sqlite3.Connection) -> None:
    service, _ = _service(conn, _standard_script())
    await _refresh(service)
    before = service.panel_data()

    service.note_write(_create_call(JARVIS), {"error": "boom"})
    service.note_write(ToolCall("mcp__claude_ai_Gmail__trash_message", {}), {})

    assert service.panel_data() == before


# ---- edits replace the event at once (D-068, D-071) ----------------------------


def _update_call(calendar: str | None, **changes: Any) -> ToolCall:
    tool_input: dict[str, Any] = {"eventId": "evt_written", **changes}
    if calendar is not None:
        tool_input["calendarId"] = calendar
    return ToolCall(CALENDAR_UPDATE_EVENT, tool_input)


async def test_edit_replaces_the_event_in_the_cache_and_publishes(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, _standard_script())
    await _refresh(service)
    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))
    published.clear()
    edited = _event_of("2026-12-28", JARVIS) | {"summary": "Renamed placeholder"}

    service.note_write(_update_call(JARVIS, summary="Renamed placeholder"), edited)

    [event] = [e for e in service.panel_data()["events"] if e["id"] == "evt_written"]
    assert event["title"] == "Renamed placeholder"
    assert event["start"].startswith("2026-12-28")
    assert len(_panels(published)) == 1


async def test_edit_that_moves_the_event_out_of_the_window_removes_it(
    conn: sqlite3.Connection,
) -> None:
    service, _ = _service(conn, _standard_script())
    await _refresh(service)
    service.note_write(_create_call(JARVIS), _event_of("2026-12-27", JARVIS))

    service.note_write(_update_call(JARVIS), _event_of("2027-01-10", JARVIS))

    assert not any(e["id"] == "evt_written" for e in service.panel_data()["events"])


async def test_edit_of_an_event_not_yet_cached_adds_it_when_it_is_inside_the_window(
    conn: sqlite3.Connection,
) -> None:
    service, _ = _service(conn, _standard_script())
    await _refresh(service)

    service.note_write(_update_call(JARVIS), _event_of("2026-12-27", JARVIS))

    assert any(e["id"] == "evt_written" for e in service.panel_data()["events"])


def test_edit_without_a_cache_changes_nothing(conn: sqlite3.Connection) -> None:
    service, published = _service(conn, _standard_script())

    service.note_write(_update_call(JARVIS), _event_of("2026-12-27", JARVIS))

    assert service.panel_data()["events"] == []
    assert published == []


async def test_a_principal_learned_from_an_answer_completes_a_snapshot_that_lacks_it(
    conn: sqlite3.Connection,
) -> None:
    service, _ = _service(conn, _standard_script())
    await _refresh(service)
    # A Refresh that did not name the principal, and a create on the principal's own calendar.
    entry = CacheRepository(conn).get("dates")
    assert entry is not None
    stored = json.loads(entry.value_json)
    stored["principal_id"] = None
    CacheRepository(conn).put("dates", json.dumps(stored))
    service.note_write(_create_call(PRINCIPAL), _event_of("2026-12-27", PRINCIPAL))
    assert any(e["id"] == "evt_written" for e in service.panel_data()["events"])

    # An answer to a call on "primary" names the calendar; the delete on "primary" then removes it.
    service.learn_principal(
        ToolCall(CALENDAR_GET_EVENT, {"eventId": "evt_other"}),
        {"id": "evt_other", "organizer": {"email": PRINCIPAL, "self": True}},
    )
    service.note_write(
        _delete_call("evt_written", "primary"), {"id": "evt_written", "status": "cancelled"}
    )

    assert service.principal_id() == PRINCIPAL
    assert not any(e["id"] == "evt_written" for e in service.panel_data()["events"])
