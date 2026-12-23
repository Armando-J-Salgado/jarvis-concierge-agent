"""Declarative catalog of the tools the brain may use (D-041).

Each entry is a row: name, capability, kind, destination extractor (writes only), guard
(conditional rules), and inverse (undo, D-049). The rules live in ``guards.py``,
``targets.py`` and ``inverses.py``; this file only assembles them. Adding a tool means a
plan or decision first, and updating the table in ``tests/test_tools_catalog.py``.

Names are the ones the SDK reports (D-033). A tool not listed here is rejected.
"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from jarvis.tools.guards import (
    Guard,
    calendar_create_guard,
    calendar_proposal_guard,
    calendar_update_guard,
    combined,
    delete_event_guard,
    exact_only_guard,
    mail_inbox_guard,
    notion_create_pages_guard,
    notion_update_data_source_guard,
    notion_update_page_guard,
    system_label_guard,
)
from jarvis.tools.inverses import (
    Inverse,
    PassInverse,
    calendar_create_event_inverse,
    calendar_update_event_inverse,
    copy_inverse,
    mail_trash_inverse,
    notion_create_inverse,
    notion_delete_inverse,
    swap_label_lists_inverse,
)
from jarvis.tools.model import Capability, Kind, ToolCall
from jarvis.tools.names import (
    CALENDAR_PREFIX,
    EVENT_PROPOSE,
    GMAIL_LABEL_MESSAGE,
    GMAIL_PREFIX,
    GMAIL_UNLABEL_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
    MAIL_CLASSES,
    MAIL_READ,
    MAIL_RULE_PROPOSE,
    MAIL_TRIAGE,
    NEWS_READ,
    NEWS_REFRESH,
    NOTION_DELETE_DATABASES,
    NOTION_DELETE_PAGES,
    NOTION_PREFIX,
    NOTION_RESTORE_PAGES,
    PROJECT_CREATE,
    PROJECT_FINISH,
    SUMMARY_RUN,
    TODO_SET_STATUS,
    TODOS_LIST,
    TODOS_REFRESH,
)
from jarvis.tools.photos import EventPhoto
from jarvis.tools.targets import (
    Extractor,
    calendar_or_primary,
    gmail_label_name,
    gmail_message,
    gmail_thread,
    local_field,
    local_fixed,
    notion_create_parent,
    notion_database_parent,
    notion_field,
    notion_id_list,
    notion_move_destinations,
    notion_view_destination,
)

# The inverse of a call that needs the photo of the event taken before it (D-068).
PhotoInverse = Callable[[Mapping[str, Any], EventPhoto | None], ToolCall | None]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    capability: Capability
    kind: Kind
    targets: Extractor | None = None
    inverse: Inverse | None = None
    guard: Guard | None = None
    photo_inverse: PhotoInverse | None = None
    pass_inverse: PassInverse | None = None


def index_specs(specs: Iterable[ToolSpec]) -> Mapping[str, ToolSpec]:
    """Index the specs by name. A duplicate name is a programming error."""
    index: dict[str, ToolSpec] = {}
    for spec in specs:
        if spec.name in index:
            raise ValueError(f"tool declared twice: {spec.name}")
        index[spec.name] = spec
    return index


def _reads(capability: Capability, prefix: str, names: Iterable[str]) -> list[ToolSpec]:
    return [ToolSpec(prefix + name, capability, Kind.READ) for name in names]


_GMAIL_MESSAGE_LABELS = {"messageId": "messageId", "labelIds": "labelIds"}
_GMAIL_THREAD_LABELS = {"threadId": "threadId", "labelIds": "labelIds"}

CATALOG: Mapping[str, ToolSpec] = index_specs(
    [
        # ---- Gmail -----------------------------------------------------------
        *_reads(
            Capability.MAIL,
            GMAIL_PREFIX,
            ("search_threads", "get_thread", "get_message", "list_labels"),
        ),
        ToolSpec(
            GMAIL_LABEL_MESSAGE,
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_message,
            inverse=copy_inverse(GMAIL_UNLABEL_MESSAGE, _GMAIL_MESSAGE_LABELS),
            guard=system_label_guard("labelIds"),
        ),
        ToolSpec(
            GMAIL_UNLABEL_MESSAGE,
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_message,
            inverse=copy_inverse(GMAIL_LABEL_MESSAGE, _GMAIL_MESSAGE_LABELS),
            guard=system_label_guard("labelIds"),
        ),
        ToolSpec(
            GMAIL_PREFIX + "label_thread",
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_thread,
            inverse=copy_inverse(GMAIL_PREFIX + "unlabel_thread", _GMAIL_THREAD_LABELS),
            guard=system_label_guard("labelIds"),
        ),
        ToolSpec(
            GMAIL_PREFIX + "unlabel_thread",
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_thread,
            inverse=copy_inverse(GMAIL_PREFIX + "label_thread", _GMAIL_THREAD_LABELS),
            guard=system_label_guard("labelIds"),
        ),
        ToolSpec(
            GMAIL_UPDATE_MESSAGE_LABELS,
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_message,
            inverse=swap_label_lists_inverse,
            guard=combined(system_label_guard("addLabelIds", "removeLabelIds"), mail_inbox_guard),
        ),
        # Its inverse needs the labels the mail pass read before the trash (D-085): see inverses.py.
        ToolSpec(
            GMAIL_PREFIX + "trash_message",
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_message,
            pass_inverse=mail_trash_inverse,
        ),
        ToolSpec(
            GMAIL_PREFIX + "untrash_message",
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_message,
            inverse=copy_inverse(GMAIL_PREFIX + "trash_message", {"messageId": "messageId"}),
        ),
        ToolSpec(
            GMAIL_PREFIX + "trash_thread",
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_thread,
            inverse=copy_inverse(GMAIL_PREFIX + "untrash_thread", {"threadId": "threadId"}),
        ),
        ToolSpec(
            GMAIL_PREFIX + "untrash_thread",
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_thread,
            inverse=copy_inverse(GMAIL_PREFIX + "trash_thread", {"threadId": "threadId"}),
        ),
        ToolSpec(
            GMAIL_PREFIX + "create_label",
            Capability.MAIL,
            Kind.WRITE,
            targets=gmail_label_name,
        ),
        # ---- Calendar --------------------------------------------------------
        *_reads(
            Capability.CALENDAR,
            CALENDAR_PREFIX,
            ("list_calendars", "list_events", "get_event", "search_events", "suggest_time"),
        ),
        ToolSpec(
            CALENDAR_PREFIX + "create_event",
            Capability.CALENDAR,
            Kind.WRITE,
            targets=calendar_or_primary,
            inverse=calendar_create_event_inverse,
            guard=calendar_create_guard,
        ),
        ToolSpec(
            CALENDAR_PREFIX + "update_event",
            Capability.CALENDAR,
            Kind.WRITE,
            targets=calendar_or_primary,
            photo_inverse=calendar_update_event_inverse,
            guard=calendar_update_guard,
        ),
        ToolSpec(
            CALENDAR_PREFIX + "delete_event",
            Capability.CALENDAR,
            Kind.DELETE,
            targets=calendar_or_primary,
            guard=delete_event_guard,
        ),
        # Registers a proposal of a create_event with guests (D-052). It calls no connector; its
        # destination and capability are the creation's, so the same profile rules apply.
        ToolSpec(
            EVENT_PROPOSE,
            Capability.CALENDAR,
            Kind.WRITE,
            targets=calendar_or_primary,
            guard=calendar_proposal_guard,
        ),
        # ---- Notion ----------------------------------------------------------
        *_reads(
            Capability.TODOS_NOTION,
            NOTION_PREFIX,
            (
                "notion-search",
                "notion-fetch",
                "notion-query-data-sources",
                "notion-get-self",
                "notion-get-users",
                "notion-get-teams",
                "notion-list-pages",
                "notion-get-async-task",
            ),
        ),
        ToolSpec(
            NOTION_PREFIX + "notion-create-pages",
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=notion_create_parent,
            inverse=notion_create_inverse,
            guard=notion_create_pages_guard,
        ),
        ToolSpec(
            NOTION_PREFIX + "notion-update-page",
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=notion_field("page_id"),
            guard=notion_update_page_guard,
        ),
        ToolSpec(
            NOTION_PREFIX + "notion-create-database",
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=notion_database_parent,
        ),
        ToolSpec(
            NOTION_PREFIX + "notion-update-data-source",
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=notion_field("data_source_id"),
            guard=notion_update_data_source_guard,
        ),
        ToolSpec(
            NOTION_PREFIX + "notion-create-view",
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=notion_view_destination,
        ),
        ToolSpec(
            NOTION_PREFIX + "notion-move-pages",
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=notion_move_destinations,
        ),
        ToolSpec(
            NOTION_DELETE_PAGES,
            Capability.TODOS_NOTION,
            Kind.DELETE,
            targets=notion_id_list("page_ids"),
            inverse=notion_delete_inverse,
            guard=exact_only_guard("deleting Notion pages needs an authorized call"),
        ),
        ToolSpec(
            NOTION_DELETE_DATABASES,
            Capability.TODOS_NOTION,
            Kind.DELETE,
            targets=notion_id_list("database_ids"),
            inverse=copy_inverse(NOTION_RESTORE_PAGES, {"database_ids": "page_ids"}),
            guard=exact_only_guard("deleting Notion databases needs an authorized call"),
        ),
        ToolSpec(
            NOTION_RESTORE_PAGES,
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=notion_id_list("page_ids"),
        ),
        # ---- Jarvis local tools (D-056) --------------------------------------
        ToolSpec(TODOS_LIST, Capability.TODOS_NOTION, Kind.READ),
        ToolSpec(
            TODO_SET_STATUS,
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=local_field("todo_id"),
        ),
        # Only schedules a read of Notion: it writes nothing, so it is a read (D-057).
        ToolSpec(TODOS_REFRESH, Capability.TODOS_NOTION, Kind.READ),
        ToolSpec(
            PROJECT_CREATE,
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=local_fixed("projects"),
        ),
        ToolSpec(
            PROJECT_FINISH,
            Capability.TODOS_NOTION,
            Kind.WRITE,
            targets=local_field("project_id"),
        ),
        # News: the cache read and the Refresh schedule are local (no connector, no web), so they
        # are system tools and run in chat. The Refresh itself is a news batch (D-042, D-055).
        ToolSpec(NEWS_READ, Capability.SYSTEM, Kind.READ),
        ToolSpec(NEWS_REFRESH, Capability.SYSTEM, Kind.READ),
        # Mail triage (D-080, D-083): the classes are metadata only and write nothing in Gmail; the
        # read and the schedule are local. The writes of a pass are decided in code (mail/service).
        ToolSpec(MAIL_CLASSES, Capability.SYSTEM, Kind.READ),
        ToolSpec(MAIL_READ, Capability.SYSTEM, Kind.READ),
        ToolSpec(MAIL_TRIAGE, Capability.SYSTEM, Kind.READ),
        # A rule order (D-084, D-087): it writes a proposal only, never the file; chat only.
        ToolSpec(MAIL_RULE_PROPOSE, Capability.SYSTEM, Kind.READ),
        # The daily summary (D-095): a local schedule of the summary after the order. Its
        # wording (context summary) runs no tool, so this one never runs there.
        ToolSpec(SUMMARY_RUN, Capability.SYSTEM, Kind.READ),
        # ---- Integrated tools and web (D-042) --------------------------------
        ToolSpec("ToolSearch", Capability.SYSTEM, Kind.READ),
        ToolSpec("Skill", Capability.SYSTEM, Kind.READ),
        ToolSpec("WebSearch", Capability.NEWS, Kind.READ),
        ToolSpec("WebFetch", Capability.NEWS, Kind.READ),
    ]
)
