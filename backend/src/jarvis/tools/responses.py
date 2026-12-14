"""Tolerant readers of connector responses, used for provenance and inverses (D-043, D-049).

Every reader returns None when the response cannot be interpreted, and the caller then
records or inverts nothing (fail closed). The response shapes are ASSUMED until a real
capture exists: each reader is marked and must be confirmed in phase 2.
"""

import re
from collections.abc import Mapping
from typing import Any

from jarvis.tools.targets import (
    CALENDAR_ID_PATTERN,
    GMAIL_ID_PATTERN,
    TargetError,
    normalize_notion_id,
)

# Structural tags only: `<page url=…>`, `<database url=…>`, `<data-source url=…>`.
# `<mention-page …>` does not match because the tag name must start right after `<`.
_STRUCTURAL_TAG = re.compile(r'<(?:page|database|data-source)\s+url="([^"]*)"')


def _text_of(response: Any) -> str | None:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping) and isinstance(response.get("text"), str):
        return str(response["text"])
    return None


def _ids_from_rows(rows: Any) -> list[str] | None:
    if not isinstance(rows, list):
        return None
    ids: list[str] = []
    for row in rows:
        if not isinstance(row, Mapping) or "id" not in row:
            return None
        try:
            ids.append(normalize_notion_id(row["id"]))
        except TargetError:
            return None
    return ids


def notion_created_ids(response: Any) -> list[str] | None:
    """Ids of the pages or databases a create call made.

    # assumed shape, confirm in phase 2: {"pages": [{"id": ...}]} or {"results": [...]}
    """
    if not isinstance(response, Mapping):
        return None
    if "pages" in response:
        return _ids_from_rows(response["pages"])
    if "results" in response:
        return _ids_from_rows(response["results"])
    return None


def notion_structural_ids(response: Any) -> list[str] | None:
    """Ids a read shows in structural positions: result rows or structural tags.

    # assumed shape, confirm in phase 2: rows under "results", or text with the tags
    `<page url=…>`, `<database url=…>` and `<data-source url="collection://…">`.
    Mentions and links inside the text are never returned.
    """
    if isinstance(response, Mapping) and "results" in response:
        return _ids_from_rows(response["results"])
    text = _text_of(response)
    if text is None:
        return None
    ids: list[str] = []
    for match in _STRUCTURAL_TAG.finditer(text):
        try:
            ids.append(normalize_notion_id(match.group(1)))
        except TargetError:
            return None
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
