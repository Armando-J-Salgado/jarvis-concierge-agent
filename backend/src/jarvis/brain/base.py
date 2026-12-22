"""The brain contract: requests, the events a turn emits, and the ``Brain`` protocol (D-029).

Both brains (``FakeBrain`` for tests, ``SdkBrain`` with the Agent SDK) implement ``Brain``.
Events never carry tool input or connector responses (D-050).
"""

from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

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
    """One order. ``context=EXACT`` needs ``exact_calls``: the only calls the filter lets through.

    Each listed call passes once (D-055). Exact orders are the only ones that carry calls.
    """

    text: str
    context: Context = Context.CHAT
    exact_calls: tuple[ToolCall, ...] = ()
    model: Literal["sonnet", "haiku"] = "sonnet"
    # The exact batch is the undo of an action (D-086). Set only by the actions service.
    undo: bool = False

    def __post_init__(self) -> None:
        if self.context in BATCH_CONTEXTS and not self.exact_calls:
            raise ValueError("an exact request needs at least one authorized call (exact_calls)")
        if self.context not in BATCH_CONTEXTS and self.exact_calls:
            raise ValueError("only an exact request can carry exact_calls")
        if self.undo and self.context is not Context.EXACT:
            raise ValueError("only an exact request can be an undo")


# Text of the exact batch requests that ``run_exact`` builds (the brains never use it as a prompt).
EXACT_BATCH_TEXT = "exact batch"
NEWS_BATCH_TEXT = "news batch"
# The contexts whose requests carry authorized calls: the exact batch (D-055) and the news batch,
# the Refresh of the news topics, which runs web tools only (D-042, D-069).
BATCH_CONTEXTS = frozenset({Context.EXACT, Context.NEWS})

# Longest wait for one exact batch, in seconds. A response that does not arrive does not block
# the batch: the calls not executed by then come back as ``not_executed`` (D-055).
DEFAULT_EXACT_TIMEOUT = 60.0

ExactStatus = Literal["executed", "not_executed", "failed"]


@dataclass(frozen=True)
class ExactResult:
    """What happened to one call of an exact batch, in the order of the batch."""

    call: ToolCall
    status: ExactStatus
    response: Any = None


def exact_batch_request(
    calls: Sequence[ToolCall], context: Context = Context.EXACT
) -> BrainRequest:
    """The request that runs ``calls`` as one batch, on Haiku (D-055). ``context`` is EXACT for
    the usual batch and NEWS for the news Refresh (D-042)."""
    return BrainRequest(
        text=NEWS_BATCH_TEXT if context is Context.NEWS else EXACT_BATCH_TEXT,
        context=context,
        exact_calls=tuple(calls),
        model="haiku",
    )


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


class ExactBatchBrain(Brain, Protocol):
    """A brain that can also run an exact batch and return its results (D-055)."""

    async def run_exact(
        self,
        calls: Sequence[ToolCall],
        *,
        timeout: float = DEFAULT_EXACT_TIMEOUT,
        context: Context = Context.EXACT,
    ) -> list[ExactResult]: ...


async def run_missing_once_more(
    calls: Sequence[ToolCall],
    run_batch: Callable[[Sequence[ToolCall]], Awaitable[list[ExactResult]]],
) -> list[ExactResult]:
    """Runs ``calls`` as one exact batch; the calls that did not run get one more batch of their
    own, once (D-059). Results keep the order of ``calls``; the executed ones are not run again."""
    if not calls:
        return []
    first = await run_batch(calls)
    # Only the calls that never ran are retried. A failed call (the connector refused it, D-060)
    # is not, because a retry would spend the same allowance again.
    missing = [index for index, result in enumerate(first) if result.status == "not_executed"]
    if not missing:
        return first
    retried = await run_batch([calls[index] for index in missing])
    results = list(first)
    for index, result in zip(missing, retried, strict=True):
        results[index] = result
    return results
