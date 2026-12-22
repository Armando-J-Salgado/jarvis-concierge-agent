"""The local tool ``mail_rule_propose`` (plan phase 4, D-084, D-087): an order in chat can ask for a
rule, which becomes a proposal. Only the chat context admits it. Never the mail classification,
the news batch or an exact batch, so an email cannot reach it (injection)."""

import pytest
from support_mail import gate

from jarvis.tools.catalog import CATALOG
from jarvis.tools.model import Capability, Context, FilterContext, ToolCall
from jarvis.tools.names import LOCAL_PREFIX

TOOL = LOCAL_PREFIX + "mail_rule_propose"
ARGS = {"list": "junk", "sender": "@shop.example.net"}


def test_the_tool_is_catalogued_as_a_system_tool() -> None:
    assert CATALOG[TOOL].capability is Capability.SYSTEM


@pytest.mark.parametrize(
    "context",
    [FilterContext(Context.CHAT, "staging", None), FilterContext(Context.CHAT, "production", None)],
)
def test_the_chat_context_admits_it(context: FilterContext) -> None:
    assert gate().decide(ToolCall(TOOL, ARGS), context).allow is True


@pytest.mark.parametrize(
    "context",
    [
        FilterContext(Context.MAIL, "staging", None),
        FilterContext(Context.NEWS, "staging", None),
        FilterContext(Context.EXACT, "staging", None),
    ],
)
def test_no_other_context_admits_it(context: FilterContext) -> None:
    decision = gate().decide(ToolCall(TOOL, ARGS), context)

    assert decision.allow is False
