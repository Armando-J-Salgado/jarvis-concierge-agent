"""A Gmail message as Jarvis reads it (plan phase 4, § 1.3). Frozen, and it never keeps the body.

Gmail has no category field: the category is one of the ``CATEGORY_*`` labels. The unread state
is ``UNREAD`` and being in the inbox is ``INBOX``.
"""

from dataclasses import dataclass
from datetime import datetime

UNREAD = "UNREAD"
INBOX = "INBOX"
CATEGORY_PREFIX = "CATEGORY_"
SNIPPET_MAX_LENGTH = 300

# Gmail's own labels. Jarvis never writes them, and a rule cannot name one (D-078).
SYSTEM_LABELS = frozenset(
    {
        "INBOX",
        "UNREAD",
        "TRASH",
        "SPAM",
        "DRAFT",
        "SENT",
        "STARRED",
        "IMPORTANT",
        "CHAT",
    }
)


def is_system_label(name: str) -> bool:
    """True for Gmail's own labels and the ``CATEGORY_*`` ones (not for user labels)."""
    upper = name.strip().upper()
    return upper in SYSTEM_LABELS or upper.startswith(CATEGORY_PREFIX)


@dataclass(frozen=True)
class MailMessage:
    id: str
    thread_id: str
    sender: str
    sender_domain: str
    display_name: str
    subject: str
    snippet: str
    date: datetime
    label_ids: tuple[str, ...]

    @property
    def unread(self) -> bool:
        return UNREAD in self.label_ids

    @property
    def in_inbox(self) -> bool:
        return INBOX in self.label_ids

    @property
    def category(self) -> str | None:
        return next((label for label in self.label_ids if label.startswith(CATEGORY_PREFIX)), None)
