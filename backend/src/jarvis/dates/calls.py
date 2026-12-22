"""The exact calls of the Dates Refresh (plan phase 3, § 5 step 2, D-055, D-067).

Each function returns the ``ToolCall`` the backend dictates. ``list_events`` gets its window as
local wall times with no offset and no ``Z``, the form the connector's schema asks for.
"""

from datetime import datetime
from typing import Any

from jarvis.tools.model import ToolCall
from jarvis.tools.names import CALENDAR_LIST_CALENDARS, CALENDAR_LIST_EVENTS

EVENTS_ORDER = "startTime"


def list_calendars_call() -> ToolCall:
    return ToolCall(CALENDAR_LIST_CALENDARS, {})


def list_events_call(
    calendar_id: str, start: datetime, end: datetime, page_token: str | None
) -> ToolCall:
    """One page of a calendar's events in the window. The next page repeats the same arguments
    and adds ``pageToken``."""
    tool_input: dict[str, Any] = {
        "calendarId": calendar_id,
        "startTime": _wall_time(start),
        "endTime": _wall_time(end),
        "orderBy": EVENTS_ORDER,
    }
    if page_token is not None:
        tool_input["pageToken"] = page_token
    return ToolCall(CALENDAR_LIST_EVENTS, tool_input)


def _wall_time(value: datetime) -> str:
    """The wall time in the value's zone, without offset (``AAAA-MM-DDTHH:MM:SS``)."""
    return value.replace(tzinfo=None).isoformat()
