"""Provenance of staging resources (D-043).

A write in staging passes only if its destinations are inside the sandbox: fixed ids of
``sandbox.yaml`` (the Notion root and the calendar), Gmail labels under the sandbox label,
or resources this module observed. ``observe`` runs after a call and records the ids it
created or read inside the sandbox. It never records anything in production, and it
records nothing when a response cannot be read (fail closed).
"""

import re
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from jarvis.config.schemas import Sandbox
from jarvis.tools.model import FilterContext, Target, ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    GMAIL_SEARCH_THREADS,
    NOTION_CREATE_DATABASE,
    NOTION_CREATE_PAGES,
    NOTION_FETCH,
    NOTION_QUERY_DATA_SOURCES,
)
from jarvis.tools.responses import (
    calendar_event_id,
    gmail_search_ids,
    notion_ancestor_ids,
    notion_created_ids,
    notion_database_created,
    notion_fetched_database,
    notion_fetched_page_id,
    notion_query_rows,
)
from jarvis.tools.targets import (
    Extractor,
    TargetError,
    calendar_or_primary,
    normalize_notion_id,
    notion_create_parent,
    notion_query_source,
)


class ObservedResourceStore(Protocol):
    """What the provenance needs from the store (``ObservedResourcesRepository``)."""

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool: ...

    def has(self, resource_type: str, resource_id: str) -> bool: ...


def _event_ids(response: Any) -> list[str] | None:
    event_id = calendar_event_id(response)
    return None if event_id is None else [event_id]


# Creations that may register their new ids: tool -> (destination, response ids, type).
_CREATIONS: Mapping[str, tuple[Extractor, Callable[[Any], list[str] | None], str]] = {
    CALENDAR_CREATE_EVENT: (calendar_or_primary, _event_ids, "calendar_event"),
    NOTION_CREATE_PAGES: (notion_create_parent, notion_created_ids, "notion"),
}

# Search operators that could bring in threads outside the label: OR, NOT, groups.
_UNSAFE_QUERY = re.compile(r"\b(?:OR|NOT)\b|[(){}]", re.IGNORECASE)


class Provenance:
    def __init__(self, sandbox: Sandbox | None, observed: ObservedResourceStore) -> None:
        self._sandbox = sandbox
        self._observed = observed

    def is_sandbox(self, target: Target) -> bool:
        """True if the destination is inside the staging sandbox."""
        if target.kind == "local":
            return True  # Jarvis local tools (D-056) run inside the sandbox in staging.
        if target.kind == "workspace":
            return False
        if target.kind == "gmail_label_name":
            return self._is_sandbox_label(target.id)
        if self._is_fixed(target):
            return True
        return self._observed.has(target.kind, target.id)

    def observe(self, call: ToolCall, response: Any, context: FilterContext) -> None:
        """Record the ids this call created or read inside the sandbox (staging only)."""
        if context.profile != "staging":
            return
        if call.name in _CREATIONS:
            self._observe_creation(call, response)
        elif call.name == NOTION_CREATE_DATABASE:
            self._observe_database_created(response)
        elif call.name == NOTION_FETCH:
            self._observe_notion_fetch(call, response)
        elif call.name == NOTION_QUERY_DATA_SOURCES:
            self._observe_notion_query(call, response)
        elif call.name == GMAIL_SEARCH_THREADS:
            self._observe_gmail_search(call, response)

    # ---- private ------------------------------------------------------------

    def _is_fixed(self, target: Target) -> bool:
        sandbox = self._sandbox
        if sandbox is None:
            return False
        if target.kind == "notion" and sandbox.notion_root is not None:
            try:
                return normalize_notion_id(sandbox.notion_root) == target.id
            except TargetError:
                return False
        if target.kind == "calendar":
            return sandbox.calendar_id is not None and target.id == sandbox.calendar_id
        return False

    def _is_sandbox_label(self, label: str) -> bool:
        if self._sandbox is None:
            return False
        prefix = f"{self._sandbox.gmail_label}/"
        return label.startswith(prefix) and len(label) > len(prefix)

    def _observe_creation(self, call: ToolCall, response: Any) -> None:
        extract, parse, resource_type = _CREATIONS[call.name]
        try:
            destinations = extract(call.input)
        except TargetError:
            return
        if not destinations or not all(self.is_sandbox(target) for target in destinations):
            return
        for resource_id in parse(response) or []:
            self._observed.add(resource_type, resource_id, call.name)

    def _under_sandbox_root(self, ancestor_ids: tuple[str, ...]) -> bool:
        return any(self._is_fixed(Target("notion", ancestor)) for ancestor in ancestor_ids)

    def _observe_database_created(self, response: Any) -> None:
        """A new base and its data source are sandbox when the ancestor-path reaches the root."""
        created = notion_database_created(response)
        if created is None or not self._under_sandbox_root(created.ancestor_ids):
            return
        self._observed.add("notion", created.database_id, NOTION_CREATE_DATABASE)
        self._observed.add("notion", created.data_source_id, NOTION_CREATE_DATABASE)

    def _observe_notion_fetch(self, call: ToolCall, response: Any) -> None:
        """A fetched page or database is sandbox when its ancestor-path reaches the root.

        A page registers only itself. A database registers its base and the data sources
        inside its ``<data-sources>`` block. A data source has no ancestor-path: nothing.
        """
        database = notion_fetched_database(response)
        if database is not None:
            if self._under_sandbox_root(database.ancestor_ids):
                self._observed.add("notion", database.database_id, call.name)
                for data_source_id in database.data_source_ids:
                    self._observed.add("notion", data_source_id, call.name)
            return
        page_id = notion_fetched_page_id(response)
        ancestors = notion_ancestor_ids(response)
        if page_id is None or ancestors is None or not self._under_sandbox_root(ancestors):
            return
        self._observed.add("notion", page_id, call.name)

    def _observe_notion_query(self, call: ToolCall, response: Any) -> None:
        """Rows of a data source already observed inside the sandbox, identified by url."""
        source = notion_query_source(call.input)
        if source is None or not self.is_sandbox(Target("notion", source)):
            return
        for row in notion_query_rows(response) or ():
            self._observed.add("notion", row.id, call.name)

    def _observe_gmail_search(self, call: ToolCall, response: Any) -> None:
        query = call.input.get("query")
        if not isinstance(query, str) or not self._scoped_to_sandbox_label(query):
            return
        parsed = gmail_search_ids(response)
        if parsed is None:
            return
        thread_ids, message_ids = parsed
        for thread_id in thread_ids:
            self._observed.add("gmail_thread", thread_id, call.name)
        for message_id in message_ids:
            self._observed.add("gmail_message", message_id, call.name)

    def _scoped_to_sandbox_label(self, query: str) -> bool:
        if self._sandbox is None:
            return False
        label = re.escape(self._sandbox.gmail_label)
        if re.search(rf"(?:^|\s)label:{label}(?=\s|$)", query, re.IGNORECASE) is None:
            return False
        return _UNSAFE_QUERY.search(query) is None
