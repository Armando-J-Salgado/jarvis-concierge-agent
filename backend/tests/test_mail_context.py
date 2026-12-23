"""The context of a mail write (plan phase 4, D-091): the verb, the sender, the subject and the
reason of the decision, as the actions panel shows them. Pure: no connector, no store."""

from dataclasses import replace

from support_mail import mail_message

from jarvis.mail.context import answer_context, category_name, write_context
from jarvis.mail.model import CATEGORY_PREFIX, MailMessage
from jarvis.mail.plan import Decision, PlannedWrite, planned_writes
from jarvis.tools.model import ToolCall
from jarvis.tools.names import GMAIL_LABEL_MESSAGE, GMAIL_TRASH_MESSAGE

PROMOTIONS = CATEGORY_PREFIX + "PROMOTIONS"
SOCIAL = CATEGORY_PREFIX + "SOCIAL"


def _message(labels: tuple[str, ...], display_name: str = "PedidosYa") -> MailMessage:
    return replace(
        mail_message("m1", labels),
        display_name=display_name,
        sender="no-reply@pedidosya.example",
        subject="¿Regalo de último momento?",
    )


def _trash(decision: Decision) -> PlannedWrite:
    writes, _ = planned_writes(decision, {})
    return next(write for write in writes if write.kind == "trash")


def test_a_trash_by_the_promotions_shortcut_says_promotions() -> None:
    message = _message(("INBOX", "UNREAD", PROMOTIONS))
    decision = Decision(message, "junk", "category", ())

    context = write_context(decision, _trash(decision))

    assert context.verb == "Moved to trash"
    assert context.sender == "PedidosYa"
    assert context.subject == "¿Regalo de último momento?"
    assert context.reason == "Promotions"


def test_a_trash_by_the_second_signal_says_the_category_too() -> None:
    message = _message(("INBOX", "UNREAD", PROMOTIONS))
    decision = Decision(message, "junk", "model", ())

    assert write_context(decision, _trash(decision)).reason == "Promotions"


def test_a_trash_by_a_junk_rule_says_junk_rule() -> None:
    message = _message(("INBOX", "UNREAD"))
    decision = Decision(message, "junk", "rule", ())

    assert write_context(decision, _trash(decision)).reason == "junk rule"


def test_a_read_by_the_model_says_its_class() -> None:
    message = _message(("INBOX", "UNREAD"), display_name="LinkedIn")
    decision = Decision(message, "informational", "model", ())
    read = PlannedWrite(
        ToolCall(
            "mcp__claude_ai_Gmail__update_message_labels",
            {"messageId": "m1", "removeLabelIds": ["UNREAD"]},
        ),
        "read",
    )

    context = write_context(decision, read)

    assert context.verb == "Marked as read"
    assert context.sender == "LinkedIn"
    assert context.reason == "informational"


def test_a_read_of_the_social_category_says_social() -> None:
    message = _message(("INBOX", "UNREAD", SOCIAL))
    decision = Decision(message, "informational", "category", ())
    read = PlannedWrite(
        ToolCall(
            "mcp__claude_ai_Gmail__update_message_labels",
            {"messageId": "m1", "removeLabelIds": ["UNREAD"]},
        ),
        "read",
    )

    assert write_context(decision, read).reason == "Social"


def test_an_own_label_says_its_name_and_its_reason_is_the_label_rule() -> None:
    message = _message(("INBOX", "UNREAD"))
    decision = Decision(message, "important", "rule", ("ESEN",))
    label = PlannedWrite(
        ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "m1", "labelIds": ["Label_9"]}),
        "label",
        "ESEN",
    )

    context = write_context(decision, label)

    assert context.verb == "Labeled ESEN"
    assert context.reason == "label rule"


def test_an_answer_says_the_answer_it_was_given() -> None:
    message = _message(("INBOX", "UNREAD"))
    call = ToolCall(GMAIL_TRASH_MESSAGE, {"messageId": "m1"})

    context = answer_context(message, call, "junk")

    assert context.verb == "Moved to trash"
    assert context.reason == "answered: junk"


def test_category_names_are_the_panel_words() -> None:
    assert category_name(PROMOTIONS) == "Promotions"
    assert category_name(CATEGORY_PREFIX + "PERSONAL") == "Primary"
    assert category_name(CATEGORY_PREFIX + "FORUMS") == "Forums"
    assert category_name(None) is None
