"""Provenance of the resources each profile may write (D-043, D-064).

A write in staging passes only if its destinations are inside the sandbox: fixed ids of
``sandbox.yaml`` (the Notion root and the calendar), Gmail labels under the sandbox label,
or resources this module observed. In production (D-064) a released Notion write passes only
if its destinations are inside the tree of the production root (``root_page_id`` of its
``fuentes-notion``), by the same observation rules. Each profile has its own root and its own
store: an id observed in one profile never counts in the other.

``observe`` runs after a call and records the ids it created or read inside the profile's
root. Production records only Notion tools. Nothing is recorded when a response cannot be read
(fail closed).
"""

import re
from collections.abc import Callable, Mapping
from typing import Any, Protocol

from jarvis.config.schemas import Sandbox
from jarvis.mail.passes import MailPass, MailPasses
from jarvis.tools.model import FilterContext, Profile, Target, ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    GMAIL_GET_MESSAGE,
    GMAIL_LIST_LABELS,
    GMAIL_SEARCH_THREADS,
    NOTION_CREATE_DATABASE,
    NOTION_CREATE_PAGES,
    NOTION_FETCH,
    NOTION_QUERY_DATA_SOURCES,
)
from jarvis.tools.responses import (
    calendar_event_id,
    gmail_labels,
    gmail_message_metadata,
    gmail_messages_read,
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

# Production observes Notion tools (D-064) and, while a mail pass is open, the Gmail reads of that
# pass (D-079, D-086, in both profiles). Calendar and the sandbox Gmail search stay staging-only.
_NOTION_TOOLS = frozenset(
    {NOTION_CREATE_PAGES, NOTION_CREATE_DATABASE, NOTION_FETCH, NOTION_QUERY_DATA_SOURCES}
)
_MAIL_PASS_READS = frozenset({GMAIL_SEARCH_THREADS, GMAIL_GET_MESSAGE, GMAIL_LIST_LABELS})


def _normalized_root(value: str | None) -> str | None:
    """The 32-hex id of a root page, or None when it is missing or malformed (fail closed)."""
    if value is None:
        return None
    try:
        return normalize_notion_id(value)
    except TargetError:
        return None


class Provenance:
    def __init__(
        self,
        sandbox: Sandbox | None,
        observed: ObservedResourceStore,
        *,
        production_root: str | None = None,
        production_observed: ObservedResourceStore | None = None,
        mail_passes: MailPasses | None = None,
    ) -> None:
        self._sandbox = sandbox
        self._observed = observed
        self._mail_passes = mail_passes
        self._roots: dict[Profile, str | None] = {
            "staging": _normalized_root(sandbox.notion_root if sandbox is not None else None),
            "production": _normalized_root(production_root),
        }
        self._stores: dict[Profile, ObservedResourceStore | None] = {
            "staging": observed,
            "production": production_observed,
        }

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

    def open_mail_pass(self) -> MailPass | None:
        """The open mail pass (D-079), or None when no triage pass is running."""
        return None if self._mail_passes is None else self._mail_passes.current()

    def is_production_destination(self, target: Target) -> bool:
        """True if a Notion destination is inside the production tree (D-064).

        Local destinations pass (they only queue changes, D-056). A workspace destination, or any
        other kind, is outside the tree. Without a valid root nothing Notion counts. A Notion id
        counts when it is the root or was observed in production.
        """
        if target.kind == "local":
            return True
        root = self._roots["production"]
        if target.kind != "notion" or root is None:
            return False  # no valid root (no fuentes-notion): every Notion write is refused
        if root == target.id:
            return True
        store = self._stores["production"]
        return store is not None and store.has("notion", target.id)

    def observe(self, call: ToolCall, response: Any, context: FilterContext) -> None:
        """Record the ids this call created or read inside the profile's root (D-043, D-064)."""
        profile = context.profile
        if profile not in self._stores:
            return
        if profile == "production" and call.name not in _NOTION_TOOLS | _MAIL_PASS_READS:
            return
        if call.name in _CREATIONS:
            self._observe_creation(call, response, profile)
        elif call.name == NOTION_CREATE_DATABASE:
            self._observe_database_created(response, profile)
        elif call.name == NOTION_FETCH:
            self._observe_notion_fetch(call, response, profile)
        elif call.name == NOTION_QUERY_DATA_SOURCES:
            self._observe_notion_query(call, response, profile)
        elif call.name == GMAIL_SEARCH_THREADS and profile == "staging":
            self._observe_gmail_search(call, response)
        if call.name in _MAIL_PASS_READS:
            # The reads of an open mail pass fill it in both profiles (D-079). In staging the
            # pass keeps the label photo of each message, so a chat trash stays undoable (D-086).
            self._observe_mail_pass_read(call, response)

    # ---- private ------------------------------------------------------------

    def _is_fixed(self, target: Target) -> bool:
        sandbox = self._sandbox
        if sandbox is None:
            return False
        if target.kind == "notion":
            return self._roots["staging"] == target.id
        if target.kind == "calendar":
            return sandbox.calendar_id is not None and target.id == sandbox.calendar_id
        return False

    def _inside(self, target: Target, profile: Profile) -> bool:
        """Whether a destination is inside the root of ``profile``."""
        if profile == "staging":
            return self.is_sandbox(target)
        return self.is_production_destination(target)

    def _add(self, profile: Profile, resource_type: str, resource_id: str, source: str) -> None:
        store = self._stores[profile]
        if store is not None:
            store.add(resource_type, resource_id, source)

    def _is_sandbox_label(self, label: str) -> bool:
        if self._sandbox is None:
            return False
        prefix = f"{self._sandbox.gmail_label}/"
        return label.startswith(prefix) and len(label) > len(prefix)

    def _observe_creation(self, call: ToolCall, response: Any, profile: Profile) -> None:
        extract, parse, resource_type = _CREATIONS[call.name]
        try:
            destinations = extract(call.input)
        except TargetError:
            return
        if not destinations or not all(self._inside(target, profile) for target in destinations):
            return
        for resource_id in parse(response) or []:
            self._add(profile, resource_type, resource_id, call.name)

    def _under_root(self, ancestor_ids: tuple[str, ...], profile: Profile) -> bool:
        root = self._roots[profile]
        return root is not None and root in ancestor_ids

    def _observe_database_created(self, response: Any, profile: Profile) -> None:
        """A new base and its data source are inside when the ancestor-path reaches the root."""
        created = notion_database_created(response)
        if created is None or not self._under_root(created.ancestor_ids, profile):
            return
        self._add(profile, "notion", created.database_id, NOTION_CREATE_DATABASE)
        self._add(profile, "notion", created.data_source_id, NOTION_CREATE_DATABASE)

    def _observe_notion_fetch(self, call: ToolCall, response: Any, profile: Profile) -> None:
        """A fetched page or database is inside when its ancestor-path reaches the root.

        A page registers only itself. A database registers its base and the data sources
        inside its ``<data-sources>`` block. A data source has no ancestor-path: nothing.
        """
        database = notion_fetched_database(response)
        if database is not None:
            if self._under_root(database.ancestor_ids, profile):
                self._add(profile, "notion", database.database_id, call.name)
                for data_source_id in database.data_source_ids:
                    self._add(profile, "notion", data_source_id, call.name)
            return
        page_id = notion_fetched_page_id(response)
        ancestors = notion_ancestor_ids(response)
        if page_id is None or ancestors is None or not self._under_root(ancestors, profile):
            return
        self._add(profile, "notion", page_id, call.name)

    def _observe_notion_query(self, call: ToolCall, response: Any, profile: Profile) -> None:
        """Rows of a data source already observed inside the root, identified by url."""
        source = notion_query_source(call.input)
        if source is None or not self._inside(Target("notion", source), profile):
            return
        for row in notion_query_rows(response) or ():
            self._add(profile, "notion", row.id, call.name)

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

    def _observe_mail_pass_read(self, call: ToolCall, response: Any) -> None:
        """Feed the open pass with what this read returned (D-079). With no open pass, nothing."""
        mail_pass = self.open_mail_pass()
        if mail_pass is None:
            return
        if call.name == GMAIL_SEARCH_THREADS:
            read = gmail_messages_read(response)
            if read is not None:
                mail_pass.observe(read.messages)
        elif call.name == GMAIL_GET_MESSAGE:
            message = gmail_message_metadata(response)
            if message is not None:
                mail_pass.observe([message])
        else:
            mail_pass.resolve_labels(gmail_labels(response))

    def _scoped_to_sandbox_label(self, query: str) -> bool:
        if self._sandbox is None:
            return False
        label = re.escape(self._sandbox.gmail_label)
        if re.search(rf"(?:^|\s)label:{label}(?=\s|$)", query, re.IGNORECASE) is None:
            return False
        return _UNSAFE_QUERY.search(query) is None
