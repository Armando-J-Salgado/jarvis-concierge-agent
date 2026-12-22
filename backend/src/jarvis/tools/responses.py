"""Tolerant readers of connector responses, used for provenance and inverses (D-043, D-049).

Every reader returns None (or an empty value where that is the honest answer) when the
response cannot be interpreted, and the caller then records or inverts nothing (fail
closed). The Notion shapes are the ones captured in staging (plan phase 2, § 1.4) and the
Calendar ones in plan phase 3, § 1.3, and the Gmail ones in plan phase 4, § 1.3. Readers never
log what they read (D-050).
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, tzinfo
from typing import Any
from urllib.parse import urlsplit

from jarvis.mail.model import SNIPPET_MAX_LENGTH, MailMessage
from jarvis.tools.targets import (
    CALENDAR_ID_PATTERN,
    GMAIL_ID_PATTERN,
    TargetError,
    normalize_notion_id,
)

# Structural tags of a result text. The tag name must start right after `<`, so the
# `<ancestor-N-…>` and `<mention-page …>` tags never match.
_DATABASE_URL = re.compile(r'<database\s+url="([^"]*)"')
_DATA_SOURCE_URL = re.compile(r'<data-source\s+url="([^"]*)"')
_DATA_SOURCES_BLOCK = re.compile(r"<data-sources>(.*?)</data-sources>", re.DOTALL)
_ANCESTOR_PATH = re.compile(r"<ancestor-path>(.*?)</ancestor-path>", re.DOTALL)
# Ancestor tags inside the path: `<parent-page>`, `<ancestor-N-page|database|data-source>`.
_ANCESTOR_URL = re.compile(
    r'<(?:parent-page|ancestor-\d+-(?:page|database|data-source))\b[^>]*?\burl="([^"]*)"'
)
_VIEW_ID = re.compile(r"view://([0-9a-fA-F-]{32,36})")
_FORMULA_REFERENCE = "formulaResult://"
_DATE_PARTS = ("start", "end", "is_datetime")


@dataclass(frozen=True)
class NotionDatabaseCreation:
    """What a ``notion-create-database`` response names: the base, its data source, ancestors."""

    database_id: str
    data_source_id: str
    ancestor_ids: tuple[str, ...]


@dataclass(frozen=True)
class NotionDatabaseFetch:
    """What a ``notion-fetch`` of a database names: the base, its data sources, ancestors.

    Only the data sources inside the ``<data-sources>`` block count. A data source named
    inside a schema (for example a relation target) is not one of the base's.
    """

    database_id: str
    data_source_ids: tuple[str, ...]
    ancestor_ids: tuple[str, ...]


@dataclass(frozen=True)
class NotionDateValue:
    """A date property of a row. ``end`` is None for a single date."""

    start: str
    end: str | None
    is_datetime: bool


@dataclass(frozen=True)
class NotionRow:
    """A row of ``notion-query-data-sources`` (mode ``rows``), identified by its url.

    ``values`` keeps the scalar properties as the connector sends them (a relation comes
    as JSON text; see ``notion_relation_ids``). Formula references are left out, and so
    are the date properties, which are in ``dates``. Empty dates are not in ``dates``.
    """

    id: str
    values: Mapping[str, str | int | float | bool | None]
    dates: Mapping[str, NotionDateValue] = field(default_factory=dict)


def _text_of(response: Any) -> str | None:
    """The text of a response: a plain string, or the ``text`` or ``result`` field."""
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in ("text", "result"):
            value = response.get(key)
            if isinstance(value, str):
                return value
    return None


def _notion_id(value: object) -> str | None:
    try:
        return normalize_notion_id(value)
    except TargetError:
        return None


def _ancestor_ids(text: str) -> tuple[str, ...] | None:
    """Ids named in the ancestor-path of a text, or None when the path is absent."""
    if text.count("<ancestor-path>") != 1 or text.count("</ancestor-path>") != 1:
        return None
    path = _ANCESTOR_PATH.search(text)
    if path is None:
        return None
    ids = (_notion_id(url) for url in _ANCESTOR_URL.findall(path.group(1)))
    return tuple(found for found in ids if found is not None)


def notion_created_ids(response: Any) -> list[str] | None:
    """Ids of the pages a ``notion-create-pages`` call made (``{"pages": [{"id"}]}``)."""
    if not isinstance(response, Mapping) or not isinstance(response.get("pages"), list):
        return None
    ids: list[str] = []
    for page in response["pages"]:
        found = _notion_id(page.get("id")) if isinstance(page, Mapping) else None
        if found is None:
            return None
        ids.append(found)
    return ids


def notion_database_created(response: Any) -> NotionDatabaseCreation | None:
    """Base, data source and ancestors of a ``notion-create-database`` response.

    The base and the data source have different ids. Both tags must appear exactly once
    at the top level of the text (the ancestor tags are not counted), and the
    ancestor-path must be present: without it nothing can be proven about the parent.
    """
    text = _text_of(response)
    if text is None:
        return None
    databases = _DATABASE_URL.findall(text)
    data_sources = _DATA_SOURCE_URL.findall(text)
    if len(databases) != 1 or len(data_sources) != 1:
        return None
    database_id = _notion_id(databases[0])
    data_source_id = _notion_id(data_sources[0])
    ancestors = _ancestor_ids(text)
    if database_id is None or data_source_id is None or ancestors is None:
        return None
    return NotionDatabaseCreation(database_id, data_source_id, ancestors)


def notion_ancestor_ids(response: Any) -> tuple[str, ...] | None:
    """Ids in the ``ancestor-path`` of a read (``notion-fetch``), or None when absent."""
    text = _text_of(response)
    return None if text is None else _ancestor_ids(text)


def notion_fetched_page_id(response: Any) -> str | None:
    """Id of the page a ``notion-fetch`` returned, taken from its ``url``.

    A response that declares another type (for example a database) is not a page.
    """
    if not isinstance(response, Mapping):
        return None
    metadata = response.get("metadata")
    if isinstance(metadata, Mapping) and metadata.get("type") != "page":
        return None
    url = response.get("url")
    return _notion_id(url) if isinstance(url, str) else None


def notion_fetched_database(response: Any) -> NotionDatabaseFetch | None:
    """Base, data sources and ancestors of a ``notion-fetch`` of a database.

    None unless ``metadata.type`` is ``database``, the base tag appears once, the
    ``<data-sources>`` block is present and the ancestor-path is readable.
    """
    if not isinstance(response, Mapping):
        return None
    metadata = response.get("metadata")
    if not isinstance(metadata, Mapping) or metadata.get("type") != "database":
        return None
    text = _text_of(response)
    if text is None:
        return None
    databases = _DATABASE_URL.findall(text)
    if text.count("<data-sources>") != 1 or text.count("</data-sources>") != 1:
        return None
    block = _DATA_SOURCES_BLOCK.search(text)
    if len(databases) != 1 or block is None:
        return None
    database_id = _notion_id(databases[0])
    data_source_ids = [_notion_id(url) for url in _DATA_SOURCE_URL.findall(block.group(1))]
    ancestors = _ancestor_ids(text)
    if database_id is None or ancestors is None or any(item is None for item in data_source_ids):
        return None
    return NotionDatabaseFetch(
        database_id, tuple(item for item in data_source_ids if item is not None), ancestors
    )


def notion_query_rows(response: Any) -> tuple[NotionRow, ...] | None:
    """Rows of a ``notion-query-data-sources`` response in mode ``rows``.

    Rows have no ``id``: their id comes from ``url``. One row that cannot be read makes
    the whole response unreadable (None), so nothing is recorded from a partial answer.
    """
    if not isinstance(response, Mapping) or not isinstance(response.get("results"), list):
        return None
    rows: list[NotionRow] = []
    for raw in response["results"]:
        row = _row(raw)
        if row is None:
            return None
        rows.append(row)
    return tuple(rows)


def _row(raw: object) -> NotionRow | None:
    if not isinstance(raw, Mapping) or not isinstance(raw.get("url"), str):
        return None
    row_id = _notion_id(raw["url"])
    if row_id is None:
        return None
    values: dict[str, str | int | float | bool | None] = {}
    date_parts: dict[str, dict[str, object]] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or key == "url":
            continue
        if key.startswith("date:"):
            name, _, part = key[len("date:") :].rpartition(":")
            if name and part in _DATE_PARTS:
                date_parts.setdefault(name, {})[part] = value
            continue
        if isinstance(value, str) and value.startswith(_FORMULA_REFERENCE):
            continue
        if value is None or isinstance(value, str | int | float | bool):
            values[key] = value
    dates = {name: _date(parts) for name, parts in date_parts.items()}
    return NotionRow(
        id=row_id,
        values=values,
        dates={name: value for name, value in dates.items() if value is not None},
    )


def _date(parts: Mapping[str, object]) -> NotionDateValue | None:
    """A date property, or None when it is empty (no ``start``): that is not an error."""
    start = parts.get("start")
    if not isinstance(start, str) or not start:
        return None
    end = parts.get("end")
    return NotionDateValue(
        start=start,
        end=end if isinstance(end, str) and end else None,
        is_datetime=parts.get("is_datetime") in (1, True),
    )


def notion_relation_ids(value: object) -> tuple[str, ...]:
    """Ids of a relation property sent as JSON text, such as ``["https://app.notion.com/p/<hex>"]``.

    Invalid JSON, a value that is not a list of Notion urls, or any unreadable item gives
    an empty tuple: the relation is then unknown and nothing is inferred from it.
    """
    return notion_relation_or_none(value) or ()


def notion_relation_or_none(value: object) -> tuple[str, ...] | None:
    """Like ``notion_relation_ids``, but tells an empty relation (``()``) from an unreadable one
    (``None``): an absent value, invalid JSON, or an item that is not a Notion url."""
    if not isinstance(value, str):
        return None
    try:
        items: object = json.loads(value)
    except ValueError:
        return None
    if not isinstance(items, list):
        return None
    ids: list[str] = []
    for item in items:
        found = _notion_id(item)
        if found is None:
            return None
        ids.append(found)
    return tuple(ids)


def notion_view_id(response: Any) -> str | None:
    """Id of the view a ``notion-create-view`` call made, from its ``view://<uuid>``.

    The text may name the view twice; it must name exactly one view.
    """
    text = _text_of(response)
    if text is None:
        return None
    found = set(_VIEW_ID.findall(text))
    if len(found) != 1:
        return None
    return _notion_id(found.pop())


def notion_updated_page_id(response: Any) -> str | None:
    """Id of the page a ``notion-update-page`` call changed (``{"page_id"}``)."""
    if not isinstance(response, Mapping):
        return None
    return _notion_id(response.get("page_id"))


def notion_restored_ids(response: Any) -> list[str] | None:
    """Ids of the pages a ``notion-restore-pages`` call brought back."""
    if not isinstance(response, Mapping) or not isinstance(response.get("results"), list):
        return None
    ids: list[str] = []
    for item in response["results"]:
        found = _notion_id(item.get("id")) if isinstance(item, Mapping) else None
        if found is None:
            return None
        ids.append(found)
    return ids


def notion_deleted_ids(response: Any) -> list[str] | None:
    """Ids a confirmed ``notion-delete-pages`` moved to the Trash (plan § 7, D-049).

    Captured shape (sandbox smoke): ``{"results": [{"id", "url", "title"}, ...], "note": str}``.
    Each result's ``url`` must name the same page as its ``id``. Any other shape, an empty
    ``results`` or an id that is not a Notion id gives None: the delete then has no inverse and
    is not undoable (fail closed).
    """
    if not isinstance(response, Mapping) or not isinstance(response.get("note"), str):
        return None
    results = response.get("results")
    if not isinstance(results, list) or not results:
        return None
    ids: list[str] = []
    for item in results:
        if not isinstance(item, Mapping):
            return None
        raw_id, url, title = item.get("id"), item.get("url"), item.get("title")
        if not isinstance(raw_id, str) or not isinstance(url, str) or not isinstance(title, str):
            return None
        found = _notion_id(raw_id)
        if found is None or _notion_id(url) != found:
            return None
        ids.append(found)
    return ids


# ---- Calendar (plan phase 3, § 1.3) -------------------------------------------

CALENDAR_CANCELLED = "cancelled"
CALENDAR_PRIMARY = "primary"


def canonical_calendar_id(calendar_id: str | None, principal: str | None) -> str:
    """The id that names a calendar for comparisons (D-072): no id and "primary" are the user's
    own calendar, which is ``principal`` when that id is known; any other id is itself."""
    if calendar_id is None or calendar_id == CALENDAR_PRIMARY:
        return principal or CALENDAR_PRIMARY
    return calendar_id


@dataclass(frozen=True)
class CalendarEntry:
    """A calendar from ``list_calendars``: its id, its name (``summary``) and its zone."""

    id: str
    name: str
    time_zone: str | None


@dataclass(frozen=True)
class CalendarEvent:
    """A normalized event (plan phase 3, § 5 step 1). ``start`` and ``end`` are ISO text with the
    offset of the principal calendar's zone; for an all-day event they are dates, and ``end`` is
    exclusive, as the connector sends it."""

    id: str
    calendar_id: str
    calendar_name: str
    title: str
    start: str
    end: str
    all_day: bool
    meet_url: str | None
    html_link: str | None
    location: str | None
    status: str | None
    recurring_event_id: str | None


@dataclass(frozen=True)
class CalendarPage:
    """One page of ``list_events``: the readable events, the token of the next page (None on the
    last one) and how many events were malformed and dropped (counted, never logged)."""

    events: tuple[CalendarEvent, ...]
    next_page_token: str | None
    discarded: int


def calendar_list(response: Any) -> tuple[CalendarEntry, ...] | None:
    """The calendars of ``list_calendars``: a bare list or a mapping with ``calendars``.

    An entry without a usable ``id`` makes the whole answer unreadable (None). A missing
    ``summary`` takes the id as name, and a missing ``timeZone`` gives None.
    """
    raw = response.get("calendars") if isinstance(response, Mapping) else response
    if not isinstance(raw, list):
        return None
    entries: list[CalendarEntry] = []
    for item in raw:
        if not isinstance(item, Mapping):
            return None
        calendar_id = item.get("id")
        if not _is_calendar_id(calendar_id):
            return None
        name = item.get("summary")
        zone = item.get("timeZone")
        entries.append(
            CalendarEntry(
                id=str(calendar_id),
                name=name if isinstance(name, str) and name else str(calendar_id),
                time_zone=zone if isinstance(zone, str) and zone else None,
            )
        )
    return tuple(entries)


def calendar_events(
    response: Any, *, calendar_id: str, calendar_name: str, zone: tzinfo
) -> CalendarPage | None:
    """One page of ``list_events``. A missing ``events`` key is an empty page; a malformed event
    is dropped and counted; a response without a readable ``events`` list is None."""
    if not isinstance(response, Mapping):
        return None
    raw_events = response.get("events", [])
    if not isinstance(raw_events, list):
        return None
    events: list[CalendarEvent] = []
    discarded = 0
    for raw in raw_events:
        if _is_cancelled(raw):
            continue
        event = _event(raw, calendar_id, calendar_name, zone)
        if event is None:
            discarded += 1
        else:
            events.append(event)
    token = response.get("nextPageToken")
    return CalendarPage(
        events=tuple(events),
        next_page_token=token if isinstance(token, str) and token else None,
        discarded=discarded,
    )


def calendar_event(
    response: Any, *, calendar_id: str, calendar_name: str, zone: tzinfo
) -> CalendarEvent | None:
    """The event of a ``create_event``, ``get_event`` or ``update_event`` answer, normalized.

    None when the answer is malformed or the event is cancelled.
    """
    if not isinstance(response, Mapping) or _is_cancelled(response):
        return None
    return _event(response, calendar_id, calendar_name, zone)


def calendar_organizer_email(response: Any) -> str | None:
    """The calendar an event was written to, named by its organizer when that is the user's own
    calendar (``organizer.self`` true). None otherwise."""
    if not isinstance(response, Mapping):
        return None
    organizer = response.get("organizer")
    if not isinstance(organizer, Mapping) or organizer.get("self") is not True:
        return None
    email = organizer.get("email")
    return email if _is_calendar_id(email) else None


def calendar_written_to(call_input: Mapping[str, Any], response: Any) -> str:
    """The calendar a call landed in. An explicit ``calendarId`` (other than "primary") is that id.
    A call aimed at "primary" (absent or "primary") is the organizer's id when the answer names the
    user's own calendar, else "primary" (the id cannot be resolved). Photos and Dates key by this
    id after canonicalizing it with the principal (D-072)."""
    requested = call_input.get("calendarId")
    if _is_calendar_id(requested) and requested != CALENDAR_PRIMARY:
        return str(requested)
    organizer = calendar_organizer_email(response)
    if organizer is not None:
        return organizer
    return CALENDAR_PRIMARY


def learned_principal(call_input: Mapping[str, Any], response: Any) -> str | None:
    """The id of the user's own calendar, as the organizer of an answer names it, when the call was
    aimed at "primary" (absent or "primary"). None when the answer names no such calendar or the
    call was aimed at another calendar (D-072)."""
    requested = call_input.get("calendarId")
    if requested is not None and requested != CALENDAR_PRIMARY:
        return None
    return calendar_organizer_email(response)


def calendar_event_id(response: Any) -> str | None:
    """Id of the event a create_event call made: ``{"id": ...}`` at the root (plan § 1.3)."""
    if not isinstance(response, Mapping):
        return None
    value = response.get("id")
    if not isinstance(value, str) or CALENDAR_ID_PATTERN.fullmatch(value) is None:
        return None
    return value


def _is_calendar_id(value: object) -> bool:
    return isinstance(value, str) and CALENDAR_ID_PATTERN.fullmatch(value) is not None


def _is_cancelled(raw: object) -> bool:
    return isinstance(raw, Mapping) and raw.get("status") == CALENDAR_CANCELLED


def _event(raw: object, calendar_id: str, calendar_name: str, zone: tzinfo) -> CalendarEvent | None:
    """One event, normalized, or None when it is malformed (no id, no readable start or end)."""
    if not isinstance(raw, Mapping) or not _is_calendar_id(raw.get("id")):
        return None
    start = _moment(raw.get("start"), zone)
    end = _moment(raw.get("end"), zone)
    if start is None or end is None or start[1] != end[1]:
        return None
    return CalendarEvent(
        id=str(raw["id"]),
        calendar_id=calendar_id,
        calendar_name=calendar_name,
        title=_text(raw.get("summary")) or "",
        start=start[0],
        end=end[0],
        all_day=start[1],
        meet_url=_meet_url(raw),
        html_link=_text(raw.get("htmlLink")),
        location=_text(raw.get("location")),
        status=_text(raw.get("status")),
        recurring_event_id=_text(raw.get("recurringEventId")),
    )


def _moment(value: object, zone: tzinfo) -> tuple[str, bool] | None:
    """ISO text in ``zone`` and whether it is all-day, from ``{"dateTime"}`` (with ``Z`` or an
    offset) or ``{"date"}``. A naive or unreadable value gives None."""
    if not isinstance(value, Mapping):
        return None
    if isinstance(value.get("dateTime"), str):
        try:
            moment = datetime.fromisoformat(value["dateTime"])
        except ValueError:
            return None
        if moment.tzinfo is None:
            return None
        return moment.astimezone(zone).isoformat(), False
    if isinstance(value.get("date"), str):
        try:
            return date.fromisoformat(value["date"]).isoformat(), True
        except ValueError:
            return None
    return None


def _meet_url(raw: Mapping[str, Any]) -> str | None:
    direct = _text(raw.get("conferenceUrl"))
    if direct is not None:
        return direct
    conference = raw.get("conferenceData")
    if not isinstance(conference, Mapping):
        return None
    entry = conference.get("videoEntryPoint")
    return _text(entry.get("uri")) if isinstance(entry, Mapping) else None


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


@dataclass(frozen=True)
class MailRead:
    """The readable messages of one Gmail answer, and how many were malformed and dropped (counted,
    never logged). A dropped message is never triaged: it stays as it is in Gmail."""

    messages: tuple[MailMessage, ...]
    discarded: int


_SENDER_ADDRESS = re.compile(r"[^@\s<>]+@[^@\s<>]+")
_SNIPPET_MAX = SNIPPET_MAX_LENGTH


def gmail_messages_read(response: Any) -> MailRead | None:
    """The messages of a ``search_threads`` answer: every ``messages`` item of every thread.

    A thread with no ``messages`` (the ids-only view) adds nothing. A message that cannot be read
    is dropped and counted. None when the answer has no readable ``threads`` list.
    """
    if not isinstance(response, Mapping):
        return None
    threads = response.get("threads", [])
    if not isinstance(threads, list):
        return None
    messages: list[MailMessage] = []
    discarded = 0
    for thread in threads:
        raw_messages = thread.get("messages", []) if isinstance(thread, Mapping) else None
        if not isinstance(raw_messages, list):
            discarded += 1
            continue
        for raw in raw_messages:
            message = _mail_message(raw)
            if message is None:
                discarded += 1
            else:
                messages.append(message)
    return MailRead(messages=tuple(messages), discarded=discarded)


def gmail_messages(response: Any) -> tuple[MailMessage, ...]:
    """The readable messages of a ``search_threads`` answer (see ``gmail_messages_read``)."""
    result = gmail_messages_read(response)
    return () if result is None else result.messages


def gmail_message(response: Any) -> MailMessage | None:
    """The message of a ``get_message`` answer, or None when it cannot be read."""
    return _mail_message(response)


def gmail_message_metadata(response: Any) -> MailMessage | None:
    """The message of a ``get_message`` answer in ``METADATA_ONLY`` format (plan phase 4, § 1.3):
    the same object without ``subject`` and ``snippet``, which read as empty. None when a required
    field is missing or malformed."""
    if not isinstance(response, Mapping):
        return None
    raw = dict(response)
    raw.setdefault("subject", "")
    raw.setdefault("snippet", "")
    return _mail_message(raw)


def gmail_next_page(response: Any) -> str | None:
    """The token of the next page of a ``search_threads`` answer, or None on the last page."""
    if not isinstance(response, Mapping):
        return None
    token = response.get("nextPageToken")
    return token if isinstance(token, str) and token else None


def gmail_labels(response: Any) -> dict[str, str]:
    """Name to id of the labels of a ``list_labels`` answer. A label that cannot be read is skipped,
    and an unreadable answer gives an empty map (so no user label can be written)."""
    raw = response.get("labels") if isinstance(response, Mapping) else None
    if not isinstance(raw, list):
        return {}
    labels: dict[str, str] = {}
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        name, label_id = item.get("name"), item.get("labelId")
        if isinstance(name, str) and name and _is_gmail_id(label_id):
            labels[name] = str(label_id)
    return labels


def _mail_message(raw: object) -> MailMessage | None:
    """One Gmail message in the captured shape, or None when a required field is missing or
    malformed (plan § 1.3). The sender is the lowercase address; the snippet is one line."""
    if not isinstance(raw, Mapping):
        return None
    message_id, thread_id = raw.get("id"), raw.get("threadId")
    if not _is_gmail_id(message_id) or not _is_gmail_id(thread_id):
        return None
    sender = _sender_address(raw.get("sender"))
    subject, snippet = raw.get("subject"), raw.get("snippet")
    if sender is None or not isinstance(subject, str) or not isinstance(snippet, str):
        return None
    when = _gmail_date(raw.get("date"))
    labels = raw.get("labelIds")
    if when is None or not isinstance(labels, list) or not all(isinstance(x, str) for x in labels):
        return None
    return MailMessage(
        id=str(message_id),
        thread_id=str(thread_id),
        sender=sender,
        sender_domain=sender.rsplit("@", 1)[1],
        display_name=_display_name(raw, sender),
        subject=" ".join(subject.split()),
        snippet=" ".join(snippet.split())[:_SNIPPET_MAX],
        date=when,
        label_ids=tuple(labels),
    )


def _sender_address(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    address = value.strip().lower()
    return address if _SENDER_ADDRESS.fullmatch(address) is not None else None


def _gmail_date(value: object) -> datetime | None:
    """An ISO date with a zone (Gmail sends ``Z``); a naive or unreadable one is None."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else None


def _display_name(raw: Mapping[str, Any], sender: str) -> str:
    entries = raw.get("addressDisplayNames")
    if not isinstance(entries, list):
        return ""
    for entry in entries:
        if not isinstance(entry, Mapping) or not isinstance(entry.get("emailAddress"), str):
            continue
        if entry["emailAddress"].strip().lower() == sender and isinstance(
            entry.get("displayName"), str
        ):
            return entry["displayName"].strip()
    return ""


def gmail_search_ids(response: Any) -> tuple[list[str], list[str]] | None:
    """Thread and message ids of a search_threads response, or None if malformed.

    Captured shape (plan § 1.3): ``{"threads": [{"id": ..., "messages": [{"id": ...}]}]}``.
    """
    if not isinstance(response, Mapping) or not isinstance(response.get("threads"), list):
        return None
    thread_ids: list[str] = []
    message_ids: list[str] = []
    for thread in response["threads"]:
        if not isinstance(thread, Mapping):
            return None
        thread_id = thread.get("id")
        if not _is_gmail_id(thread_id):
            return None
        thread_ids.append(str(thread_id))
        messages = thread.get("messages", [])
        if not isinstance(messages, list):
            return None
        for message in messages:
            if not isinstance(message, Mapping) or not _is_gmail_id(message.get("id")):
                return None
            message_ids.append(str(message["id"]))
    return thread_ids, message_ids


def _is_gmail_id(value: object) -> bool:
    return isinstance(value, str) and GMAIL_ID_PATTERN.fullmatch(value) is not None


def normalize_tool_response(response: Any) -> Any:
    """The object a response means, once the SDK's wrapping is undone. Never raises.

    The SDK hands an MCP tool's result to the hooks as text, sometimes inside a list of text
    blocks or a ``CallToolResult``. This turns each form into the value the connector returned:

    - a string holding a JSON object or list becomes that value; any other string stays;
    - a list of ``{"type": "text", "text": ...}`` blocks is joined and treated as a string;
    - a ``CallToolResult`` (``content`` of text blocks, optional ``isError``) is treated the same
      way, and ``isError`` is kept (merged into the object, or next to the ``text``);
    - anything else is returned unchanged.
    """
    try:
        return _normalize(response)
    except Exception:
        return response


def _normalize(response: Any) -> Any:
    if isinstance(response, str):
        return _from_text(response)
    if isinstance(response, list):
        text = _joined_text(response)
        return response if text is None else _from_text(text)
    if isinstance(response, Mapping) and isinstance(response.get("content"), list):
        text = _joined_text(response["content"])
        if text is None:
            return response
        if "isError" not in response:
            return _from_text(text)
        flag = response["isError"]
        parsed = _from_text(text)
        if isinstance(parsed, Mapping):
            return {**parsed, "isError": flag}
        return {"isError": flag, "text": text}
    return response


def _from_text(text: str) -> Any:
    """The JSON object or list in ``text``, or ``text`` itself when it is not one."""
    stripped = text.strip()
    if not stripped or stripped[0] not in "[{":
        return text
    try:
        parsed = json.loads(stripped)
    except ValueError:
        return text
    return parsed if isinstance(parsed, Mapping | list) else text


def _joined_text(blocks: list[Any]) -> str | None:
    """The concatenated text of a list of text blocks, or None if any block is not text."""
    parts: list[str] = []
    for block in blocks:
        if not isinstance(block, Mapping) or block.get("type") != "text":
            return None
        value = block.get("text")
        if not isinstance(value, str):
            return None
        parts.append(value)
    return "".join(parts)


# ---- WebSearch (plan phase 3, § 1.3 bis; D-069) ----------------------------------

MAX_TITLE_LENGTH = 200
_WEB_SCHEMES = frozenset({"http", "https"})
_WWW_PREFIX = "www."


@dataclass(frozen=True)
class WebResult:
    """One headline of a web search: the title as plain text, its link, and the source's hostname
    (without ``www.``). The search gives no date."""

    title: str
    url: str
    source: str


def web_search_results(response: Any, *, limit: int) -> tuple[WebResult, ...] | None:
    """The headlines of a ``WebSearch`` response, in order, at most ``limit``. Never raises.

    Only the ``dict`` elements of ``results`` count, and of each one its ``content`` pairs. The
    ``str`` elements are the generated summary and are always ignored (D-069). Links that are not
    http or https, or have no host, are dropped; so are empty titles and repeated URLs. Titles are
    kept as plain text (line breaks collapsed, cut to 200 characters). Returns None when the
    response has no ``results`` list, so the caller can mark the topic as unreadable.
    """
    try:
        return _web_results(response, limit)
    except Exception:
        return None


def _web_results(response: Any, limit: int) -> tuple[WebResult, ...] | None:
    if not isinstance(response, Mapping):
        return None
    results = response.get("results")
    if not isinstance(results, list):
        return None
    found: list[WebResult] = []
    seen: set[str] = set()
    for element in results:
        if not isinstance(element, Mapping) or not isinstance(element.get("content"), list):
            continue
        for item in element["content"]:
            if len(found) >= limit:
                return tuple(found)
            result = _web_result(item)
            if result is None or result.url in seen:
                continue
            seen.add(result.url)
            found.append(result)
    return tuple(found)


def _web_result(item: object) -> WebResult | None:
    if not isinstance(item, Mapping):
        return None
    title, url = item.get("title"), item.get("url")
    if not isinstance(title, str) or not isinstance(url, str):
        return None
    url = url.strip()
    try:
        parts = urlsplit(url)
        host = parts.hostname
    except ValueError:
        return None
    if parts.scheme.lower() not in _WEB_SCHEMES or not host:
        return None
    text = " ".join(title.split())[:MAX_TITLE_LENGTH]
    if not text:
        return None
    source = host.lower()
    if source.startswith(_WWW_PREFIX):
        source = source[len(_WWW_PREFIX) :]
    return WebResult(title=text, url=url, source=source)
