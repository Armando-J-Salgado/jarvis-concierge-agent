"""The model of Dates: the zone and the window (D-067), and the cached snapshot.

Pure helpers: the clock and the calendars are arguments. The snapshot is what the cache keeps:
when it was read, the zone, the window, the calendars that were read (with their error, if any)
and the normalized events, already sorted. ``principal_id`` is internal: the id of the user's own
calendar, used to compare "primary" with it (D-072). It is not part of the API contract.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from jarvis.tools.responses import CalendarEvent

DEFAULT_ZONE_NAME = "America/El_Salvador"
# Used when the principal calendar gives no zone, or when the machine has no time zone database
# (Windows without the tzdata package). El Salvador has been UTC-6 all year since 2017.
_FALLBACK_ZONE = timezone(timedelta(hours=-6))
WINDOW_DAYS = 7  # D-067: today and the six days after it.


@dataclass(frozen=True)
class Window:
    """From the start of today to the start of the day after the window (``end`` exclusive)."""

    start: datetime
    end: datetime


@dataclass(frozen=True)
class CalendarState:
    """A calendar read (or failed) in the last Refresh. ``error`` is a fixed code, or None."""

    id: str
    name: str
    primary: bool
    error: str | None


@dataclass(frozen=True)
class Snapshot:
    refreshed_at: str
    timezone: str
    principal_id: str | None
    window_start: str
    window_end: str
    calendars: tuple[CalendarState, ...]
    events: tuple[CalendarEvent, ...]


def zone_for(name: str | None) -> tuple[str, tzinfo]:
    """The zone name and its tzinfo. An unknown name, or none, gives the default zone."""
    if name is not None:
        try:
            return name, ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return DEFAULT_ZONE_NAME, _FALLBACK_ZONE


def window_for(now: datetime, zone: tzinfo) -> Window:
    """D-067: from midnight today to midnight seven days later, in ``zone``."""
    today = now.astimezone(zone).date()
    return Window(_midnight(today, zone), _midnight(today + timedelta(days=WINDOW_DAYS), zone))


def overlaps(event: CalendarEvent, window: Window, zone: tzinfo) -> bool:
    """True if the event is at least partly inside the window."""
    return (
        _moment(event.start, event.all_day, zone) < window.end
        and _moment(event.end, event.all_day, zone) > window.start
    )


def sort_events(events: Sequence[CalendarEvent]) -> tuple[CalendarEvent, ...]:
    """By day; all-day events first within their day, then by start (D-067)."""
    return tuple(
        sorted(
            events,
            key=lambda event: (event.start[:10], not event.all_day, event.start, event.id),
        )
    )


def snapshot_to_json(snapshot: Snapshot) -> str:
    value: dict[str, Any] = {
        "refreshed_at": snapshot.refreshed_at,
        "timezone": snapshot.timezone,
        "principal_id": snapshot.principal_id,
        "window": {"start": snapshot.window_start, "end": snapshot.window_end},
        "calendars": [asdict(calendar) for calendar in snapshot.calendars],
        "events": [asdict(event) for event in snapshot.events],
    }
    return json.dumps(value, ensure_ascii=False)


def snapshot_from_json(text: str) -> Snapshot:
    """Inverse of ``snapshot_to_json``. Raises ``ValueError``, ``KeyError`` or ``TypeError`` on a
    damaged entry."""
    data = json.loads(text)
    if not isinstance(data, Mapping):
        raise ValueError("the snapshot is not an object")
    window = data["window"]
    principal = data["principal_id"]
    return Snapshot(
        refreshed_at=str(data["refreshed_at"]),
        timezone=str(data["timezone"]),
        principal_id=principal if isinstance(principal, str) else None,
        window_start=str(window["start"]),
        window_end=str(window["end"]),
        calendars=tuple(CalendarState(**raw) for raw in data["calendars"]),
        events=tuple(CalendarEvent(**raw) for raw in data["events"]),
    )


def window_json(window: Window) -> dict[str, str]:
    return {"start": window.start.isoformat(), "end": window.end.isoformat()}


def _midnight(day: date, zone: tzinfo) -> datetime:
    return datetime.combine(day, time(0), tzinfo=zone)


def _moment(text: str, all_day: bool, zone: tzinfo) -> datetime:
    if all_day:
        return _midnight(date.fromisoformat(text), zone)
    return datetime.fromisoformat(text)
