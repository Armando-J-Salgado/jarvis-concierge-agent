"""The decision of each message of a pass, in code, and the Gmail calls it implies (D-081, D-084).

The rules and the model give a class; this module turns it into the final class and the writes:

- a rule class wins; without a rule the model's class is used, and no class is ``doubtful``;
- ``junk`` goes to the trash only with a second signal: a rule ``junk`` (and no own label), or the
  model's ``junk`` on a message that Gmail keeps in Promotions. Otherwise it is ``doubtful``;
- a message that matches an own-label rule never goes to the trash (D-084);
- ``informational`` loses ``UNREAD``; ``important`` and ``doubtful`` stay as they are;
- an own label is added only when the message does not have it, so its inverse is exact.

The calls use the Gmail tools of the catalog. Nothing here calls a connector.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from jarvis.mail.model import CATEGORY_PREFIX, UNREAD, MailMessage
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    GMAIL_LABEL_MESSAGE,
    GMAIL_TRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)

Klass = Literal["important", "informational", "junk", "doubtful"]
# "category": the inbox cleanup decides Promotions and Social by Gmail category (D-089).
Source = Literal["rule", "category", "model", "fallback"]
PROMOTIONS = CATEGORY_PREFIX + "PROMOTIONS"


@dataclass(frozen=True)
class Decision:
    """The final class of one message. ``labels`` are the own-label names its rules matched.
    ``skipped`` is True when the model batch failed: such a message is doubtful and nothing is
    written for it (D-080)."""

    message: MailMessage
    klass: Klass
    source: Source
    labels: tuple[str, ...]
    skipped: bool = False

    @property
    def status(self) -> Literal["done", "unclassified"]:
        return "unclassified" if self.skipped else "done"


@dataclass(frozen=True)
class PlannedWrite:
    """One Gmail call of a pass. ``label`` names the own label of a ``label`` write."""

    call: ToolCall
    kind: Literal["read", "trash", "label"]
    label: str | None = None


def final_class(message: MailMessage, klass: str, source: Source, labels: tuple[str, ...]) -> Klass:
    """The class after the second-signal rule (D-081) and the own-label protection (D-084)."""
    if klass != "junk":
        return _as_klass(klass)
    if labels:
        return "doubtful"
    if source == "model" and message.category != PROMOTIONS:
        return "doubtful"
    return "junk"


def decide(
    message: MailMessage,
    *,
    rule_class: str | None,
    rule_labels: tuple[str, ...],
    model_class: str | None,
    model_failed: bool,
) -> Decision:
    """The decision for one message. A rule class wins; otherwise the model's class, and without
    one the message is doubtful (source ``fallback``)."""
    if model_failed and rule_class is None:
        return Decision(message, "doubtful", "fallback", rule_labels, skipped=True)
    if rule_class is not None:
        return Decision(
            message, final_class(message, rule_class, "rule", rule_labels), "rule", rule_labels
        )
    if model_class is None:
        return Decision(message, "doubtful", "fallback", rule_labels)
    return Decision(
        message, final_class(message, model_class, "model", rule_labels), "model", rule_labels
    )


def planned_writes(
    decision: Decision, label_ids: Mapping[str, str]
) -> tuple[tuple[PlannedWrite, ...], tuple[str, ...]]:
    """The writes of one decision, and the own-label names that Gmail does not have (they are not
    written). A skipped decision writes nothing."""
    if decision.skipped:
        return (), ()
    message = decision.message
    writes: list[PlannedWrite] = []
    missing: list[str] = []
    for name in decision.labels:
        label_id = label_ids.get(name)
        if label_id is None:
            missing.append(name)
        elif label_id not in message.label_ids:
            call = ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": message.id, "labelIds": [label_id]})
            writes.append(PlannedWrite(call, "label", name))
    if decision.klass == "informational" and message.unread:
        call = ToolCall(
            GMAIL_UPDATE_MESSAGE_LABELS, {"messageId": message.id, "removeLabelIds": [UNREAD]}
        )
        writes.append(PlannedWrite(call, "read"))
    if decision.klass == "junk":
        writes.append(
            PlannedWrite(ToolCall(GMAIL_TRASH_MESSAGE, {"messageId": message.id}), "trash")
        )
    return tuple(writes), tuple(missing)


def _as_klass(value: str) -> Klass:
    if value == "important":
        return "important"
    if value == "informational":
        return "informational"
    return "doubtful"
