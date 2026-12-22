"""Names in the action descriptions (F-03): the name comes from the call or the cache, is cut to a
reasonable length, and a missing name leaves the generic description to the caller."""

from support_todos import PROJECT_DS, TODO_DS, sources

from jarvis.actions.describe import (
    MAX_NAME_LENGTH,
    clip_name,
    describe_calendar_update,
    describe_notion_write,
    describe_todo_status,
    named,
)
from jarvis.config.schemas import NotionSources
from jarvis.tools.model import ToolCall
from jarvis.tools.names import NOTION_CREATE_PAGES, NOTION_PREFIX


def _create(parent_ds: str, name: object) -> ToolCall:
    return ToolCall(
        name=NOTION_CREATE_PAGES,
        input={
            "parent": {"type": "data_source_id", "data_source_id": parent_ds},
            "pages": [{"properties": {"Name": name}}],
        },
    )


def test_clip_name_collapses_spaces_and_keeps_short_names() -> None:
    assert clip_name("  Review   Smoke\n") == "Review Smoke"


def test_clip_name_cuts_a_long_name_with_an_ellipsis() -> None:
    clipped = clip_name("x" * 200)

    assert clipped is not None
    assert len(clipped) == MAX_NAME_LENGTH
    assert clipped.endswith("…")


def test_clip_name_of_a_blank_name_is_none() -> None:
    assert clip_name("   ") is None


def test_named_fills_the_template_or_gives_none() -> None:
    assert named("Created project {name}", "Review Smoke") == "Created project Review Smoke"
    assert named("Created project {name}", None) is None


def test_todo_status_names_the_todo_and_the_new_status() -> None:
    assert describe_todo_status("Pay the bill", "finished") == "Marked Pay the bill as finished"
    assert describe_todo_status("Pay the bill", "in_progress") == (
        "Marked Pay the bill as in progress"
    )
    assert describe_todo_status(None, "finished") is None


def test_a_page_in_the_todos_base_is_named_as_a_todo() -> None:
    call = _create(TODO_DS, "Check smoke output")

    assert describe_notion_write(call, sources()) == "Added TO-DO Check smoke output"


def test_a_page_in_the_projects_base_is_named_as_a_project() -> None:
    call = _create(PROJECT_DS, "Review Smoke")

    assert describe_notion_write(call, sources()) == "Created project Review Smoke"


def test_a_page_in_another_base_keeps_the_generic_description() -> None:
    assert describe_notion_write(_create("other-ds", "Algo"), sources()) is None


def test_a_page_without_a_text_name_keeps_the_generic_description() -> None:
    assert describe_notion_write(_create(TODO_DS, 42), sources()) is None


def test_a_batch_of_pages_keeps_the_generic_description() -> None:
    call = ToolCall(
        name=NOTION_CREATE_PAGES,
        input={
            "parent": {"type": "data_source_id", "data_source_id": TODO_DS},
            "pages": [{"properties": {"Name": "a"}}, {"properties": {"Name": "b"}}],
        },
    )

    assert describe_notion_write(call, sources()) is None


def test_other_calls_keep_the_generic_description() -> None:
    call = ToolCall(name=NOTION_PREFIX + "notion-update-page", input={"page_id": "p"})

    assert describe_notion_write(call, sources()) is None


def test_a_profile_without_the_bases_names_nothing() -> None:
    assert describe_notion_write(_create(TODO_DS, "x"), NotionSources()) is None


def test_a_long_name_in_a_description_is_cut() -> None:
    call = _create(TODO_DS, "y" * 300)

    description = describe_notion_write(call, sources())

    assert description is not None
    assert len(description) <= len("Added TO-DO ") + MAX_NAME_LENGTH


# ---- calendar edits (D-068): "Moved X to 11:00", "Renamed X to Y" -------------


def test_a_rename_names_the_old_and_the_new_title() -> None:
    call = ToolCall(
        "mcp__claude_ai_Google_Calendar__update_event", {"eventId": "e", "summary": "Standup"}
    )

    assert describe_calendar_update(call, "Team sync") == "Renamed Team sync to Standup"


def test_a_time_change_names_the_title_and_the_new_hour() -> None:
    call = ToolCall(
        "mcp__claude_ai_Google_Calendar__update_event",
        {
            "eventId": "e",
            "startTime": "2026-12-23T11:00:00-06:00",
            "endTime": "2026-12-23T11:30:00-06:00",
        },
    )

    assert describe_calendar_update(call, "Team sync") == "Moved Team sync to 11:00"


def test_a_time_change_on_an_all_day_event_keeps_the_generic_description() -> None:
    call = ToolCall(
        "mcp__claude_ai_Google_Calendar__update_event",
        {"eventId": "e", "startTime": "2026-12-24", "allDay": True},
    )

    assert describe_calendar_update(call, "Holiday") is None


def test_an_edit_without_a_known_title_keeps_the_generic_description() -> None:
    call = ToolCall(
        "mcp__claude_ai_Google_Calendar__update_event", {"eventId": "e", "summary": "x"}
    )

    assert describe_calendar_update(call, None) is None


def test_an_edit_of_other_fields_keeps_the_generic_description() -> None:
    call = ToolCall(
        "mcp__claude_ai_Google_Calendar__update_event",
        {"eventId": "e", "location": "Room 5"},
    )

    assert describe_calendar_update(call, "Team sync") is None


def test_a_long_title_is_cut_in_the_description() -> None:
    call = ToolCall(
        "mcp__claude_ai_Google_Calendar__update_event", {"eventId": "e", "summary": "New"}
    )

    text = describe_calendar_update(call, "T" * 200)

    assert text is not None
    assert len(text) < 120
    assert "New" in text
