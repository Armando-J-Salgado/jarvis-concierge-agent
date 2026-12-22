"""EventPhotos: the photos of calendar events for edits and their undo (D-068).

A photo is saved from the answer of ``get_event``, ``create_event`` or ``update_event`` (the hook
``PostToolUse`` of ``on_executed``, after the action is recorded) and is keyed by (canonical
calendar, event id). An edit reads the photo before the write; when there is none saved, the
Dates cache entry of the event is the fallback. Nothing here raises into a write: a failed save
is logged with its exception name only (D-050).
"""

import logging
import sqlite3
from typing import Any

from jarvis.dates.service import DATES_LOGGER, DatesService
from jarvis.store.repositories import CalendarSnapshotsRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.names import CALENDAR_CREATE_EVENT, CALENDAR_GET_EVENT, CALENDAR_UPDATE_EVENT
from jarvis.tools.photos import (
    EventPhoto,
    photo_from_event,
    photo_from_json,
    photo_from_response,
    photo_to_json,
)
from jarvis.tools.responses import (
    CALENDAR_PRIMARY,
    calendar_event_id,
    calendar_written_to,
    canonical_calendar_id,
)

PHOTO_TOOLS = frozenset({CALENDAR_GET_EVENT, CALENDAR_CREATE_EVENT, CALENDAR_UPDATE_EVENT})


def _aimed_at_primary(calendar_id: str | None) -> bool:
    return calendar_id is None or calendar_id == CALENDAR_PRIMARY


class EventPhotos:
    def __init__(self, conn: sqlite3.Connection, dates: DatesService) -> None:
        self._photos = CalendarSnapshotsRepository(conn)
        self._dates = dates
        self._logger = logging.getLogger(DATES_LOGGER)

    def lookup(self, calendar_id: str | None, event_id: str) -> EventPhoto | None:
        """The photo of an event, or None. A saved photo wins over the cache. Never raises.

        A call aimed at "primary" looks under the canonical id, and also under "primary" itself: a
        photo saved before the principal was known is stored under "primary" (D-072).
        """
        try:
            principal = self._dates.principal_id()
            key = canonical_calendar_id(calendar_id, principal)
            saved = self._photos.get(key, event_id)
            if saved is None and key != CALENDAR_PRIMARY and _aimed_at_primary(calendar_id):
                saved = self._photos.get(CALENDAR_PRIMARY, event_id)
            if saved is not None:
                try:
                    return photo_from_json(saved)
                except ValueError:
                    self._logger.error(
                        "saved event photo is damaged", extra={"event": "dates", "reason": "photo"}
                    )
            cached = self._dates.cached_event(key, event_id)
            return None if cached is None else photo_from_event(cached)
        except Exception as exc:
            self._logger.error(
                "could not read an event photo",
                extra={"event": "dates", "reason": type(exc).__name__},
            )
            return None

    def note(self, call: ToolCall, response: Any) -> None:
        """Save the photo of the event an answer describes, for a photo tool. Never raises."""
        if call.name not in PHOTO_TOOLS:
            return
        try:
            event_id = calendar_event_id(response)
            photo = photo_from_response(response, self._dates.zone())
            if event_id is None or photo is None:
                return
            written = calendar_written_to(call.input, response)
            key = canonical_calendar_id(written, self._dates.principal_id())
            self._photos.put(key, event_id, photo_to_json(photo))
        except Exception as exc:
            self._logger.error(
                "could not save an event photo",
                extra={"event": "dates", "reason": type(exc).__name__},
            )
