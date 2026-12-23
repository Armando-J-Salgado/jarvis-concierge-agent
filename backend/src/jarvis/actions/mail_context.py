"""The text of a mail action (plan phase 4, D-091): who the mail was from, what it was about, and
what Jarvis did with it.

The sender and the subject come from the mail read of the same pass (``MailMessage``), never from
the model. They are stored in the local base and shown as plain text; they never go to the logs.
Pure functions: nothing here reads a store or calls a connector.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    GMAIL_LABEL_MESSAGE,
    GMAIL_TRASH_MESSAGE,
    GMAIL_UNTRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)

MAX_SUBJECT_LENGTH = 120
NO_SUBJECT = "(no subject)"
ELLIPSIS = "…"
UNREAD = "UNREAD"
INBOX = "INBOX"


@dataclass(frozen=True)
class MailContext:
    """What a mail write says about its message. ``verb`` is the action's description; ``reason``
    is the class and origin of the decision (for example ``Promotions``, ``junk rule`` or
    ``answered: junk``), or None when the write has no decision (a chat order)."""

    verb: str
    sender: str
    subject: str
    reason: str | None = None


def sender_text(display_name: str, address: str) -> str:
    """The name the sender shows, or its address when it shows none."""
    name = " ".join(display_name.split())
    return name if name else address


def clip_subject(subject: str) -> str:
    """The subject with its spaces collapsed, cut to ``MAX_SUBJECT_LENGTH`` characters (the cut
    ends in an ellipsis). A blank subject reads as ``NO_SUBJECT``."""
    cleaned = " ".join(subject.split())
    if not cleaned:
        return NO_SUBJECT
    if len(cleaned) <= MAX_SUBJECT_LENGTH:
        return cleaned
    return cleaned[: MAX_SUBJECT_LENGTH - len(ELLIPSIS)].rstrip() + ELLIPSIS


def mail_verb(call: ToolCall) -> str | None:
    """The verb of a Gmail write, in the words of the panel. None for any other call."""
    tool_input = call.input
    if call.name == GMAIL_TRASH_MESSAGE:
        return "Moved to trash"
    if call.name == GMAIL_UNTRASH_MESSAGE:
        return "Restored from trash"
    if call.name == GMAIL_LABEL_MESSAGE:
        return "Added a label"
    if call.name == GMAIL_UPDATE_MESSAGE_LABELS:
        if UNREAD in _labels(tool_input, "removeLabelIds"):
            return "Marked as read"
        if UNREAD in _labels(tool_input, "addLabelIds"):
            return "Marked as unread"
        if INBOX in _labels(tool_input, "addLabelIds"):
            return "Moved to inbox"
        return "Changed the labels"
    return None


def _labels(tool_input: Mapping[str, Any], key: str) -> list[Any]:
    value = tool_input.get(key)
    return value if isinstance(value, list) else []
