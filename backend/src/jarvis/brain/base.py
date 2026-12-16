"""The brain contract: requests, the events a turn emits, and the ``Brain`` protocol (D-029).

Both brains (``FakeBrain`` for tests, ``SdkBrain`` with the Agent SDK) implement ``Brain``.
Events never carry tool input or connector responses (D-050).
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Literal, Protocol

from jarvis.tools.model import Context, ToolCall


@dataclass(frozen=True)
class QuotaInfo:
    """Usage of the two windows, in percent (0 to 100, one decimal). None means unknown."""

    five_hour_pct: float | None
    seven_day_pct: float | None
    five_hour_resets_at: int | None
    seven_day_resets_at: int | None


@dataclass(frozen=True)
class BrainRequest:
    """One order. ``context=EXACT`` needs ``exact_call``: the only call the filter lets through."""

    text: str
    context: Context = Context.CHAT
    exact_call: ToolCall | None = None
    model: Literal["sonnet", "haiku"] = "sonnet"

    def __post_init__(self) -> None:
        if self.context is Context.EXACT and self.exact_call is None:
            raise ValueError("an exact request needs the authorized call (exact_call)")


@dataclass(frozen=True)
class Status:
    state: Literal["thinking", "acting"]


@dataclass(frozen=True)
class Text:
    delta: str


@dataclass(frozen=True)
class ToolUse:
    """The verdict of the filter for one call. ``name`` is the tool; no arguments (D-050)."""

    name: str
    allowed: bool
    reason: str
    rule: str


@dataclass(frozen=True)
class Quota:
    info: QuotaInfo


@dataclass(frozen=True)
class Done:
    session_id: str | None


@dataclass(frozen=True)
class Error:
    kind: str
    message: str


BrainEvent = Status | Text | ToolUse | Quota | Done | Error


class Brain(Protocol):
    def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]: ...

    async def reset_session(self) -> None: ...

    async def aclose(self) -> None: ...
