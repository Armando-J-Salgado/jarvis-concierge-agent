import pytest

from jarvis.tools.prohibitions import PROHIBITED_TOOL_NAMES, prohibition_label

PERMANENT = {
    "mcp__claude_ai_Gmail__send_message",
    "mcp__claude_ai_Gmail__reply",
    "mcp__claude_ai_Gmail__forward",
    "mcp__claude_ai_Gmail__create_draft",
    "mcp__claude_ai_Gmail__update_draft",
    "mcp__claude_ai_Gmail__delete_draft",
}


def test_the_explicit_list_has_every_name_of_d037() -> None:
    assert len(PROHIBITED_TOOL_NAMES) == 24
    assert len(set(PROHIBITED_TOOL_NAMES)) == len(PROHIBITED_TOOL_NAMES)


def test_explicit_list_holds_full_names_with_no_wildcards() -> None:
    for name in PROHIBITED_TOOL_NAMES:
        assert name.startswith("mcp__claude_ai_")
        assert "*" not in name


@pytest.mark.parametrize("name", PROHIBITED_TOOL_NAMES)
def test_every_listed_name_is_prohibited_with_a_known_label(name: str) -> None:
    label = prohibition_label(name)

    assert label in {"permanent", "v1"}


@pytest.mark.parametrize("name", sorted(PERMANENT))
def test_sending_and_drafts_are_labelled_permanent(name: str) -> None:
    assert prohibition_label(name) == "permanent"


def test_the_rest_of_the_explicit_list_is_labelled_v1() -> None:
    for name in PROHIBITED_TOOL_NAMES:
        if name not in PERMANENT:
            assert prohibition_label(name) == "v1", name


@pytest.mark.parametrize(
    "name",
    [
        "mcp__claude_ai_Google_Docs__create_document",
        "mcp__claude_ai_Google_Sheets__get_range",
        "mcp__claude_ai_Google_Drive__search_files",
        "mcp__claude_ai_Claude_Docs__read",
    ],
)
def test_connector_prefixes_prohibit_every_tool_under_them(name: str) -> None:
    assert prohibition_label(name) == "v1"


@pytest.mark.parametrize(
    "name",
    [
        "mcp__claude_ai_Notion__notion-calendar-create-event",
        "mcp__claude_ai_Notion__notion-calendar-anything",
    ],
)
def test_notion_calendar_prefix_is_prohibited(name: str) -> None:
    assert prohibition_label(name) == "v1"


@pytest.mark.parametrize(
    "name",
    [
        "mcp__claude_ai_Gmail__search_threads",
        "mcp__claude_ai_Gmail__label_message",
        "mcp__claude_ai_Google_Calendar__create_event",
        "mcp__claude_ai_Google_Calendar__delete_event",
        "mcp__claude_ai_Notion__notion-fetch",
        "mcp__claude_ai_Notion__notion-delete-pages",
        "ToolSearch",
        "WebSearch",
    ],
)
def test_allowed_tools_are_not_prohibited(name: str) -> None:
    assert prohibition_label(name) is None
