"""The decision of one message in the inbox cleanup, and the write it plans (plan phase 4, § 7).

The order is the one of the plan (D-089): the user's rules first (``always_important`` and
``labels`` never go to the trash), then the Gmail category for Promotions (junk, to the trash) and
Social (informational, marked read) without the model, then the model for Updates and Primary,
with the same two-signal rule as the triage (D-081). A message with a pending question is never
written (D-082). Pure: nothing here calls a connector or the model.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from jarvis.mail.cleanup_store import Action, Category
from jarvis.mail.model import MailMessage
from jarvis.mail.plan import Decision, PlannedWrite, decide, final_class, planned_writes
from jarvis.mail.rules import RuleVerdict

# The categories whose messages the model classifies when the rules leave them open.
MODEL_CATEGORIES: frozenset[str] = frozenset({"updates", "primary"})


@dataclass(frozen=True)
class CleanupPlan:
    """What a decision writes: the main action (trash over read over label over none), the Gmail
    calls, and the own-label names that Gmail does not have (nothing is written for them)."""

    action: Action
    writes: tuple[PlannedWrite, ...]
    missing: tuple[str, ...]


def needs_model(category: Category, verdict: RuleVerdict) -> bool:
    """True when the model must classify the message: no rule decides it, and its category is
    Updates or Primary."""
    return verdict.klass is None and category in MODEL_CATEGORIES


def cleanup_decision(
    message: MailMessage,
    category: Category,
    verdict: RuleVerdict,
    *,
    model_class: str | None,
    model_failed: bool,
    questioned: bool,
) -> Decision:
    """The final class of one message of a cleanup run. ``questioned``: the message has a pending
    question, so it is left alone (skipped, action none)."""
    if questioned:
        return Decision(message, "doubtful", "fallback", (), skipped=True)
    if verdict.klass is None and category == "promotions":
        klass = final_class(message, "junk", "category", verdict.labels)
        return Decision(message, klass, "category", verdict.labels)
    if verdict.klass is None and category == "social":
        return Decision(message, "informational", "category", verdict.labels)
    return decide(
        message,
        rule_class=verdict.klass,
        rule_labels=verdict.labels,
        model_class=model_class,
        model_failed=model_failed,
    )


def cleanup_plan(decision: Decision, label_ids: Mapping[str, str]) -> CleanupPlan:
    """The writes of a decision, and the main action they make (D-089)."""
    writes, missing = planned_writes(decision, label_ids)
    kinds = {write.kind for write in writes}
    if "trash" in kinds:
        action: Action = "trash"
    elif "read" in kinds:
        action = "read"
    elif "label" in kinds:
        action = "label"
    else:
        action = "none"
    return CleanupPlan(action=action, writes=writes, missing=missing)
