"""The ``event_propose`` tool: a proposal of an event with guests (D-052, plan § 5 step 7).

The model calls it with the arguments of a ``create_event``. It registers a proposal whose only
call is that ``create_event`` exactly; nothing is created here. The user accepts or rejects it in
Actions. Accepting runs the call in the exact context, through the same filter as any creation
(D-049, D-055), so the destination rules and the field allow-list apply again. The filter checks
the proposal when it is proposed (the tool is catalogued as a calendar write, with the same
destination rules). Nothing here logs the title, the guests or the time.
"""

import re
from collections.abc import Sequence
from typing import Any, Protocol

from jarvis.brain.local_tools import LocalHandler
from jarvis.tools.guards import guest_addresses, parse_event_span
from jarvis.tools.model import ToolCall
from jarvis.tools.names import CALENDAR_CREATE_EVENT

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
# A local part of an address in a title: only the domain stays visible (NFR: privacy).
_ADDRESS_LOCAL_PART = re.compile(r"[^\s@]+@")
ANSWER = "proposal registered; the user accepts or rejects it in Actions"


class Proposer(Protocol):
    """What the proposal needs from the registry: ``ActionsRegistry.propose_calls``."""

    def propose_calls(self, calls: Sequence[ToolCall], description: str) -> object: ...


def proposal_name(arguments: dict[str, Any]) -> str:
    """The English name of a proposal, e.g. ``Create Team sync with 2 guests, Wed 23 Dec 10:00``.
    It shows the number of guests, never their addresses. Raises ``ValueError`` on bad times."""
    all_day = arguments.get("allDay", False)
    span = parse_event_span(arguments.get("startTime"), arguments.get("endTime"), all_day)
    if span is None:
        raise ValueError("event times are malformed")
    first = span[0]
    day = f"{_DAYS[first.weekday()]} {first.day} {_MONTHS[first.month - 1]}"
    when = f"{day} all day" if all_day is True else f"{day} {first.strftime('%H:%M')}"
    guests = len(guest_addresses(arguments.get("attendees")) or [])
    noun = "guest" if guests == 1 else "guests"
    title = _ADDRESS_LOCAL_PART.sub("...@", str(arguments.get("summary", "")).strip())
    return f"Create {title} with {guests} {noun}, {when}"


def event_handlers(registry: Proposer) -> dict[str, LocalHandler]:
    """The handler of ``mcp__jarvis__event_propose``. It answers at once; it does not wait."""

    async def event_propose(arguments: dict[str, Any]) -> Any:
        call = ToolCall(name=CALENDAR_CREATE_EVENT, input=dict(arguments))
        registry.propose_calls([call], proposal_name(arguments))
        return {"text": ANSWER}

    handlers: dict[str, LocalHandler] = {"event_propose": event_propose}
    return handlers
