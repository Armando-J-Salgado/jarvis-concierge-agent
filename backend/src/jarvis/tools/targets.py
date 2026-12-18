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
LOCAL_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,128}")
LABEL_NAME_MAX = 256

_HEX32 = re.compile(r"[0-9a-f]{32}")
_DASHED_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_TRAILING_ID = re.compile(
    r"(?:^|[-/])([0-9a-f]{32}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)
_NOTION_PARENT_KEYS = ("page_id", "database_id", "data_source_id", "teamspace_id")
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

    No parent, the string ``"memory"``, a ``teamspace_id`` parent and ``creation_mode: "draft"``
    all create the page outside the sandbox, so they are the workspace.
    """
    parent = input.get("parent")
    if parent is None or parent == "memory" or input.get("creation_mode") == "draft":
        return [WORKSPACE]
    if isinstance(parent, Mapping) and "teamspace_id" in parent:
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


_VIEW_CONTAINERS = ("database_id", "parent_page_id", "dashboard_view_id")


def notion_view_destination(input: Mapping[str, Any]) -> list[Target]:
    """Destination of ``notion-create-view``: exactly one of ``database_id`` or ``parent_page_id``.

    ``dashboard_view_id`` (or any second container) does not name a destination: it is refused.
    """
    given = [key for key in _VIEW_CONTAINERS if input.get(key) is not None]
    if len(given) != 1 or given[0] == "dashboard_view_id":
        raise TargetError("a view needs exactly one page or database container")
    return [Target("notion", normalize_notion_id(input[given[0]]))]


def notion_move_destinations(input: Mapping[str, Any]) -> list[Target]:
    """Destinations of ``notion-move-pages``: every moved item and the new parent."""
    items = notion_id_list("page_or_database_ids")(input)
    new_parent = input.get("new_parent")
    if new_parent == "workspace" or (
        isinstance(new_parent, Mapping) and new_parent.get("type") == "workspace"
    ):
        return [*items, WORKSPACE]
    return [*items, _parent_target(new_parent)]


_PATH_ID = re.compile(r"(?:^|[/-])([0-9a-f]{32})$")
_VIEW_PARAM = "v"


def notion_view_url_ids(view_url: str) -> tuple[str, str] | None:
    """``(database id, view id)`` of a Notion view URL, or None (D-060).

    The database is the 32-digit id at the end of the path (``https://app.notion.com/p/<db>``),
    and the view is the 32-digit ``v`` query value (``?v=<view>``). Anything else is None.
    """
    parts = urlsplit(view_url.strip().lower())
    host = parts.hostname or ""
    if parts.scheme != "https" or (host not in _NOTION_HOSTS and not host.endswith(".notion.so")):
        return None
    path = _PATH_ID.search(parts.path.rstrip("/"))
    views = parse_qs(parts.query).get(_VIEW_PARAM)
    if path is None or not views or _HEX32.fullmatch(views[0]) is None:
        return None
    return path.group(1), views[0]


def notion_query_source(input: Mapping[str, Any]) -> str | None:
    """Data source id of a ``notion-query-data-sources`` call, or None (D-043, plan § 1.4).

    ``rows`` with one ``data_source_url`` names that source. ``view`` names the database of its
    ``view_url`` (D-060). ``sql``, several sources and unknown shapes give None, so the read
    registers nothing.
    """
    data = input.get("data")
    if isinstance(data, Mapping) and data.get("mode") == "view":
        view_url = data.get("view_url")
        ids = notion_view_url_ids(view_url) if isinstance(view_url, str) else None
        return ids[0] if ids is not None else None
    if not isinstance(data, Mapping) or data.get("mode") != "rows":
        return None
    if "data_source_urls" in data:
        return None
    url = data.get("data_source_url")
    if not isinstance(url, str):
        return None
    try:
        return normalize_notion_id(url)
    except TargetError:
        return None


def local_field(key: str) -> Extractor:
    """Extractor for a local identifier, such as ``todo_id``. Local targets are D-056 tools."""

    def extract(input: Mapping[str, Any]) -> list[Target]:
        return [Target("local", _required_str(input, key, LOCAL_ID_PATTERN))]

    return extract


def local_fixed(identifier: str) -> Extractor:
    """Extractor for a local tool whose destination is one fixed local resource."""

    def extract(input: Mapping[str, Any]) -> list[Target]:
        return [Target("local", identifier)]

    return extract
