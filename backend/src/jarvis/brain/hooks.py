"""Adapters shared by both brains, so that ``FakeBrain`` and ``SdkBrain`` apply the same rules.

``ToolGate.pre_tool_use`` gives the verdict before a call runs (the SDK's ``PreToolUse``).
``ToolGate.post_tool_use`` runs after an allowed call (the SDK's ``PostToolUse``) and feeds
provenance (D-043), the actions registry (``on_executed``) and, in an exact batch, the
``ExactCollector`` (D-055). Logs take identifiers and the decision only (D-050).
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from typing import Any

from jarvis.brain.base import ExactResult, ExactStatus, Quota, QuotaInfo
from jarvis.logging_setup import log_tool_event
from jarvis.tools.catalog import CATALOG, ToolSpec
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Decision, FilterContext, ToolCall, call_key
from jarvis.tools.names import TOOL_SEARCH
from jarvis.tools.provenance import Provenance
from jarvis.tools.responses import normalize_tool_response
from jarvis.tools.targets import TargetError

BRAIN_LOGGER = "jarvis.brain"

OnExecuted = Callable[[ToolCall, Any, FilterContext], None]


class ToolGate:
    """The filter and provenance, seen from the brain's hooks."""

    def __init__(
        self,
        tool_filter: ToolFilter,
        provenance: Provenance,
        *,
        catalog: Mapping[str, ToolSpec] = CATALOG,
        on_executed: OnExecuted | None = None,
    ) -> None:
        self._filter = tool_filter
        self._provenance = provenance
        self._catalog = catalog
        self._on_executed = on_executed
        self._logger = logging.getLogger(BRAIN_LOGGER)

    def pre_tool_use(self, call: ToolCall, ctx: FilterContext) -> Decision:
        """Decide one call and log the decision. Never raises (the filter never raises)."""
        _, decision = self.decide(call, ctx)
        return decision

    def decide(self, call: ToolCall, ctx: FilterContext) -> tuple[ToolCall, Decision]:
        """The call the filter decides on, and the verdict. Never raises.

        In an exact batch (D-059) the call the model made is replaced by the authorized call it
        stands for (``ExactBudget.choose``), so the filter, the quota and the response always work
        on the authorized call. Outside an exact batch the call is the one the model made. A call
        with no authorized counterpart is decided as it is, and the filter rejects it (``context``).
        """
        chosen = call
        if ctx.exact_budget is not None and call.name != TOOL_SEARCH:
            authorized = ctx.exact_budget.choose(call)
            if authorized is not None:
                chosen = authorized
        decision = self._filter.decide(chosen, ctx)
        spec = self._catalog.get(chosen.name)
        log_tool_event(
            self._logger,
            tool=chosen.name,
            decision="allow" if decision.allow else "deny",
            reason=decision.reason,
            capability=str(spec.capability) if spec is not None else "unknown",
            target_ids=_target_ids(spec, chosen),
        )
        if call_key(chosen) != call_key(call):
            # Logged without the arguments on either side (D-050).
            self._logger.info(
                "exact call replaced by the authorized input",
                extra={"event": "brain", "tool": chosen.name, "reason": "authorized_input"},
            )
        return chosen, decision

    def tool_failed(self, call: ToolCall, collector: "ExactCollector | None") -> None:
        """A call that the hooks allowed failed in the connector (D-060). The exact batch marks
        it ``failed``. The log has the tool name and the word ``failed``, never the error (D-050).
        """
        if collector is not None:
            collector.fail(call)
        self._logger.warning(
            "tool call failed", extra={"event": "brain", "tool": call.name, "reason": "failed"}
        )

    def post_tool_use(
        self,
        call: ToolCall,
        response: Any,
        ctx: FilterContext,
        collector: "ExactCollector | None" = None,
    ) -> None:
        """Normalize the response once, then feed provenance, on_executed and the collector."""
        response = normalize_tool_response(response)
        self._provenance.observe(call, response, ctx)
        if self._on_executed is not None:
            self._on_executed(call, response, ctx)
        if collector is not None:
            collector.record(call, response)


def _target_ids(spec: ToolSpec | None, call: ToolCall) -> list[str]:
    """Destination ids for the log. Reads and unknown tools have none."""
    if spec is None or spec.targets is None:
        return []
    try:
        return [target.id for target in spec.targets(call.input)]
    except TargetError:
        return []


class ExactCollector:
    """Takes each executed call of an exact batch into its slot, in the batch's order (D-055).

    ``record`` receives every ``PostToolUse`` of the order, reads included. It never raises.
    Calls that never arrived stay ``not_executed``. Two identical calls fill two slots.
    """

    def __init__(self, calls: Sequence[ToolCall]) -> None:
        self._calls = tuple(calls)
        self._keys = [call_key(call) for call in self._calls]
        self._statuses: list[ExactStatus] = ["not_executed"] * len(self._calls)
        self._responses: list[Any] = [None] * len(self._calls)

    def record(self, call: ToolCall, response: Any) -> None:
        """A call of the batch ran and its response came back."""
        self._settle(call, "executed", response)

    def fail(self, call: ToolCall) -> None:
        """A call of the batch failed in the connector (D-060). It is not retried."""
        self._settle(call, "failed", None)

    def _settle(self, call: ToolCall, status: ExactStatus, response: Any) -> None:
        try:
            key = call_key(call)
            if key is None:
                return
            for index, slot_key in enumerate(self._keys):
                if slot_key == key and self._statuses[index] == "not_executed":
                    self._statuses[index] = status
                    self._responses[index] = response
                    return
        except Exception:
            return

    def results(self) -> list[ExactResult]:
        return [
            ExactResult(call, status, response)
            for call, status, response in zip(
                self._calls, self._statuses, self._responses, strict=True
            )
        ]


async def drain_exact(
    events: AsyncIterator[object],
    timeout: float,
    *,
    on_quota: Callable[[QuotaInfo], None] | None = None,
) -> None:
    """Run an exact turn to its end, or for at most ``timeout`` seconds. Never raises (D-055).

    Each ``Quota`` event goes to ``on_quota`` (D-010), so a long batch keeps the quota bar and the
    cleanup's 90 % pause up to date. Only the outcome is logged (the reason, never the content:
    D-050).
    """

    async def consume() -> None:
        async for event in events:
            if on_quota is not None and isinstance(event, Quota):
                on_quota(event.info)

    logger = logging.getLogger(BRAIN_LOGGER)
    try:
        await asyncio.wait_for(consume(), timeout)
    except TimeoutError:
        logger.warning("exact batch timed out", extra={"event": "brain", "reason": "timeout"})
    except Exception as exc:
        logger.warning("exact batch failed", extra={"event": "brain", "reason": type(exc).__name__})
