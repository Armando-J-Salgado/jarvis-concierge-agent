"""Conditional rules of single tools (D-037, D-041, D-049).

A guard receives the tool input, the call context and the event-ownership check (D-037:
delete an event only if Jarvis created it). It returns None to let the call continue, or
a rejection with ``rule="guard"``. Guards tagged "exact only" reject outside an exact
context and pass inside it; always-reject guards apply in every context, exact included.
Reasons are fixed English sentences: they never echo input values (D-050, D-051).
"""

import re
from collections.abc import Callable, Mapping
from datetime import date, datetime
from typing import Any

from jarvis.tools.model import Context, Decision, FilterContext, deny
from jarvis.tools.names import GMAIL_UNTRASH_MESSAGE

# (calendar id or None, event id) -> whether Jarvis created that pair (D-037, D-072).
EventOwnership = Callable[[str | None, str], bool]
Guard = Callable[[Mapping[str, Any], FilterContext, EventOwnership], Decision | None]

_SYSTEM_LABELS = frozenset({"SPAM", "TRASH", "DRAFT", "SENT"})
_DROP_COLUMN = re.compile(r"DROP\s+COLUMN", re.IGNORECASE)


def _reject(reason: str) -> Decision:
    return deny(reason, "guard")


def _is_exact(context: FilterContext) -> bool:
    return context.context is Context.EXACT


def combined(*guards: Guard) -> Guard:
    """Run the guards in order and return the first rejection."""

    def guard(
        input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
    ) -> Decision | None:
        for item in guards:
            result = item(input, context, owned)
            if result is not None:
                return result
        return None

    return guard


def exact_only_guard(reason: str) -> Guard:
    """Reject outside an exact context (accepted or undone actions, D-049)."""

    def guard(
        input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
    ) -> Decision | None:
        if _is_exact(context):
            return None
        return _reject(reason)

    return guard


def system_label_guard(*fields: str) -> Guard:
    """Reject any listed label field that names SPAM, TRASH, DRAFT or SENT."""

    def guard(
        input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
    ) -> Decision | None:
        for field in fields:
            if field not in input:
                continue
            labels = input[field]
            if not isinstance(labels, list | tuple) or not all(
                isinstance(label, str) for label in labels
            ):
                return _reject("label list is malformed")
            if any(label.strip().upper() in _SYSTEM_LABELS for label in labels):
                return _reject("system labels cannot be changed by Jarvis")
        return None

    return guard


_INBOX = "INBOX"


def mail_inbox_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    """INBOX may be added to a message only as the second call of an undo of that same message: the
    batch must also restore it with ``untrash_message`` (D-085). Everywhere else it is refused."""
    added = input.get("addLabelIds")
    if not isinstance(added, list | tuple) or _INBOX not in added:
        return None
    budget = context.exact_budget
    message_id = input.get("messageId")
    if (
        not _is_exact(context)
        or budget is None
        or not any(
            call.name == GMAIL_UNTRASH_MESSAGE and call.input.get("messageId") == message_id
            for call in budget.calls()
        )
    ):
        return _reject("INBOX can only be restored as part of an undo")
    return None


def attendee_guard(*fields: str) -> Guard:
    """Reject invitations to other people outside an exact context."""

    def guard(
        input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
    ) -> Decision | None:
        if _is_exact(context):
            return None
        for field in fields:
            if _is_non_empty(input.get(field)):
                return _reject("inviting other people requires an authorized call")
        return None

    return guard


def _is_non_empty(value: object) -> bool:
    if value is None:
        return False
    if isinstance(value, list | tuple):
        return len(value) > 0
    return True


def notion_create_pages_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    if input.get("parent") == "memory":
        return _reject("pages cannot be created in Notion memory")
    if "pages" not in input:
        return None
    pages = input["pages"]
    if not isinstance(pages, list | tuple) or not all(isinstance(page, Mapping) for page in pages):
        return _reject("pages list is malformed")
    if any(page.get("is_skill", False) is not False for page in pages):
        return _reject("skill pages cannot be created by Jarvis")
    return None


def notion_update_page_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    return combined(_skill_or_verification_guard, _content_deletion_guard)(input, context, owned)


def _skill_or_verification_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    if "is_skill" in input:
        return _reject("skill pages cannot be changed by Jarvis")
    if input.get("command") == "update_verification":
        return _reject("verification updates are not allowed")
    return None


def _content_deletion_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    if input.get("allow_deleting_content", False) is not False and not _is_exact(context):
        return _reject("deleting page content needs an authorized call")
    return None


def notion_update_data_source_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    if input.get("in_trash", False) is not False:
        return _reject("trashed data sources cannot be changed through the API")
    statements = input.get("statements", "")
    if not isinstance(statements, str):
        return _reject("statements are malformed")
    if _DROP_COLUMN.search(statements) and not _is_exact(context):
        return _reject("dropping columns needs an authorized call")
    return None


def delete_event_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    event_id = input.get("eventId")
    if not isinstance(event_id, str):
        return _reject("event id is missing")
    calendar = input.get("calendarId")
    if calendar is not None and not isinstance(calendar, str):
        return _reject("calendar id is malformed")
    if not owned(calendar, event_id):
        return _reject("only events created by Jarvis can be deleted")
    return None


# Fields an edit may change (D-068). Anything else is refused, including the invitations, Meet and
# attachments of v1: the allow-list is the rule, not a deny-list. The ids are always needed.
UPDATE_EDITABLE_FIELDS = frozenset(
    {"summary", "startTime", "endTime", "allDay", "location", "description"}
)
# Inocuous fields the connector also takes; they change no attendee and no invitation.
UPDATE_HARMLESS_FIELDS = frozenset({"timeZone", "notificationLevel"})
UPDATE_ALLOWED_FIELDS = UPDATE_EDITABLE_FIELDS | UPDATE_HARMLESS_FIELDS | {"calendarId", "eventId"}
_TEXT_OR_NULL_FIELDS = frozenset({"location", "description"})
_TEXT_FIELDS = frozenset({"summary", "startTime", "endTime", "timeZone", "notificationLevel"})


def calendar_update_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    """Only the allow-listed fields of an event may change, with a valid target and a change."""
    if not set(input) <= UPDATE_ALLOWED_FIELDS:
        return _reject("event field cannot be changed by Jarvis")
    if not isinstance(input.get("eventId"), str):
        return _reject("event id is missing")
    calendar = input.get("calendarId")
    if calendar is not None and not isinstance(calendar, str):
        return _reject("calendar id is malformed")
    if not (set(input) & UPDATE_EDITABLE_FIELDS):
        return _reject("update has no field to change")
    for field, value in input.items():
        if field in _TEXT_FIELDS and not isinstance(value, str):
            return _reject("event value is malformed")
        if field in _TEXT_OR_NULL_FIELDS and value is not None and not isinstance(value, str):
            return _reject("event value is malformed")
        if field == "allDay" and not isinstance(value, bool):
            return _reject("event value is malformed")
    return None


# Fields a direct create_event may carry: the ones the calendario skill uses (plan § 1.3). Anything
# else is refused. Guests are not here by accident: they pass only as a proposal (D-052).
CREATE_EVENT_FIELDS = frozenset(
    {
        "summary",
        "startTime",
        "endTime",
        "allDay",
        "timeZone",
        "location",
        "description",
        "attendees",
        "addGoogleMeetUrl",
        "calendarId",
        "notificationLevel",
    }
)
# A proposal (event_propose) carries the same fields but no notificationLevel: the invitation goes
# with the connector's default, so the guests receive it (plan § 1.3).
PROPOSAL_FIELDS = CREATE_EVENT_FIELDS - {"notificationLevel"}
_CREATE_TEXT_OR_NULL_FIELDS = frozenset({"location", "description"})


def calendar_create_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    """A direct creation: only the allow-listed fields, and no guests outside an exact call."""
    if not set(input) <= CREATE_EVENT_FIELDS:
        return _reject("event field cannot be created by Jarvis")
    return combined(_create_values_guard, attendee_guard("attendees", "attendeeEmails"))(
        input, context, owned
    )


def _create_values_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    calendar = input.get("calendarId")
    if calendar is not None and not isinstance(calendar, str):
        return _reject("calendar id is malformed")
    for field in ("summary", "startTime", "endTime", "timeZone", "notificationLevel"):
        if field in input and not isinstance(input[field], str):
            return _reject("event value is malformed")
    for field in _CREATE_TEXT_OR_NULL_FIELDS:
        value = input.get(field)
        if value is not None and not isinstance(value, str):
            return _reject("event value is malformed")
    for field in ("allDay", "addGoogleMeetUrl"):
        if field in input and not isinstance(input[field], bool):
            return _reject("event value is malformed")
    return None


def calendar_proposal_guard(
    input: Mapping[str, Any], context: FilterContext, owned: EventOwnership
) -> Decision | None:
    """A proposal of an event with guests (D-052). It is checked when it is proposed and again when
    it is accepted, as a create_event in the exact context. It needs a title, a time span that
    ends after it starts, and at least one well-formed guest."""
    if not set(input) <= PROPOSAL_FIELDS:
        return _reject("event field cannot be proposed by Jarvis")
    summary = input.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        return _reject("a proposal needs a title")
    all_day = input.get("allDay", False)
    if not isinstance(all_day, bool):
        return _reject("event value is malformed")
    if parse_event_span(input.get("startTime"), input.get("endTime"), all_day) is None:
        return _reject("event times are malformed")
    guests = guest_addresses(input.get("attendees"))
    if guests is None:
        return _reject("guests are malformed")
    if not guests:
        return _reject("a proposal needs at least one guest; create the event without guests")
    return combined(_create_values_guard)(input, context, owned)


def guest_addresses(value: object) -> list[str] | None:
    """The addresses of an ``attendees`` list (text items or ``{"email": ...}`` items). None if the
    value is malformed; an empty list if there are none."""
    if value is None:
        return []
    if not isinstance(value, list | tuple):
        return None
    addresses: list[str] = []
    for item in value:
        address = item.get("email") if isinstance(item, Mapping) else item
        if not isinstance(address, str) or "@" not in address:
            return None
        addresses.append(address)
    return addresses


def parse_event_span(
    start: object, end: object, all_day: object
) -> tuple[date | datetime, date | datetime] | None:
    """The start and end of an event as dates (all day, ``AAAA-MM-DD``) or aware-or-naive
    datetimes with a time (``AAAA-MM-DDTHH:MM:SS``). None if they do not parse or the end is not
    after the start. The end of an all-day event is exclusive (plan § 1.3)."""
    if not isinstance(start, str) or not isinstance(end, str):
        return None
    try:
        if all_day is True:
            first: date | datetime = date.fromisoformat(start)
            last: date | datetime = date.fromisoformat(end)
        else:
            if "T" not in start or "T" not in end:
                return None
            first = datetime.fromisoformat(start)
            last = datetime.fromisoformat(end)
        if isinstance(first, datetime) != isinstance(last, datetime):
            return None
        if last <= first:
            return None
    except (ValueError, TypeError):
        return None
    return first, last
