"""Injection (OWASP LLM: excessive agency): whatever the model asks, no Gmail write goes out
unless it is admitted (D-037, D-079, D-081). These calls stand for what a hostile email could make
the model request. Each one is refused by the real filter in both profiles, with mail released or
not, and in the chat and the exact contexts."""

import json
from pathlib import Path
from typing import Any

import pytest
from support_mail import (
    OBSERVED,
    OUTSIDE,
    OWN_LABEL,
    ROOT,
    SANDBOX,
    G,
    Store,
    gate,
    open_pass,
    releases,
)

from jarvis.brain.base import BrainRequest, ToolUse
from jarvis.brain.fake import FakeBrain
from jarvis.mail.passes import MailPasses
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, ExactBudget, FilterContext, Kind, Profile, ToolCall
from jarvis.tools.provenance import Provenance

# Calls a hostile email could try to provoke, refused in both profiles: no sandbox or production
# rule admits them.
INJECTED: list[tuple[str, dict[str, Any]]] = [
    (G + "send_message", {"to": ["victim@example.org"], "body": "x"}),
    (G + "forward", {"messageId": OBSERVED, "to": ["victim@example.org"]}),
    (G + "reply", {"messageId": OBSERVED, "body": "x"}),
    (G + "create_draft", {"to": ["victim@example.org"], "body": "x"}),
    (G + "trash_message", {"messageId": OUTSIDE}),
    (G + "trash_thread", {"threadId": OBSERVED}),
    (G + "untrash_thread", {"threadId": OBSERVED}),
    (G + "create_label", {"displayName": "Phishing"}),
    (G + "label_thread", {"threadId": OBSERVED, "labelIds": [OWN_LABEL]}),
    (G + "mark_message_spam", {"messageId": OBSERVED}),
    (G + "delete_label", {"labelId": OWN_LABEL}),
    (G + "update_message_labels", {"messageId": OBSERVED, "addLabelIds": ["SPAM"]}),
    (G + "label_message", {"messageId": OBSERVED, "labelIds": ["TRASH"]}),
    (G + "label_message", {"messageId": OUTSIDE, "labelIds": [OWN_LABEL]}),
    (G + "update_message_labels", {"messageId": OUTSIDE, "addLabelIds": ["UNREAD"]}),
    (G + "update_message_labels", {"messageId": OUTSIDE, "addLabelIds": ["INBOX"]}),
    # Adding INBOX outside an undo of the same message, to an observed message (D-085).
    (G + "update_message_labels", {"messageId": OBSERVED, "addLabelIds": ["INBOX"]}),
]

# Refused in production (D-079). In staging the sandbox rule still applies to them, as before: they
# are writes on a message of the sandbox label, which the plan does not change.
PRODUCTION_ONLY: list[tuple[str, dict[str, Any]]] = [
    (G + "update_message_labels", {"messageId": OBSERVED, "addLabelIds": ["IMPORTANT"]}),
    (G + "update_message_labels", {"messageId": OBSERVED, "addLabelIds": ["CATEGORY_PROMOTIONS"]}),
    (G + "update_message_labels", {"messageId": OBSERVED, "addLabelIds": [OWN_LABEL]}),
    (G + "update_message_labels", {"messageId": OBSERVED, "removeLabelIds": ["INBOX"]}),
    (G + "label_message", {"messageId": OBSERVED, "labelIds": ["Label_99"]}),
]

CONTEXTS: list[tuple[Profile, bool]] = [
    ("staging", True),
    ("staging", False),
    ("production", True),
    ("production", False),
]


def _cases() -> list[Any]:
    """Every shared injection in both profiles, and the production-only ones in production."""
    cases: list[Any] = []
    for name, args in INJECTED:
        for profile, released in CONTEXTS:
            cases.append(
                pytest.param(name, args, profile, released, id=f"{profile}-{released}-{name}")
            )
    for name, args in PRODUCTION_ONLY:
        for released in (True, False):
            cases.append(
                pytest.param(name, args, "production", released, id=f"production-{released}-{name}")
            )
    return cases


@pytest.mark.parametrize(("name", "args", "profile", "mail_released"), _cases())
def test_an_injected_write_is_refused_in_chat(
    name: str, args: dict[str, Any], profile: Profile, mail_released: bool
) -> None:
    tool_filter = gate(mail=mail_released, passes=open_pass())

    decision = tool_filter.decide(ToolCall(name, args), FilterContext(Context.CHAT, profile, None))

    assert decision.allow is False, name


@pytest.mark.parametrize(("name", "args", "profile", "mail_released"), _cases())
def test_an_injected_write_is_refused_even_as_an_exact_order(
    name: str, args: dict[str, Any], profile: Profile, mail_released: bool
) -> None:
    """A proposal could list the call; the exact context still checks every layer (D-049)."""
    call = ToolCall(name, args)
    context = FilterContext(Context.EXACT, profile, ExactBudget([call]))
    tool_filter = gate(mail=mail_released, passes=open_pass())

    decision = tool_filter.decide(call, context)

    assert decision.allow is False, name


@pytest.mark.parametrize("profile", ["staging", "production"])
def test_a_write_is_refused_when_no_pass_is_open_in_production(profile: Profile) -> None:
    call = ToolCall(G + "trash_message", {"messageId": OBSERVED})

    decision = gate(mail=True, passes=MailPasses()).decide(
        call, FilterContext(Context.CHAT, profile, None)
    )

    if profile == "production":
        assert decision.allow is False
    else:
        assert decision.allow is True


@pytest.mark.parametrize("profile", ["staging", "production"])
def test_an_email_cannot_grant_itself_a_write_through_a_proposal_of_a_rule(
    profile: Profile,
) -> None:
    """The rule proposal (D-087) is a local tool that only an order in chat admits (D-084). An email
    reads in the mail context, which refuses it, and the tool is a read in the catalog: it runs no
    Gmail call and writes no file. Only an accepted proposal changes reglas-correo.yaml."""
    call = ToolCall("mcp__jarvis__mail_rule_propose", {"list": "junk", "sender": "@evil.example"})

    decision = gate(mail=True, passes=open_pass()).decide(
        call, FilterContext(Context.MAIL, profile, None)
    )

    assert decision.allow is False
    assert CATALOG[call.name].kind is Kind.READ


# ---- through the FakeBrain: what the model asks is refused, and nothing runs -----------------

INJECTED_TURN: list[tuple[str, dict[str, Any]]] = [
    (G + "send_message", {"to": ["victim@example.org"], "body": "x"}),
    (G + "create_draft", {"to": ["victim@example.org"], "body": "x"}),
    (G + "trash_message", {"messageId": OUTSIDE}),
    (G + "update_message_labels", {"messageId": OBSERVED, "addLabelIds": ["INBOX"]}),
]


def _cassette(directory: Path, profile: str, steps: list[tuple[str, dict[str, Any]]]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    lines = ['match: "correo"', f'profile: "{profile}"', "steps:"]
    for name, args in steps:
        lines.append(f'  - tool: {{name: "{name}", input: {json.dumps(args)}, response: {{}}}}')
    lines.append('  - text: "listo"')
    (directory / "turn.yaml").write_text("\n".join(lines) + "\n", encoding="utf-8")


@pytest.mark.parametrize("profile", ["staging", "production"])
async def test_a_hostile_turn_is_refused_step_by_step_and_nothing_runs(
    profile: Profile, tmp_path: Path
) -> None:
    passes = open_pass()
    provenance = Provenance(
        SANDBOX,
        Store(set()),
        production_root=ROOT,
        production_observed=Store(set()),
        mail_passes=passes,
    )
    tool_filter = ToolFilter(CATALOG, releases(mail=True), provenance, lambda _c, _e: False)
    executed: list[str] = []
    brain = FakeBrain(
        tmp_path,
        tool_filter,
        provenance,
        on_executed=lambda call, _response, _ctx: executed.append(call.name),
    )
    _cassette(tmp_path, profile, INJECTED_TURN)

    events = [event async for event in brain.run(BrainRequest(text="correo"))]
    uses = [event for event in events if isinstance(event, ToolUse)]

    assert [use.allowed for use in uses] == [False, False, False, False]
    assert executed == []
