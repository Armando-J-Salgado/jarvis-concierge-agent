"""The text of a mail action (plan phase 4, D-091): the sender's name, the subject cut to 120
characters, and the verb of a Gmail write. Pure functions: nothing here reads a store or a
connector."""

from jarvis.actions.mail_context import (
    MAX_SUBJECT_LENGTH,
    NO_SUBJECT,
    clip_subject,
    mail_verb,
    sender_text,
)
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    GMAIL_LABEL_MESSAGE,
    GMAIL_TRASH_MESSAGE,
    GMAIL_UNTRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)


def test_the_sender_is_the_display_name_or_the_address_when_there_is_none() -> None:
    assert sender_text("PedidosYa", "no-reply@pedidosya.example") == "PedidosYa"
    assert sender_text("  ", "no-reply@pedidosya.example") == "no-reply@pedidosya.example"


def test_a_subject_is_collapsed_and_cut_to_120_characters() -> None:
    clipped = clip_subject("Hola\n\n   amigo  " + "x" * 300)

    assert clipped.startswith("Hola amigo xxx")
    assert len(clipped) == MAX_SUBJECT_LENGTH
    assert clipped.endswith("…")


def test_a_short_subject_is_kept_as_it_is_and_a_blank_one_says_so() -> None:
    assert clip_subject("<b>Factura</b>") == "<b>Factura</b>"
    assert clip_subject("   ") == NO_SUBJECT


def test_the_verb_of_each_gmail_write() -> None:
    trash = ToolCall(GMAIL_TRASH_MESSAGE, {"messageId": "m1"})
    restore = ToolCall(GMAIL_UNTRASH_MESSAGE, {"messageId": "m1"})
    read = ToolCall(GMAIL_UPDATE_MESSAGE_LABELS, {"messageId": "m1", "removeLabelIds": ["UNREAD"]})
    label = ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "m1", "labelIds": ["Label_1"]})

    assert mail_verb(trash) == "Moved to trash"
    assert mail_verb(restore) == "Restored from trash"
    assert mail_verb(read) == "Marked as read"
    assert mail_verb(label) == "Added a label"


def test_a_call_that_is_not_a_mail_write_has_no_mail_verb() -> None:
    assert mail_verb(ToolCall("mcp__claude_ai_Notion__notion-update-page", {})) is None
