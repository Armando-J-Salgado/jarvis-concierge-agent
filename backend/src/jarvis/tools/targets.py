"""Destination extractors: which resources a call touches (D-041, D-043).

Every extractor takes the tool input and returns the list of ``Target`` it writes to, or
raises ``TargetError`` when it cannot tell (fail closed). Error messages never include
the input values (D-050, D-051).
"""

import re
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import parse_qs, urlsplit

from jarvis.tools.model import Target

Extractor = Callable[[Mapping[str, Any]], list[Target]]

WORKSPACE = Target("workspace", "workspace")

GMAIL_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")
CALENDAR_ID_PATTERN = re.compile(r"\S{1,256}")
LABEL_NAME_MAX = 256

_HEX32 = re.compile(r"[0-9a-f]{32}")
_DASHED_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_TRAILING_ID = re.compile(
    r"(?:^|[-/])([0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)
_NOTION_PARENT_KEYS = ("page_id", "database_id", "data_source_id", "teamspace_id")
_NOTION_SOURCE_KEYS = ("id", "data_source_id", "data_source_url", "url")
_NOTION_HOSTS = ("notion.so", "app.notion.com")


class TargetError(Exception):
    """A destination is missing, malformed or cannot be resolved."""


def normalize_notion_id(value: object) -> str:
    """Return the 32 lowercase hex digits of a Notion id.

    Accepts the id with or without dashes, ``collection://<uuid>`` and https URLs on
    notion.so or app.notion.com (the id is the trailing part of the path, or the ``p``
    query value).
    """
    if not isinstance(value, str):
        raise TargetError("Notion id is not a string")
    text = value.strip().lower()
    if text.startswith("collection://"):
        text = text[len("collection://") :]
    elif text.startswith("https://"):
        text = _id_from_notion_url(text)
    compact = text.replace("-", "") if _DASHED_UUID.fullmatch(text) else text
    if _HEX32.fullmatch(compact):
        return compact
    raise TargetError("invalid Notion id")


def _id_from_notion_url(url: str) -> str:
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host not in _NOTION_HOSTS and not host.endswith(".notion.so"):
        raise TargetError("URL is not a notion.so address")
    query_ids = parse_qs(parts.query).get("p")
    if query_ids:
        return query_ids[0].lower()
    last_segment = parts.path.rstrip("/").rsplit("/", 1)[-1]
    match = _TRAILING_ID.search(last_segment.lower())
    if match is None:
        raise TargetError("Notion URL has no id")
    return match.group(1)


def _required_str(input: Mapping[str, Any], key: str, pattern: re.Pattern[str]) -> str:
    value = input.get(key)
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise TargetError("missing or invalid identifier")
    return value


def gmail_message(input: Mapping[str, Any]) -> list[Target]:
    return [Target("gmail_message", _required_str(input, "messageId", GMAIL_ID_PATTERN))]


def gmail_thread(input: Mapping[str, Any]) -> list[Target]:
    return [Target("gmail_thread", _required_str(input, "threadId", GMAIL_ID_PATTERN))]


def gmail_label_name(input: Mapping[str, Any]) -> list[Target]:
    value = input.get("displayName")
    if not isinstance(value, str) or not value.strip() or len(value) > LABEL_NAME_MAX:
        raise TargetError("missing or invalid label name")
    return [Target("gmail_label_name", value)]


def calendar_or_primary(input: Mapping[str, Any]) -> list[Target]:
    """A missing ``calendarId`` means the primary calendar; a present but bad one fails."""
    if "calendarId" not in input or input["calendarId"] is None:
        return [Target("calendar", "primary")]
    return [Target("calendar", _required_str(input, "calendarId", CALENDAR_ID_PATTERN))]


def notion_field(key: str) -> Extractor:
    """Extractor for one Notion id field, such as ``page_id`` or ``data_source_id``."""

    def extract(input: Mapping[str, Any]) -> list[Target]:
        value = input.get(key)
        if value is None:
            raise TargetError("missing Notion id")
        return [Target("notion", normalize_notion_id(value))]

    return extract


def notion_id_list(key: str) -> Extractor:
    """Extractor for a non-empty list of Notion ids, such as ``page_ids``."""

    def extract(input: Mapping[str, Any]) -> list[Target]:
        values = input.get(key)
        if not isinstance(values, list | tuple) or not values:
            raise TargetError("missing or empty list of Notion ids")
        return [Target("notion", normalize_notion_id(value)) for value in values]

    return extract


def _parent_target(parent: object) -> Target:
    if not isinstance(parent, Mapping):
        raise TargetError("parent is not an object")
    keys = [key for key in _NOTION_PARENT_KEYS if key in parent]
    if len(keys) != 1:
        raise TargetError("parent must name exactly one container")
    return Target("notion", normalize_notion_id(parent[keys[0]]))


def notion_create_parent(input: Mapping[str, Any]) -> list[Target]:
    """Destination of ``notion-create-pages``: the parent, or the workspace (D-043).

    A missing parent or ``creation_mode: "draft"`` creates the page in the workspace.
    """
    parent = input.get("parent")
    if parent is None or input.get("creation_mode") == "draft":
        return [WORKSPACE]
    return [_parent_target(parent)]


def notion_database_parent(input: Mapping[str, Any]) -> list[Target]:
    """Destination of ``notion-create-database``: a page parent, or the workspace."""
    parent = input.get("parent")
    if parent is None:
        return [WORKSPACE]
    if not isinstance(parent, Mapping) or "page_id" not in parent:
        raise TargetError("database parent must be a page")
    return [Target("notion", normalize_notion_id(parent["page_id"]))]


def notion_view_destination(input: Mapping[str, Any]) -> list[Target]:
    """Destination of ``notion-create-view``: its ``parent_page_id`` or ``database_id``."""
    keys = [key for key in ("parent_page_id", "database_id") if input.get(key) is not None]
    if len(keys) != 1:
        raise TargetError("a view needs exactly one container")
    return [Target("notion", normalize_notion_id(input[keys[0]]))]


def notion_move_destinations(input: Mapping[str, Any]) -> list[Target]:
    """Destinations of ``notion-move-pages``: every moved item and the new parent."""
    items = notion_id_list("page_or_database_ids")(input)
    new_parent = input.get("new_parent")
    if new_parent == "workspace" or (
        isinstance(new_parent, Mapping) and new_parent.get("type") == "workspace"
    ):
        return [*items, WORKSPACE]
    return [*items, _parent_target(new_parent)]


def notion_source_id(input: Mapping[str, Any]) -> str | None:
    """Id of the resource a read asks for, or None when it cannot be read.

    Only used to decide whether a read happened inside the sandbox (D-043). The first
    key present wins. The exact input keys of each read are assumed; confirm in phase 2.
    """
    for key in _NOTION_SOURCE_KEYS:
        if key in input:
            try:
                return normalize_notion_id(input[key])
            except TargetError:
                return None
    return None
