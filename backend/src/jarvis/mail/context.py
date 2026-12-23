"""The context of a mail action (plan phase 4, D-091): its verb, who the mail was from, what it was
about, and the reason of the decision that made the write.

The sender and the subject come from the message the pass read, and the reason from the decision
(``plan.Decision``): its class and its origin, which is a rule, the Gmail category (the shortcut of
D-089 or the second signal of D-081), or the model. Nothing here calls a connector or the model.
"""

from jarvis.actions.mail_context import MailContext, clip_subject, mail_verb, sender_text
from jarvis.mail.model import CATEGORY_PREFIX, MailMessage
from jarvis.mail.plan import Decision, PlannedWrite
from jarvis.tools.model import ToolCall

# The Gmail categories in the words of the panel. Gmail's "Personal" is the inbox's "Primary".
CATEGORY_NAMES: dict[str, str] = {
    "PROMOTIONS": "Promotions",
    "SOCIAL": "Social",
    "UPDATES": "Updates",
    "PERSONAL": "Primary",
}
LABEL_REASON = "label rule"
ANSWER_PREFIX = "answered: "


def write_context(decision: Decision, write: PlannedWrite) -> MailContext:
    """The context of one write of a pass or of a cleanup batch, from its decision."""
    message = decision.message
    verb = f"Labeled {write.label}" if write.kind == "label" and write.label else _verb(write.call)
    return MailContext(
        verb=verb,
        sender=sender_text(message.display_name, message.sender),
        subject=clip_subject(message.subject),
        reason=_reason(decision, write),
    )


def answer_context(message: MailMessage, call: ToolCall, answer: str) -> MailContext:
    """The context of a write that answers a question (D-082): the reason is the answer given."""
    return MailContext(
        verb=_verb(call),
        sender=sender_text(message.display_name, message.sender),
        subject=clip_subject(message.subject),
        reason=f"{ANSWER_PREFIX}{answer}",
    )


def category_name(category: str | None) -> str | None:
    """The panel's name of a Gmail ``CATEGORY_*`` label, or None when there is none."""
    if category is None:
        return None
    suffix = category.removeprefix(CATEGORY_PREFIX)
    return CATEGORY_NAMES.get(suffix, suffix.title())


def _verb(call: ToolCall) -> str:
    return mail_verb(call) or "Changed a message"


def _reason(decision: Decision, write: PlannedWrite) -> str:
    """The class and origin of the decision. A label comes from a rule; a trash the model asked
    for, from Gmail's category (Promotions, the second signal of D-081)."""
    if write.kind == "label":
        return LABEL_REASON
    if decision.source == "rule":
        return f"{decision.klass} rule"
    if decision.source == "category" or (decision.source == "model" and decision.klass == "junk"):
        return category_name(decision.message.category) or decision.klass
    return decision.klass
