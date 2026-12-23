"""Shared types of the tool filter (D-037 to D-043, D-049).

Nothing here decides anything: these are the values that the catalog, the guards, the
provenance registry and ``ToolFilter`` pass to each other.
"""

import json
from collections.abc import Iterable, Mapping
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
    # Classification of mail metadata (D-080): only the ``mail_classes`` tool passes.
    MAIL = "mail"
    # The wording of the daily summary (D-095): the model writes text and runs no tool at all.
    SUMMARY = "summary"


TargetKind = Literal[
    "notion",
    "calendar",
    "gmail_message",
    "gmail_thread",
    "gmail_label_name",
    "workspace",
    "local",
]
Profile = Literal["staging", "production"]


@dataclass(frozen=True)
class ToolCall:
    name: str
    input: Mapping[str, Any]


def call_key(call: ToolCall) -> str | None:
    """Canonical JSON of a call's name and input (D-049). None when the input is not JSON-able."""
    try:
        return json.dumps(
            {"name": call.name, "input": dict(call.input)},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError):
        return None


class ExactBudget:
    """The calls an exact order authorizes, with one quota per listed call (D-055).

    Created per order. Two identical calls in the list are two quotas. ``consume`` is the only
    way a quota goes down, and the filter calls it only when its final decision is allow.
    """

    def __init__(self, calls: Iterable[ToolCall], *, undo: bool = False) -> None:
        """``undo``: the batch is the inverse of an action Jarvis executed (D-086). Only the mail
        gate reads it: a Gmail inverse may run in production outside a triage pass."""
        self._undo = undo
        self._remaining: dict[str, int] = {}
        self._calls: dict[str, ToolCall] = {}
        self._order: list[str] = []
        for call in calls:
            key = call_key(call)
            if key is None:
                continue
            if key not in self._remaining:
                self._calls[key] = call
                self._order.append(key)
            self._remaining[key] = self._remaining.get(key, 0) + 1

    @property
    def undo(self) -> bool:
        return self._undo

    def choose(self, call: ToolCall) -> ToolCall | None:
        """The authorized call that runs in place of ``call`` (D-059), or None.

        An identical call with a quota left is itself. Otherwise it is the first authorized call
        with the same tool name that still has a quota, in list order. Nothing is spent here.
        """
        if self.has(call):
            key = call_key(call)
            return self._calls[key] if key is not None else None
        for key in self._order:
            if self._calls[key].name == call.name and self._remaining.get(key, 0) > 0:
                return self._calls[key]
        return None

    def names(self) -> frozenset[str]:
        """The tool names of every listed call, whatever quota is left (D-061: ToolSearch)."""
        return frozenset(call.name for call in self._calls.values())

    def calls(self) -> tuple[ToolCall, ...]:
        """Every listed call once, whatever quota is left. The mail gate reads it to check that an
        INBOX restore is part of an undo (D-085)."""
        return tuple(self._calls.values())

    def has(self, call: ToolCall) -> bool:
        """True if ``call`` still has a quota. Does not consume it."""
        key = call_key(call)
        return key is not None and self._remaining.get(key, 0) > 0

    def consume(self, call: ToolCall) -> bool:
        """Spend one quota of ``call``. False (and nothing spent) when there is none left."""
        key = call_key(call)
        if key is None or self._remaining.get(key, 0) <= 0:
            return False
        self._remaining[key] -= 1
        return True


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
    """The order's context. ``exact_budget`` is set only for exact orders (D-049, D-055)."""

    context: Context
    profile: Profile
    exact_budget: ExactBudget | None


def allow(reason: str, rule: str = "allow") -> Decision:
    return Decision(allow=True, reason=reason, rule=rule)


def deny(reason: str, rule: str) -> Decision:
    return Decision(allow=False, reason=reason, rule=rule)
