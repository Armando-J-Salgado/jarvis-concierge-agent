import dataclasses

import pytest

from jarvis.brain.base import (
    BrainRequest,
    Done,
    Error,
    Quota,
    QuotaInfo,
    Status,
    Text,
    ToolUse,
)
from jarvis.tools.model import Context, ToolCall


def test_request_defaults_to_chat_sonnet_without_call() -> None:
    request = BrainRequest(text="hola")

    assert request.context is Context.CHAT
    assert request.exact_call is None
    assert request.model == "sonnet"


def test_exact_request_requires_the_authorized_call() -> None:
    with pytest.raises(ValueError):
        BrainRequest(text="deshacer", context=Context.EXACT)


def test_exact_request_with_call_is_accepted() -> None:
    call = ToolCall("mcp__claude_ai_Notion__notion-create-pages", {"parent": "x"})

    request = BrainRequest(text="deshacer", context=Context.EXACT, exact_call=call)

    assert request.exact_call == call


def test_request_and_events_are_frozen() -> None:
    request = BrainRequest(text="hola")
    event = Text(delta="hola")

    # setattr with a variable name: a literal name would trip ruff B010 and pyright's frozen check.
    field = "text"
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(request, field, "otro")
    field = "delta"
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(event, field, "otro")


def test_events_carry_only_their_declared_fields() -> None:
    quota = QuotaInfo(
        five_hour_pct=22.0,
        seven_day_pct=5.0,
        five_hour_resets_at=1797221400,
        seven_day_resets_at=1797642000,
    )

    assert Status(state="thinking").state == "thinking"
    assert ToolUse(name="n", allowed=False, reason="r", rule="catalog").rule == "catalog"
    assert Quota(info=quota).info is quota
    assert Done(session_id=None).session_id is None
    assert Error(kind="no_cassette", message="m").kind == "no_cassette"
    assert {f.name for f in dataclasses.fields(QuotaInfo)} == {
        "five_hour_pct",
        "seven_day_pct",
        "five_hour_resets_at",
        "seven_day_resets_at",
    }
