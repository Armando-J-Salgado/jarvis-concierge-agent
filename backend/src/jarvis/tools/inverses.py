"""Inverse calls for undo (D-049). An inverse is built from the input and the response.

They return None when the inverse cannot be built, and then the action is recorded as
not undoable. They never guess: a response without the id means no inverse.
"""

from collections.abc import Callable, Mapping
from typing import Any

from jarvis.tools.guards import UPDATE_EDITABLE_FIELDS
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    CALENDAR_DELETE_EVENT,
    CALENDAR_UPDATE_EVENT,
    GMAIL_UNTRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
    NOTION_DELETE_PAGES,
    NOTION_RESTORE_PAGES,
)
from jarvis.tools.photos import TIME_FIELDS, EventPhoto
from jarvis.tools.responses import (
    CALENDAR_PRIMARY,
    calendar_event_id,
    notion_created_ids,
    notion_deleted_ids,
)
from jarvis.tools.targets import TargetError, normalize_notion_id

# An inverse is one call, a batch of calls that undo runs together (D-055), or None (not undoable).
Inverse = Callable[[Mapping[str, Any], Any], ToolCall | tuple[ToolCall, ...] | None]
# An inverse that needs the labels a Gmail message had before the write, read in the open mail pass
# (D-085). None means the pass did not observe the message, so nothing is guessed.
PassInverse = Callable[
    [Mapping[str, Any], tuple[str, ...] | None], ToolCall | tuple[ToolCall, ...] | None
]
# Text fields that an empty value clears on the connector (D-068 inverse of an edit).
_TEXT_FIELDS_TO_CLEAR = frozenset({"location", "description"})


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


INBOX_LABEL = "INBOX"


def mail_trash_inverse(
    input: Mapping[str, Any], labels_before: tuple[str, ...] | None
) -> ToolCall | tuple[ToolCall, ...] | None:
    """Inverse of ``trash_message`` (D-085). Gmail's ``untrash_message`` does not bring the message
    back to the inbox, so when the photo had ``INBOX`` the inverse also puts it back, in the same
    batch: ``untrash_message`` and then ``update_message_labels`` with ``addLabelIds: ["INBOX"]``.
    Without ``INBOX`` in the photo only the untrash runs. Without a photo (the pass did not read the
    message) the trash is not undoable."""
    message_id = input.get("messageId")
    if not isinstance(message_id, str) or labels_before is None:
        return None
    untrash = ToolCall(GMAIL_UNTRASH_MESSAGE, {"messageId": message_id})
    if INBOX_LABEL not in labels_before:
        return untrash
    restore = ToolCall(
        GMAIL_UPDATE_MESSAGE_LABELS, {"messageId": message_id, "addLabelIds": [INBOX_LABEL]}
    )
    return (untrash, restore)


def calendar_create_event_inverse(input: Mapping[str, Any], response: Any) -> ToolCall | None:
    """Inverse of ``create_event``: delete the event the response names (D-049). The calendar is
    the one the call named, else "primary": a create that went to the user's own calendar is
    undone on "primary", which D-070 allows in production (an explicit id of the user's own
    calendar would be refused there)."""
    event_id = calendar_event_id(response)
    if event_id is None:
        return None
    requested = input.get("calendarId")
    if requested is not None and not isinstance(requested, str):
        return None
    calendar = CALENDAR_PRIMARY if requested is None else requested
    return ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": calendar, "eventId": event_id})


def calendar_update_event_inverse(
    input: Mapping[str, Any], photo: EventPhoto | None
) -> ToolCall | None:
    """Inverse of ``update_event`` (D-068): an ``update_event`` on the same event that restores the
    previous value of each touched field, from the photo taken before the edit.

    The times move together: an edit of ``startTime``, ``endTime`` or ``allDay`` restores all
    three, because the connector keeps the duration when only the start changes. Empty text
    restores as "" (the connector clears the field). No photo, or a photo without a touched
    field, gives None: the action is not undoable. The inverse never deletes and never touches a
    recurring master.
    """
    if photo is None or photo.series:
        return None
    event_id = input.get("eventId")
    if not isinstance(event_id, str):
        return None
    touched = {field for field in UPDATE_EDITABLE_FIELDS if field in input}
    if touched & TIME_FIELDS:
        touched |= TIME_FIELDS
    if not touched or not photo.has_all(touched):
        return None
    args: dict[str, Any] = {}
    if "calendarId" in input:
        args["calendarId"] = input["calendarId"]
    args["eventId"] = event_id
    for field in sorted(touched):
        value = photo.fields[field]
        args[field] = "" if value is None and field in _TEXT_FIELDS_TO_CLEAR else value
    return ToolCall(CALENDAR_UPDATE_EVENT, args)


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
