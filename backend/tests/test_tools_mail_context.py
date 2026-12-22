"""The mail context (D-080): the classification sees only the ``mail_classes`` tool. Every other
tool is refused in that context, connector, web, local or prohibited, even when it is loaded."""

import pytest
from support_mail import call, gate

from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import LOCAL_PREFIX, MAIL_CLASSES, TOOL_SEARCH

MAIL = FilterContext(Context.MAIL, "staging", None)


def test_the_classes_tool_is_allowed_in_the_mail_context() -> None:
    decision = gate().decide(ToolCall(MAIL_CLASSES, {"classes": []}), MAIL)

    assert decision.allow is True


@pytest.mark.parametrize(
    "tool",
    [
        call("search_threads", query="in:inbox"),
        call("trash_message", messageId="msg0000000000001"),
        call("send_message", to=["x@example.com"]),
        ToolCall("WebSearch", {"query": "x"}),
        ToolCall(LOCAL_PREFIX + "news_read", {}),
        ToolCall(LOCAL_PREFIX + "mail_triage", {}),
        ToolCall(LOCAL_PREFIX + "mail_read", {}),
        ToolCall(LOCAL_PREFIX + "mail_rule_propose", {}),
    ],
)
def test_any_other_tool_is_refused_in_the_mail_context(tool: ToolCall) -> None:
    decision = gate().decide(tool, MAIL)

    assert decision.allow is False
    assert decision.rule in {"context", "catalog", "global_prohibition"}


def test_toolsearch_loads_only_the_classes_tool() -> None:
    allowed = ToolCall(TOOL_SEARCH, {"query": f"select:{MAIL_CLASSES}"})
    other = ToolCall(TOOL_SEARCH, {"query": "select:mcp__claude_ai_Gmail__search_threads"})
    keyword = ToolCall(TOOL_SEARCH, {"query": "gmail"})

    assert gate().decide(allowed, MAIL).allow is True
    assert gate().decide(other, MAIL).allow is False
    assert gate().decide(keyword, MAIL).allow is False
