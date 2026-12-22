"""DatesService: Refresh of the calendars, the cache of Dates and its panel (phase 3, § 5).

The Refresh is an exact batch in two steps (D-055): ``list_calendars`` first, then one
``list_events`` per visible calendar, following ``nextPageToken`` for at most three pages. A
calendar that fails keeps its error and no events; the others are still shown. A failed
``list_calendars`` leaves the cache as it was.

A write of the calendar updates the cache at once from the answer of the write (D-071): a create
adds its event when it falls inside the window, an edit replaces it (and may move it out), and a
delete removes it. Nothing here logs titles, descriptions or emails (D-050): counts and codes only.
"""

import json
import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, tzinfo
from typing import Any

from jarvis.actions.registry import is_connector_error
from jarvis.brain.base import ExactResult
from jarvis.dates.calls import list_calendars_call, list_events_call
from jarvis.dates.model import (
    CalendarState,
    Snapshot,
    Window,
    overlaps,
    snapshot_from_json,
    snapshot_to_json,
    sort_events,
    window_for,
    window_json,
    zone_for,
)
from jarvis.events.schema import Clock, Event, PanelEvent, PanelPayload
from jarvis.store.repositories import CacheRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    CALENDAR_PREFIX,
    CALENDAR_UPDATE_EVENT,
)
from jarvis.tools.responses import (
    CalendarEntry,
    CalendarEvent,
    CalendarPage,
    calendar_event,
    calendar_events,
    calendar_list,
    calendar_written_to,
    canonical_calendar_id,
    learned_principal,
)

DATES_LOGGER = "jarvis.dates"
DATES_KEY = "dates"
# The id of the user's own calendar, learned from an answer to a call aimed at primary (D-072).
LEARNED_PRINCIPAL_KEY = "dates.principal"
PANEL_NAME = "dates"
MAX_PAGES = 3
READ_FAILED = "read_failed"
UNREADABLE = "unreadable"
CANCELLED = "cancelled"

ExactRunner = Callable[[Sequence[ToolCall]], Awaitable[list[ExactResult]]]


@dataclass(frozen=True)
class RefreshOutcome:
    ok: bool
    reason: str


@dataclass
class _Reading:
    """What one calendar gave in this Refresh. ``error`` set means no events are kept."""

    entry: CalendarEntry
    events: list[CalendarEvent] = field(default_factory=list)
    error: str | None = None
    discarded: int = 0


class DatesService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        run_exact: ExactRunner,
        publish: Callable[[Event], object],
        clock: Clock,
        exclude: Sequence[str] = (),
    ) -> None:
        """``exclude`` holds calendar ids or exact names that Dates does not read (D-065)."""
        self._exact = run_exact
        self._publish = publish
        self._clock = clock
        self._exclude = frozenset(exclude)
        self._cache = CacheRepository(conn)
        self._logger = logging.getLogger(DATES_LOGGER)

    # ---- reads -------------------------------------------------------------

    def panel_data(self) -> dict[str, Any]:
        """The contract of ``GET /dates`` and of the ``dates`` panel."""
        snapshot = self._load()
        if snapshot is None:
            zone_name, zone = zone_for(None)
            return {
                "updated_at": None,
                "timezone": zone_name,
                "window": window_json(window_for(self._clock(), zone)),
                "calendars": [],
                "events": [],
            }
        return {
            "updated_at": snapshot.refreshed_at,
            "timezone": snapshot.timezone,
            "window": {"start": snapshot.window_start, "end": snapshot.window_end},
            "calendars": [_calendar_json(calendar) for calendar in snapshot.calendars],
            "events": [asdict(event) for event in snapshot.events],
        }

    def principal_id(self) -> str | None:
        """The id of the user's own calendar: as the last Refresh saw it, else as an answer to a
        call aimed at "primary" named it (D-072). None until one of them is known."""
        snapshot = self._load()
        if snapshot is not None:
            return snapshot.principal_id
        return self._learned_principal()

    def learn_principal(self, call: ToolCall, response: Any) -> None:
        """Learn the id of the user's own calendar from the organizer of an answer to a calendar
        call aimed at "primary", so that "primary" and that id are the same calendar before any
        Refresh (D-072). Never raises; the id is never logged (D-050)."""
        try:
            if not call.name.startswith(CALENDAR_PREFIX):
                return
            email = learned_principal(call.input, response)
            if email is None or email == self._learned_principal():
                return
            self._cache.put(LEARNED_PRINCIPAL_KEY, json.dumps(email))
            self._logger.info(
                "calendar of the user learned", extra={"event": "dates", "reason": "principal"}
            )
        except Exception as exc:
            self._logger.error(
                "could not learn the calendar of the user",
                extra={"event": "dates", "reason": type(exc).__name__},
            )

    def zone(self) -> tzinfo:
        """The zone of the principal calendar (D-073), or the default one before any Refresh."""
        snapshot = self._load()
        return zone_for(snapshot.timezone if snapshot is not None else None)[1]

    def cached_event(self, calendar_id: str, event_id: str) -> CalendarEvent | None:
        """The cached event of a (calendar, event) pair, with the principal alias (D-072)."""
        snapshot = self._load()
        if snapshot is None:
            return None
        return next(
            (e for e in snapshot.events if _is_same_event(e, event_id, calendar_id, snapshot)),
            None,
        )

    # ---- Refresh (D-055, D-067) --------------------------------------------

    async def refresh(self) -> RefreshOutcome:
        outcome = await self._refresh()
        if outcome.ok:
            self._logger.info("dates refreshed", extra={"event": "dates", "reason": "ok"})
        else:
            self._logger.warning(
                "dates refresh failed", extra={"event": "dates", "reason": outcome.reason}
            )
        self._emit_panel()
        return outcome

    async def _refresh(self) -> RefreshOutcome:
        listing = (await self._exact([list_calendars_call()]))[0]
        if not _executed(listing):
            return RefreshOutcome(ok=False, reason="failed")
        entries = calendar_list(listing.response)
        if entries is None:
            return RefreshOutcome(ok=False, reason=UNREADABLE)

        principal = next((entry for entry in entries if entry.id == entry.name), None)
        zone_name, zone = zone_for(principal.time_zone if principal is not None else None)
        window = window_for(self._clock(), zone)
        visible = [entry for entry in entries if not self._excluded(entry)]
        readings = {entry.id: _Reading(entry) for entry in visible}
        await self._read_pages(visible, readings, window, zone)

        events = [event for reading in readings.values() for event in reading.events]
        snapshot = Snapshot(
            refreshed_at=self._clock().isoformat(),
            timezone=zone_name,
            principal_id=principal.id if principal is not None else None,
            window_start=window.start.isoformat(),
            window_end=window.end.isoformat(),
            calendars=tuple(
                CalendarState(
                    id=entry.id,
                    name=entry.name,
                    primary=principal is not None and entry.id == principal.id,
                    error=readings[entry.id].error,
                )
                for entry in visible
            ),
            events=sort_events(events),
        )
        self._save(snapshot)
        self._logger.info(
            "dates read",
            extra={
                "event": "dates",
                "reason": f"calendars={len(visible)} events={len(events)} "
                f"discarded={sum(r.discarded for r in readings.values())}",
            },
        )
        return RefreshOutcome(ok=True, reason="ok")

    async def _read_pages(
        self,
        calendars: Sequence[CalendarEntry],
        readings: dict[str, _Reading],
        window: Window,
        zone: tzinfo,
    ) -> None:
        """One exact batch per page round, with a call per calendar that still has pages."""
        tokens: dict[str, str] = {}
        pending = list(calendars)
        for _round in range(MAX_PAGES):
            if not pending:
                return
            calls = [
                list_events_call(entry.id, window.start, window.end, tokens.get(entry.id))
                for entry in pending
            ]
            results = await self._exact(calls)
            still: list[CalendarEntry] = []
            for entry, result in zip(pending, results, strict=True):
                reading = readings[entry.id]
                page = _page_of(result, entry, zone)
                if page is None:
                    reading.error = READ_FAILED
                    reading.events.clear()
                    continue
                reading.events.extend(page.events)
                reading.discarded += page.discarded
                if page.next_page_token is not None:
                    tokens[entry.id] = page.next_page_token
                    still.append(entry)
            pending = still

    def _excluded(self, entry: CalendarEntry) -> bool:
        return entry.id in self._exclude or entry.name in self._exclude

    # ---- writes update the cache at once (D-071) ---------------------------

    def note_write(self, call: ToolCall, response: Any) -> None:
        """After a calendar write: a create adds its event, an edit replaces it, a delete removes
        it. Never raises."""
        try:
            if call.name == CALENDAR_CREATE_EVENT:
                self._add_created(call, response)
            elif call.name == CALENDAR_UPDATE_EVENT:
                self._replace_edited(call, response)
            elif call.name == CALENDAR_DELETE_EVENT:
                self._remove_deleted(call, response)
        except Exception as exc:
            self._logger.error(
                "could not update dates after a write",
                extra={"event": "dates", "reason": type(exc).__name__},
            )

    def _add_created(self, call: ToolCall, response: Any) -> None:
        snapshot = self._load()
        if snapshot is None:
            return  # nothing cached yet: the next Refresh fills the panel
        zone = zone_for(snapshot.timezone)[1]
        written = calendar_written_to(call.input, response)
        calendar = _calendar_of(snapshot, written)
        if calendar is None:
            return
        event = calendar_event(
            response, calendar_id=calendar.id, calendar_name=calendar.name, zone=zone
        )
        if event is None:
            return
        window = Window(
            datetime.fromisoformat(snapshot.window_start),
            datetime.fromisoformat(snapshot.window_end),
        )
        if not overlaps(event, window, zone):
            return
        kept = [
            e for e in snapshot.events if not _is_same_event(e, event.id, calendar.id, snapshot)
        ]
        self._store_events(snapshot, [*kept, event])

    def _replace_edited(self, call: ToolCall, response: Any) -> None:
        """An edit replaces its event: the old entry goes, and the new one stays only while it is
        inside the window (an edit can move it out of the window)."""
        snapshot = self._load()
        if snapshot is None:
            return
        zone = zone_for(snapshot.timezone)[1]
        calendar = _calendar_of(snapshot, calendar_written_to(call.input, response))
        if calendar is None:
            return
        event = calendar_event(
            response, calendar_id=calendar.id, calendar_name=calendar.name, zone=zone
        )
        if event is None:
            return
        window = Window(
            datetime.fromisoformat(snapshot.window_start),
            datetime.fromisoformat(snapshot.window_end),
        )
        kept = [
            e for e in snapshot.events if not _is_same_event(e, event.id, calendar.id, snapshot)
        ]
        events = [*kept, event] if overlaps(event, window, zone) else kept
        updated = sort_events(events)
        if tuple(updated) != snapshot.events:
            self._store_events(snapshot, updated)

    def _remove_deleted(self, call: ToolCall, response: Any) -> None:
        snapshot = self._load()
        if snapshot is None or not isinstance(response, Mapping):
            return
        if response.get("status") != CANCELLED:
            return
        event_id = call.input.get("eventId")
        requested = call.input.get("calendarId")
        if not isinstance(event_id, str) or not (requested is None or isinstance(requested, str)):
            return
        wanted = canonical_calendar_id(requested, snapshot.principal_id)
        kept = [
            e
            for e in snapshot.events
            if not (
                e.id == event_id
                and canonical_calendar_id(e.calendar_id, snapshot.principal_id) == wanted
            )
        ]
        if len(kept) != len(snapshot.events):
            self._store_events(snapshot, kept)

    def _store_events(self, snapshot: Snapshot, events: Sequence[CalendarEvent]) -> None:
        self._save(replace(snapshot, events=sort_events(events)))
        self._emit_panel()

    # ---- storage and publishing --------------------------------------------

    def _load(self) -> Snapshot | None:
        entry = self._cache.get(DATES_KEY)
        if entry is None:
            return None
        try:
            snapshot = snapshot_from_json(entry.value_json)
        except (ValueError, KeyError, TypeError):
            self._logger.error(
                "dates cache is damaged", extra={"event": "dates", "reason": "cache"}
            )
            return None
        if snapshot.principal_id is None and (learned := self._learned_principal()) is not None:
            # A Refresh that did not name the principal still gets the one a write taught.
            return replace(snapshot, principal_id=learned)
        return snapshot

    def _learned_principal(self) -> str | None:
        entry = self._cache.get(LEARNED_PRINCIPAL_KEY)
        if entry is None:
            return None
        try:
            value = json.loads(entry.value_json)
        except ValueError:
            return None
        return value if isinstance(value, str) and value else None

    def _save(self, snapshot: Snapshot) -> None:
        self._cache.put(DATES_KEY, snapshot_to_json(snapshot))

    def _emit_panel(self) -> None:
        event = PanelEvent(
            command_id=None,
            ts=self._clock(),
            payload=PanelPayload(panel=PANEL_NAME, data=self.panel_data()),
        )
        try:
            self._publish(event)
        except Exception as exc:
            self._logger.error(
                "could not publish the dates panel",
                extra={"event": "dates", "reason": type(exc).__name__},
            )


# ---- module helpers ---------------------------------------------------------


def _executed(result: ExactResult) -> bool:
    return result.status == "executed" and not is_connector_error(result.response)


def _page_of(result: ExactResult, entry: CalendarEntry, zone: tzinfo) -> CalendarPage | None:
    if not _executed(result):
        return None
    return calendar_events(
        result.response, calendar_id=entry.id, calendar_name=entry.name, zone=zone
    )


def _calendar_of(snapshot: Snapshot, written: str) -> CalendarState | None:
    wanted = canonical_calendar_id(written, snapshot.principal_id)
    return next(
        (
            calendar
            for calendar in snapshot.calendars
            if canonical_calendar_id(calendar.id, snapshot.principal_id) == wanted
        ),
        None,
    )


def _is_same_event(
    event: CalendarEvent, event_id: str, calendar_id: str, snapshot: Snapshot
) -> bool:
    return event.id == event_id and (
        canonical_calendar_id(event.calendar_id, snapshot.principal_id)
        == canonical_calendar_id(calendar_id, snapshot.principal_id)
    )


def _calendar_json(calendar: CalendarState) -> dict[str, Any]:
    return {
        "id": calendar.id,
        "name": calendar.name,
        "primary": calendar.primary,
        "error": calendar.error,
    }
