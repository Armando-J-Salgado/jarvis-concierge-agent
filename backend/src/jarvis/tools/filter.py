"""ToolFilter.decide: the verdict for one tool call, layer by layer (D-037, D-041 to D-043, D-049).

The first layer that rejects wins; its ``rule`` names it:

1. ``global_prohibition``: the tool is prohibited (D-037). Always rejected.
2. ``catalog``: the tool is not catalogued (D-041). Rejected.
3. ``context``: ``exact`` allows only the authorized call (D-049); that call still runs layers
   4 and 5. ``news`` allows only the web and system tools; web tools exist only in ``news``.
4. ``guard``: the tool's conditional rule (see ``guards.py``); the always-reject rules also
   apply in exact, and the "exact only" rules pass there.
5. ``profile``: reads pass. A write needs readable destinations (both profiles), then
   sandbox membership in staging (D-027, D-043) or a released capability in production
   (D-028). Applies in exact too.

Any unexpected error rejects the call with ``rule="internal_error"`` (fail closed).
Reasons are fixed English sentences and never contain input values (D-050, D-051).
"""

import json
from collections.abc import Callable, Mapping
from typing import Any

from jarvis.config.schemas import CapabilityRelease, Releases
from jarvis.tools.catalog import ToolSpec
from jarvis.tools.guards import EventOwnership
from jarvis.tools.model import (
    Capability,
    Context,
    Decision,
    FilterContext,
    Kind,
    ToolCall,
    allow,
    deny,
)
from jarvis.tools.prohibitions import prohibition_label
from jarvis.tools.provenance import Provenance
from jarvis.tools.targets import TargetError

# News handles untrusted web content: only web and system tools run in that context.
_NEWS_CAPABILITIES = frozenset({Capability.NEWS, Capability.SYSTEM})

_RELEASE_OF: Mapping[Capability, Callable[[Releases], CapabilityRelease]] = {
    Capability.TODOS_NOTION: lambda releases: releases.capabilities.todos_notion,
    Capability.CALENDAR: lambda releases: releases.capabilities.calendar,
    Capability.MAIL: lambda releases: releases.capabilities.mail,
}


class ToolFilter:
    def __init__(
        self,
        catalog: Mapping[str, ToolSpec],
        releases: Releases,
        provenance: Provenance,
        jarvis_created_events: EventOwnership,
    ) -> None:
        self._catalog = catalog
        self._releases = releases
        self._provenance = provenance
        self._owned = jarvis_created_events

    def decide(self, call: ToolCall, context: FilterContext) -> Decision:
        """Return the verdict for ``call`` in ``context``. Never raises."""
        try:
            return self._decide(call, context)
        except Exception:
            return deny("internal error while checking the call", "internal_error")

    def _decide(self, call: ToolCall, context: FilterContext) -> Decision:
        if prohibition_label(call.name) is not None:
            return deny("tool is globally prohibited", "global_prohibition")

        spec = self._catalog.get(call.name)
        if spec is None:
            return deny("tool is not in the catalog", "catalog")

        if context.context is Context.EXACT:
            rejection = _check_exact(call, context)
        else:
            rejection = _check_context(spec, context)
        if rejection is not None:
            return rejection

        if spec.guard is not None:
            verdict = spec.guard(call.input, context, self._owned)
            if verdict is not None:
                return verdict

        if spec.kind is Kind.READ:
            return allow("read tool")
        return self._check_profile(spec, call, context)

    def _check_profile(self, spec: ToolSpec, call: ToolCall, context: FilterContext) -> Decision:
        if spec.targets is None:
            return deny("write has no destination rule", "profile")
        try:
            destinations = spec.targets(call.input)
        except TargetError:
            return deny("destination could not be determined", "profile")
        if not destinations:
            return deny("destination could not be determined", "profile")

        if context.profile == "staging":
            if all(self._provenance.is_sandbox(target) for target in destinations):
                return allow("staging write inside the sandbox")
            return deny("destination is outside the staging sandbox", "profile")

        if _is_released(self._releases, spec.capability):
            return allow("production write with the capability released")
        return deny("capability is not released for production", "profile")


def _check_exact(call: ToolCall, context: FilterContext) -> Decision | None:
    """Layer 3 for exact: only the authorized call passes; it still goes through layers 4 and 5."""
    authorized = context.exact_call
    if authorized is None:
        return deny("exact context has no authorized call", "context")
    if authorized.name != call.name or not _same_input(call.input, authorized.input):
        return deny("exact context allows only the authorized call", "context")
    return None


def _check_context(spec: ToolSpec, context: FilterContext) -> Decision | None:
    if context.context is Context.NEWS and spec.capability not in _NEWS_CAPABILITIES:
        return deny("news context allows web and system tools only", "context")
    if spec.capability is Capability.NEWS and context.context is not Context.NEWS:
        return deny("web tools run only in the news context", "context")
    return None


def _is_released(releases: Releases, capability: Capability) -> bool:
    getter = _RELEASE_OF.get(capability)
    if getter is None:
        return False
    return getter(releases).released


def _same_input(left: Mapping[str, Any], right: Mapping[str, Any]) -> bool:
    """Deep equality through a canonical JSON form. Anything not JSON-able is not equal."""
    left_json = _canonical(left)
    return left_json is not None and left_json == _canonical(right)


def _canonical(value: Mapping[str, Any]) -> str | None:
    try:
        return json.dumps(
            dict(value),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError):
        return None
