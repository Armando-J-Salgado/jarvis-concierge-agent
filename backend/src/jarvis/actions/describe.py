"""Names in the action descriptions (F-03): "Created project Review Smoke", not a generic phrase.

A name comes from data the backend already holds: the call it executes or proposes, or the TO-DO
cache. Never from the model's text. A name is cut to ``MAX_NAME_LENGTH`` characters and goes only
into the description; it is never logged (D-050). When there is no usable name, the caller keeps
the generic description of the tool (``registry.DESCRIPTIONS``).
"""

from collections.abc import Mapping
from datetime import datetime

from jarvis.config.schemas import NotionSources
from jarvis.todos.parse import NAME_PROPERTY
from jarvis.tools.model import ToolCall
from jarvis.tools.names import CALENDAR_UPDATE_EVENT, NOTION_CREATE_PAGES

MAX_NAME_LENGTH = 80
ELLIPSIS = "…"
STATUS_WORDS: Mapping[str, str] = {
    "pending": "pending",
    "in_progress": "in progress",
    "finished": "finished",
}


def clip_name(name: str) -> str | None:
    """The name with its spaces collapsed and cut to ``MAX_NAME_LENGTH``; None if it is blank."""
    cleaned = " ".join(name.split())
    if not cleaned:
        return None
    if len(cleaned) <= MAX_NAME_LENGTH:
        return cleaned
    return cleaned[: MAX_NAME_LENGTH - len(ELLIPSIS)].rstrip() + ELLIPSIS


def named(template: str, name: str | None) -> str | None:
    """``template`` with ``{name}`` replaced by the cut name, or None when there is no name."""
    if name is None:
        return None
    clipped = clip_name(name)
    if clipped is None:
        return None
    return template.format(name=clipped)


def describe_todo_status(name: str | None, status: str) -> str | None:
    """ "Marked <name> as <status>" for a TO-DO change, from the cached name."""
    if name is None or status not in STATUS_WORDS:
        return None
    return named("Marked {name} as " + STATUS_WORDS[status], name)


def describe_notion_write(call: ToolCall, sources: NotionSources) -> str | None:
    """A description for a chat order's page creation in one of the two bases, with the page's
    name. Any other call, or a call without a usable name, gives None (generic description)."""
    if call.name != NOTION_CREATE_PAGES:
        return None
    parent = call.input.get("parent")
    pages = call.input.get("pages")
    if not isinstance(parent, Mapping) or not isinstance(pages, list) or len(pages) != 1:
        return None
    page = pages[0]
    properties = page.get("properties") if isinstance(page, Mapping) else None
    if not isinstance(properties, Mapping):
        return None
    raw_name = properties.get(NAME_PROPERTY)
    if not isinstance(raw_name, str):
        return None
    data_source = parent.get("data_source_id")
    if sources.todos is not None and data_source == sources.todos.data_source_id:
        return named("Added TO-DO {name}", raw_name)
    if sources.projects is not None and data_source == sources.projects.data_source_id:
        return named("Created project {name}", raw_name)
    return None


def describe_calendar_update(call: ToolCall, previous_title: str | None) -> str | None:
    """ "Renamed X to Y" or "Moved X to 11:00" for an edit (D-068), from the title the event had
    before (its photo) and the new values of the call. The description text is never named. An
    edit of other fields, an all-day move, or an unknown title gives None (generic description)."""
    if call.name != CALENDAR_UPDATE_EVENT or previous_title is None:
        return None
    title = clip_name(previous_title)
    if title is None:
        return None
    new_title = call.input.get("summary")
    if isinstance(new_title, str):
        renamed = clip_name(new_title)
        return None if renamed is None else f"Renamed {title} to {renamed}"
    start = call.input.get("startTime")
    if not isinstance(start, str) or "T" not in start:
        return None
    try:
        moment = datetime.fromisoformat(start)
    except ValueError:
        return None
    return f"Moved {title} to {moment.strftime('%H:%M')}"
