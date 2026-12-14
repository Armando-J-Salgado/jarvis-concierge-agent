"""Global prohibitions (D-037). Rejected in every profile, context and release.

Each entry carries a label, informational only: ``permanent`` (sending and drafts, never
released) or ``v1`` (out of scope for v1; opening one needs a new decision). The
behaviour is the same for both.

``PROHIBITED_TOOL_NAMES`` is the explicit list of full names, for the SDK's
``disallowed_tools`` (D-031). Connector families that are prohibited whole are only
matched by prefix (``PROHIBITED_PREFIXES``) because their tool names are not known in
advance.
"""

from collections.abc import Mapping
from typing import Final, Literal

from jarvis.tools.names import CALENDAR_PREFIX, GMAIL_PREFIX, NOTION_PREFIX

ProhibitionLabel = Literal["permanent", "v1"]

_PROHIBITED_NAMES: Final[Mapping[str, ProhibitionLabel]] = {
    # Gmail: sending, replying and drafts (permanent), then the rest (v1).
    f"{GMAIL_PREFIX}send_message": "permanent",
    f"{GMAIL_PREFIX}reply": "permanent",
    f"{GMAIL_PREFIX}forward": "permanent",
    f"{GMAIL_PREFIX}create_draft": "permanent",
    f"{GMAIL_PREFIX}update_draft": "permanent",
    f"{GMAIL_PREFIX}delete_draft": "permanent",
    f"{GMAIL_PREFIX}mark_message_spam": "v1",
    f"{GMAIL_PREFIX}mark_thread_spam": "v1",
    f"{GMAIL_PREFIX}delete_label": "v1",
    f"{GMAIL_PREFIX}update_label": "v1",
    f"{GMAIL_PREFIX}download_gmail_attachment": "v1",
    # Calendar: replies to other people.
    f"{CALENDAR_PREFIX}respond_to_event": "v1",
    # Notion: comments, memory and skills.
    f"{NOTION_PREFIX}notion-create-comment": "v1",
    f"{NOTION_PREFIX}notion-update-comment": "v1",
    f"{NOTION_PREFIX}notion-delete-comment": "v1",
    f"{NOTION_PREFIX}notion-get-comments": "v1",
    f"{NOTION_PREFIX}notion-set-discussion-resolved": "v1",
    f"{NOTION_PREFIX}notion-set-comment-reaction": "v1",
    f"{NOTION_PREFIX}notion-memory-search": "v1",
    f"{NOTION_PREFIX}notion-convert-page-to-skill": "v1",
    f"{NOTION_PREFIX}notion-download-skill": "v1",
    f"{NOTION_PREFIX}notion-upload-skill": "v1",
    f"{NOTION_PREFIX}notion-update-skill-settings": "v1",
    f"{NOTION_PREFIX}notion-get-enabled-skills": "v1",
}

PROHIBITED_TOOL_NAMES: Final[tuple[str, ...]] = tuple(_PROHIBITED_NAMES)

PROHIBITED_PREFIXES: Final[tuple[tuple[str, ProhibitionLabel], ...]] = (
    ("mcp__claude_ai_Google_Docs__", "v1"),
    ("mcp__claude_ai_Google_Sheets__", "v1"),
    ("mcp__claude_ai_Google_Drive__", "v1"),
    ("mcp__claude_ai_Claude_Docs__", "v1"),
    (f"{NOTION_PREFIX}notion-calendar-", "v1"),
)


def prohibition_label(name: str) -> ProhibitionLabel | None:
    """Label of the prohibition that covers ``name``, or None if it is not prohibited."""
    if name in _PROHIBITED_NAMES:
        return _PROHIBITED_NAMES[name]
    for prefix, label in PROHIBITED_PREFIXES:
        if name.startswith(prefix):
            return label
    return None
