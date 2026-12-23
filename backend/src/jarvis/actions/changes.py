"""``ActionChange``: what the bus hears about an action, shared by the registry and the service.

It lives apart from both so that ``registry.py`` can publish creations without importing
``service.py`` (which imports the registry). It holds identifiers and status, and for a mail action
the sender, the subject and the reason of its decision (D-091). Never the call, its inverse or the
input values (D-050).
"""

from dataclasses import dataclass

from jarvis.store.repositories import ActionRecord, ActionStatus, ActionType


@dataclass(frozen=True)
class ActionChange:
    """What the bus receives on each change. The mail fields are NULL on every other action."""

    action_id: int
    action_type: ActionType
    status: ActionStatus
    capability: str
    description: str
    reason: str | None
    sender: str | None = None
    subject: str | None = None
    mail_reason: str | None = None


def change_of(record: ActionRecord, status: ActionStatus, reason: str | None) -> ActionChange:
    """The change of ``record`` moving to ``status``, with the mail fields the record holds."""
    return ActionChange(
        action_id=record.id,
        action_type=record.action_type,
        status=status,
        capability=record.capability,
        description=record.description,
        reason=reason,
        sender=record.sender,
        subject=record.subject,
        mail_reason=record.mail_reason,
    )
