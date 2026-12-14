"""Shared types of the tool filter (D-037 to D-043, D-049).

Nothing here decides anything: these are the values that the catalog, the guards, the
provenance registry and ``ToolFilter`` pass to each other.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal


class Capability(StrEnum):
    """Capabilities that the releases (D-028) and the catalog refer to."""

    TODOS_NOTION = "todos_notion"
    CALENDAR = "calendar"
    MAIL = "mail"
    NEWS = "news"
    SYSTEM = "system"


class Kind(StrEnum):
    READ = "read"
    WRITE = "write"
    DELETE = "delete"


class Context(StrEnum):
    """Where the call comes from: a normal turn, a news summary, or an accepted action (D-049)."""

    CHAT = "chat"
    NEWS = "news"
    EXACT = "exact"


TargetKind = Literal[
    "notion",
    "calendar",
    "gmail_message",
    "gmail_thread",
    "gmail_label_name",
    "workspace",
]
Profile = Literal["staging", "production"]


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: Mapping[str, Any]


@dataclass(frozen=True)
class Target:
    """A destination of a write. ``workspace`` means "outside any sandbox" (D-043)."""

    kind: TargetKind
    id: str


@dataclass(frozen=True)
class Decision:
    """The verdict for one call. ``reason`` is English and never echoes input values (D-050)."""

    allow: bool
    reason: str
    rule: str


@dataclass(frozen=True)
class FilterContext:
    context: Context
    profile: Profile
    exact_call: ToolCall | None


def allow(reason: str, rule: str = "allow") -> Decision:
    return Decision(allow=True, reason=reason, rule=rule)


def deny(reason: str, rule: str) -> Decision:
    return Decision(allow=False, reason=reason, rule=rule)
