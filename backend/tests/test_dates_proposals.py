"""Event proposals (D-052, plan § 5 step 7): ``event_propose`` registers a proposal of the
``create_event`` it names, creates nothing, and names the proposal in English without exposing
the addresses of the guests."""

from collections.abc import Sequence
from typing import Any

import pytest

from jarvis.dates.proposals import event_handlers, proposal_name
from jarvis.tools.model import ToolCall
from jarvis.tools.names import CALENDAR_CREATE_EVENT

GUESTS: list[dict[str, str]] = [{"email": "ana@example.com"}, {"email": "luis@example.com"}]
ARGUMENTS: dict[str, Any] = {
    "summary": "Team sync",
    "startTime": "2026-12-23T10:00:00-06:00",
    "endTime": "2026-12-23T10:30:00-06:00",
    "attendees": GUESTS,
    "calendarId": "sandbox-cal",
}


class RecordingRegistry:
    """Stands in for ActionsRegistry: it only keeps what the handler proposes."""

    def __init__(self) -> None:
        self.proposals: list[tuple[list[ToolCall], str]] = []

    def propose_calls(self, calls: Sequence[ToolCall], description: str) -> None:
        self.proposals.append((list(calls), description))


def test_name_gives_the_title_the_guest_count_and_the_day_and_time() -> None:
    assert proposal_name(ARGUMENTS) == "Create Team sync with 2 guests, Wed 23 Dec 10:00"


def test_name_uses_the_singular_for_one_guest() -> None:
    name = proposal_name({**ARGUMENTS, "attendees": [{"email": "ana@example.com"}]})

    assert "with 1 guest," in name


def test_name_of_an_all_day_proposal_says_all_day() -> None:
    name = proposal_name(
        {
            **ARGUMENTS,
            "allDay": True,
            "startTime": "2026-12-24",
            "endTime": "2026-12-25",
        }
    )

    assert name == "Create Team sync with 2 guests, Thu 24 Dec all day"


def test_name_never_shows_a_full_address_in_the_title() -> None:
    name = proposal_name({**ARGUMENTS, "summary": "Call with ana@example.com"})

    assert "ana@" not in name
    assert "@example.com" in name


def test_name_rejects_times_that_do_not_parse() -> None:
    with pytest.raises(ValueError):
        proposal_name({**ARGUMENTS, "endTime": "soon"})


async def test_handler_registers_the_create_call_exactly_as_given() -> None:
    registry = RecordingRegistry()
    handler = event_handlers(registry)["event_propose"]

    await handler(dict(ARGUMENTS))

    assert len(registry.proposals) == 1
    calls, description = registry.proposals[0]
    assert calls == [ToolCall(CALENDAR_CREATE_EVENT, ARGUMENTS)]
    assert description == "Create Team sync with 2 guests, Wed 23 Dec 10:00"


async def test_handler_answers_without_echoing_addresses_or_ids() -> None:
    registry = RecordingRegistry()
    handler = event_handlers(registry)["event_propose"]

    answer = await handler(dict(ARGUMENTS))

    assert "@" not in str(answer)
    assert "sandbox-cal" not in str(answer)
    assert "Actions" in str(answer)
