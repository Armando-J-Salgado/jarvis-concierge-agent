"""Photos of calendar events (D-068): the editable fields of an event, as they were.

A photo is what an edit needs to be undone exactly. It keeps only the editable fields, normalized
the way Dates normalizes them (times in the principal's zone, all-day as dates with the exclusive
end), so a photo from an answer (UTC) and one from the cache (offset) compare equal. It never
keeps attendees, organizer, links or the rest of the answer (NFR: security).

``series`` marks a recurring master: an edit never touches a master (only an instance).
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import tzinfo
from typing import Any

from jarvis.tools.responses import CalendarEvent, calendar_event

EDITABLE_FIELDS = ("summary", "startTime", "endTime", "allDay", "location", "description")
TIME_FIELDS = frozenset({"startTime", "endTime", "allDay"})
_PLACEHOLDER_CALENDAR = "-"


@dataclass(frozen=True)
class EventPhoto:
    """The editable fields of an event. A field missing from ``fields`` is unknown (not empty)."""

    fields: Mapping[str, Any] = field(default_factory=dict)
    series: bool = False

    def has_all(self, names: frozenset[str] | set[str]) -> bool:
        return all(name in self.fields for name in names)


def photo_from_response(response: Any, zone: tzinfo) -> EventPhoto | None:
    """The photo of a ``get_event``, ``create_event`` or ``update_event`` answer, or None when the
    answer is unreadable or cancelled."""
    if not isinstance(response, Mapping):
        return None
    event = calendar_event(
        response, calendar_id=_PLACEHOLDER_CALENDAR, calendar_name=_PLACEHOLDER_CALENDAR, zone=zone
    )
    if event is None:
        return None
    fields = _fields_of(event)
    if "description" in response:
        description = response["description"]
        if description is None or isinstance(description, str):
            fields["description"] = description
    return EventPhoto(fields=fields, series="recurrence" in response)


def photo_from_event(event: CalendarEvent) -> EventPhoto:
    """The photo of an event of the Dates cache. The cache keeps no description, so it has none."""
    return EventPhoto(fields=_fields_of(event), series=False)


def photo_to_json(photo: EventPhoto) -> str:
    value = {"fields": dict(photo.fields), "series": photo.series}
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def photo_from_json(text: str) -> EventPhoto:
    """Inverse of ``photo_to_json``. Raises ``ValueError`` on a damaged text."""
    data = json.loads(text)
    if not isinstance(data, Mapping):
        raise ValueError("the photo is not an object")
    fields = data.get("fields")
    series = data.get("series", False)
    if not isinstance(fields, Mapping) or not isinstance(series, bool):
        raise ValueError("the photo is malformed")
    if not set(fields) <= set(EDITABLE_FIELDS):
        raise ValueError("the photo has a field that is not editable")
    return EventPhoto(fields=dict(fields), series=series)


def _fields_of(event: CalendarEvent) -> dict[str, Any]:
    return {
        "summary": event.title,
        "startTime": event.start,
        "endTime": event.end,
        "allDay": event.all_day,
        "location": event.location,
    }


# The photo of (calendar id as the call named it, or None; event id), or None when none is known.
# The lookup canonicalizes the calendar itself (D-072). It never raises.
EventPhotoLookup = Callable[[str | None, str], EventPhoto | None]
