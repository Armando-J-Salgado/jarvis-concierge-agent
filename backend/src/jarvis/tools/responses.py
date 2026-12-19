"""Tolerant readers of connector responses, used for provenance and inverses (D-043, D-049).

Every reader returns None (or an empty value where that is the honest answer) when the
response cannot be interpreted, and the caller then records or inverts nothing (fail
closed). The Notion shapes are the ones captured in staging (plan phase 2, § 1.4); the
Calendar and Gmail shapes are still assumed. Readers never log what they read (D-050).
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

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


def calendar_event_id(response: Any) -> str | None:
    """Id of the event a create_event call made.

    # assumed shape, confirm in phase 2: {"id": "..."}
    """
    if not isinstance(response, Mapping):
        return None
    value = response.get("id")
    if not isinstance(value, str) or CALENDAR_ID_PATTERN.fullmatch(value) is None:
        return None
    return value


def gmail_search_ids(response: Any) -> tuple[list[str], list[str]] | None:
    """Thread and message ids of a search_threads response, or None if malformed.

    # assumed shape, confirm in phase 2: {"threads": [{"id": ..., "messages": [{"id": ...}]}]}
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
