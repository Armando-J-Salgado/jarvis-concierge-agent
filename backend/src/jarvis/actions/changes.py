"""``ActionChange``: what the bus hears about an action, shared by the registry and the service.

It lives apart from both so that ``registry.py`` can publish creations without importing
``service.py`` (which imports the registry). It holds identifiers and status only (D-050).
"""

from dataclasses import dataclass

from jarvis.store.repositories import ActionStatus, ActionType


@dataclass(frozen=True)
class ActionChange:
    """What the bus receives on each change: identifiers and status, never content (D-050)."""

    action_id: int
    action_type: ActionType
    status: ActionStatus
    capability: str
    description: str
    reason: str | None
