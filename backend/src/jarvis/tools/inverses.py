"""Inverse calls for undo (D-049). An inverse is built from the input and the response.

They return None when the inverse cannot be built, and then the action is recorded as
not undoable. They never guess: a response without the id means no inverse.
"""

from collections.abc import Callable, Mapping
from typing import Any

from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    CALENDAR_DELETE_EVENT,
    GMAIL_UPDATE_MESSAGE_LABELS,
    NOTION_DELETE_PAGES,
    NOTION_RESTORE_PAGES,
)
from jarvis.tools.responses import (
    calendar_event_id,
    calendar_written_to,
    notion_created_ids,
    notion_deleted_ids,
)
from jarvis.tools.targets import TargetError, normalize_notion_id

Inverse = Callable[[Mapping[str, Any], Any], ToolCall | None]


def copy_inverse(name: str, fields: Mapping[str, str]) -> Inverse:
    """Build a call to ``name`` copying each input field (renamed per ``fields``).

    ``fields`` maps the input key to the key of the inverse call. If any input field is
    missing, there is no inverse.
    """

    def inverse(input: Mapping[str, Any], response: Any) -> ToolCall | None:
        if any(source not in input for source in fields):
            return None
        return ToolCall(name, {target: input[source] for source, target in fields.items()})

    return inverse


def swap_label_lists_inverse(input: Mapping[str, Any], response: Any) -> ToolCall | None:
    """Inverse of ``update_message_labels``: add and remove swap places."""
    if "messageId" not in input:
        return None
    args: dict[str, Any] = {"messageId": input["messageId"]}
    if "addLabelIds" in input:
        args["removeLabelIds"] = input["addLabelIds"]
    if "removeLabelIds" in input:
        args["addLabelIds"] = input["removeLabelIds"]
    if len(args) == 1:
        return None
    return ToolCall(GMAIL_UPDATE_MESSAGE_LABELS, args)


def calendar_create_event_inverse(input: Mapping[str, Any], response: Any) -> ToolCall | None:
    """Inverse of ``create_event``: delete the event the response names (D-049). The calendar is
    the one the event landed in (D-072): the organizer's id, else the call's, else "primary"."""
    event_id = calendar_event_id(response)
    if event_id is None:
        return None
    requested = input.get("calendarId")
    if requested is not None and not isinstance(requested, str):
        return None
    calendar = calendar_written_to(input, response)
    return ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": calendar, "eventId": event_id})


def notion_create_inverse(input: Mapping[str, Any], response: Any) -> ToolCall | None:
    """Inverse of ``notion-create-pages``: delete the pages the response names."""
    ids = notion_created_ids(response)
    if not ids:
        return None
    return ToolCall(NOTION_DELETE_PAGES, {"page_ids": ids, "user_confirmed": True})


def notion_delete_inverse(input: Mapping[str, Any], response: Any) -> ToolCall | None:
    """Inverse of ``notion-delete-pages``: restore the pages the confirmed response names.

    The ids come from the response (what Notion moved to the Trash, D-049), and every one of them
    must be a page the call asked for. Otherwise there is no inverse and the action is not undoable.
    """
    deleted = notion_deleted_ids(response)
    if deleted is None:
        return None
    asked = _requested_ids(input.get("page_ids"))
    if asked is None or not set(deleted) <= asked:
        return None
    return ToolCall(NOTION_RESTORE_PAGES, {"page_ids": deleted})


def _requested_ids(value: Any) -> set[str] | None:
    if not isinstance(value, list):
        return None
    ids: set[str] = set()
    for item in value:
        try:
            ids.add(normalize_notion_id(item))
        except TargetError:
            return None
    return ids
