"""ToolFilter.decide: the verdict for one tool call, layer by layer (D-037, D-041 to D-043, D-049).

The first layer that rejects wins; its ``rule`` names it:

1. ``global_prohibition``: the tool is prohibited (D-037). Always rejected.
2. ``catalog``: the tool is not catalogued (D-041). Rejected.
3. ``context``: ``exact`` allows only the authorized call (D-049); that call still runs layers
   4 and 5. The news batch (``news`` with a list of calls, D-042) is the same list rule plus
   ``news``: only the web and system tools pass, so a listed connector tool is rejected. ``news``
   without a list allows only the web and system tools; web tools exist only in ``news``.
4. ``guard``: the tool's conditional rule (see ``guards.py``); the always-reject rules also
   apply in exact, and the "exact only" rules pass there. An edit of an event (``update_event``)
   also needs a photo of the event taken before it, with the fields it changes (D-068).
5. ``profile``: reads pass. A write needs readable destinations (both profiles), then
   sandbox membership in staging (D-027, D-043) or a released capability in production
   (D-028). In production, a released Notion write also needs every destination inside the
   tree of the production root (D-064); a released calendar write needs the primary calendar
   (``calendarId`` absent or ``primary``, D-070); other capabilities keep the release alone.
   Applies in exact too. Gmail in production (D-079) is decided by ``mail_production.py``: only the
   admitted writes, on messages of the open mail pass; an undo batch (D-086) admits its listed
   inverses without a pass.

Any unexpected error rejects the call with ``rule="internal_error"`` (fail closed).
Reasons are fixed English sentences and never contain input values (D-050, D-051).
"""

from collections.abc import Callable, Mapping

from jarvis.config.schemas import CapabilityRelease, Releases
from jarvis.tools.catalog import ToolSpec
from jarvis.tools.guards import UPDATE_EDITABLE_FIELDS, EventOwnership
from jarvis.tools.mail_production import production_mail_decision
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
from jarvis.tools.names import CALENDAR_UPDATE_EVENT, MAIL_CLASSES, MAIL_RULE_PROPOSE, TOOL_SEARCH
from jarvis.tools.photos import TIME_FIELDS, EventPhotoLookup
from jarvis.tools.prohibitions import prohibition_label
from jarvis.tools.provenance import Provenance
from jarvis.tools.responses import CALENDAR_PRIMARY
from jarvis.tools.targets import TargetError

_NO_PHOTO_REASON = "read the event with get_event before editing it"
_FIELD_NO_PHOTO_REASON = "read the event with get_event before editing this field"
_SERIES_REASON = "a recurring series cannot be edited; edit one of its instances"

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
        *,
        event_photo: EventPhotoLookup | None = None,
    ) -> None:
        self._catalog = catalog
        self._releases = releases
        self._provenance = provenance
        self._owned = jarvis_created_events
        self._photo = event_photo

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

        if context.context is Context.SUMMARY:
            # D-095: the summary wording runs no tool: no connector, web, local or ToolSearch.
            return deny("the summary wording allows no tools", "context")
        if context.context is Context.MAIL and call.name == TOOL_SEARCH:
            return _select_tool_search(call, frozenset({MAIL_CLASSES}), "mail tool search")
        if context.context is Context.EXACT or context.exact_budget is not None:
            if call.name == TOOL_SEARCH:
                return _exact_tool_search(call, context)
            rejection = _check_exact(call, context)
            if rejection is None and context.context is Context.NEWS:
                # The news batch (D-042) runs web and system tools only: a listed connector
                # tool is rejected here, whatever the list says.
                rejection = _check_context(spec, context)
        else:
            rejection = _check_context(spec, context)
        if rejection is not None:
            return rejection

        if spec.guard is not None:
            verdict = spec.guard(call.input, context, self._owned)
            if verdict is not None:
                return verdict
        if call.name == CALENDAR_UPDATE_EVENT:
            verdict = self._check_edit_photo(call)
            if verdict is not None:
                return verdict

        if spec.kind is Kind.READ:
            decision = allow("read tool")
        else:
            decision = self._check_profile(spec, call, context)
        return _spend_quota_if_allowed(decision, call, context)

    def _check_edit_photo(self, call: ToolCall) -> Decision | None:
        """D-068: an edit needs the photo of the event, a single instance, and the previous value of
        every field it changes (the inverse restores them)."""
        photo = None
        if self._photo is not None:
            photo = self._photo(call.input.get("calendarId"), str(call.input["eventId"]))
        if photo is None:
            return deny(_NO_PHOTO_REASON, "guard")
        if photo.series:
            return deny(_SERIES_REASON, "guard")
        needed = {field for field in call.input if field in UPDATE_EDITABLE_FIELDS}
        if needed & TIME_FIELDS:
            needed |= TIME_FIELDS
        if not photo.has_all(needed):
            return deny(_FIELD_NO_PHOTO_REASON, "guard")
        return None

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

        if not _is_released(self._releases, spec.capability):
            return deny("capability is not released for production", "profile")
        if spec.capability is Capability.MAIL:
            # D-079: only the admitted Gmail writes, on messages the open triage pass observed.
            undo = context.exact_budget is not None and context.exact_budget.undo
            return production_mail_decision(call, self._provenance.open_mail_pass(), undo=undo)
        if spec.capability is Capability.CALENDAR and any(
            target.id != CALENDAR_PRIMARY for target in destinations
        ):
            # D-070: Jarvis writes the user's own calendar in production, never a shared one.
            return deny("calendar writes in production go to the primary calendar only", "profile")
        if spec.capability is Capability.TODOS_NOTION and not all(
            self._provenance.is_production_destination(target) for target in destinations
        ):
            return deny("destination is outside the Jarvis page", "profile")
        return allow("production write with the capability released")


def _check_exact(call: ToolCall, context: FilterContext) -> Decision | None:
    """Layer 3 for exact: only a call with quota left passes; it still goes through layers 4 and 5.

    The quota is only peeked here. It is spent by ``_spend_quota_if_allowed`` after layer 5.
    """
    budget = context.exact_budget
    if budget is None:
        return deny("exact context has no authorized calls", "context")
    if not budget.has(call):
        return deny("exact context allows only the authorized calls", "context")
    return None


_SELECT_PREFIX = "select:"
_TOOL_SEARCH_REASON = "ToolSearch runs only with a select: query for listed tools"
# The model sends ``max_results`` along with the query (seen in the staging smoke of feature 5).
_TOOL_SEARCH_KEYS = frozenset({"query", "max_results"})


def _exact_tool_search(call: ToolCall, context: FilterContext) -> Decision:
    """ToolSearch in exact (D-061): allowed only as ``{"query": "select:<names>"}`` where every name
    belongs to a listed call. It spends no quota and is not a listed call; it loads a deferred tool
    so that the listed call can run. Keyword queries and names outside the batch are rejected."""
    budget = context.exact_budget
    if budget is None:
        return deny(_TOOL_SEARCH_REASON, "context")
    return _select_tool_search(call, budget.names(), "exact tool search for listed tools")


def _select_tool_search(call: ToolCall, listed: frozenset[str], reason: str) -> Decision:
    """ToolSearch that loads only ``listed`` tools, by a ``select:`` query (D-061). Keyword queries,
    unknown names and extra keys are rejected. It spends no quota."""
    if "query" not in call.input or not set(call.input) <= _TOOL_SEARCH_KEYS:
        return deny(_TOOL_SEARCH_REASON, "context")
    max_results = call.input.get("max_results", 1)
    if not isinstance(max_results, int) or isinstance(max_results, bool):
        return deny(_TOOL_SEARCH_REASON, "context")
    query = call.input["query"]
    if not isinstance(query, str) or not query.startswith(_SELECT_PREFIX):
        return deny(_TOOL_SEARCH_REASON, "context")
    names = [name.strip() for name in query[len(_SELECT_PREFIX) :].split(",")]
    if not names or any(name not in listed for name in names):
        return deny(_TOOL_SEARCH_REASON, "context")
    return allow(reason)


def _spend_quota_if_allowed(decision: Decision, call: ToolCall, context: FilterContext) -> Decision:
    """Spend the exact quota of an allowed call (D-055). A rejection keeps the quota intact."""
    if not decision.allow or context.exact_budget is None:
        return decision
    budget = context.exact_budget
    if budget is None or not budget.consume(call):
        return deny("exact context allows only the authorized calls", "context")
    return decision


def _check_context(spec: ToolSpec, context: FilterContext) -> Decision | None:
    if context.context is Context.MAIL and spec.name != MAIL_CLASSES:
        # D-080: the classification sees metadata only, through its one tool; no connector, no web.
        return deny("mail classification allows only the classes tool", "context")
    if spec.name == MAIL_RULE_PROPOSE and context.context is not Context.CHAT:
        # D-084, D-087: a rule is proposed only from an order in chat, never from mail content.
        return deny("the rule proposal runs only in chat", "context")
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
