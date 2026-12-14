"""Adapters shared by both brains, so that ``FakeBrain`` and ``SdkBrain`` apply the same rules.

``ToolGate.pre_tool_use`` gives the verdict before a call runs (the SDK's ``PreToolUse``).
``ToolGate.post_tool_use`` runs after an allowed call (the SDK's ``PostToolUse``) and feeds
provenance (D-043). Logs take identifiers and the decision only (D-050).

``on_executed`` is the extension point for the actions registry (feature 4). Until then it
is an optional callback that does nothing.
"""

import logging
from collections.abc import Callable, Mapping
from typing import Any

from jarvis.logging_setup import log_tool_event
from jarvis.tools.catalog import CATALOG, ToolSpec
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Decision, FilterContext, ToolCall
from jarvis.tools.provenance import Provenance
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
        decision = self._filter.decide(call, ctx)
        spec = self._catalog.get(call.name)
        log_tool_event(
            self._logger,
            tool=call.name,
            decision="allow" if decision.allow else "deny",
            reason=decision.reason,
            capability=str(spec.capability) if spec is not None else "unknown",
            target_ids=_target_ids(spec, call),
        )
        return decision

    def post_tool_use(self, call: ToolCall, response: Any, ctx: FilterContext) -> None:
        """Register what the allowed call read or created, then notify the extension point."""
        self._provenance.observe(call, response, ctx)
        if self._on_executed is not None:
            self._on_executed(call, response, ctx)


def _target_ids(spec: ToolSpec | None, call: ToolCall) -> list[str]:
    """Destination ids for the log. Reads and unknown tools have none."""
    if spec is None or spec.targets is None:
        return []
    try:
        return [target.id for target in spec.targets(call.input)]
    except TargetError:
        return []
