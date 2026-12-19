from typing import Any

import pytest

from jarvis.tools.model import Target
from jarvis.tools.targets import (
    TargetError,
    calendar_or_primary,
    gmail_label_name,
    gmail_message,
    gmail_thread,
    local_field,
    local_fixed,
    normalize_notion_id,
    notion_create_parent,
    notion_database_parent,
    notion_field,
    notion_id_list,
    notion_move_destinations,
    notion_query_source,
    notion_view_destination,
    notion_view_url_ids,
)

HEX = "0123456789abcdef0123456789abcdef"
DASHED = "01234567-89ab-cdef-0123-456789abcdef"


# ---- Notion id normalization (D-043 destinations) ----------------------------


@pytest.mark.parametrize(
    "raw",
    [
        HEX,
        DASHED,
        DASHED.upper(),
        f"collection://{DASHED}",
        f"https://www.notion.so/Mi-pagina-{HEX}",
        f"https://notion.so/workspace/Mi-pagina-{DASHED}",
        f"https://www.notion.so/?p={DASHED}",
        f"https://app.notion.com/p/{HEX}?pvs=204",
        f"https://app.notion.com/p/{DASHED}",
        f"  {HEX}  ",
    ],
)
def test_normalize_notion_id_accepts_the_supported_forms(raw: str) -> None:
    assert normalize_notion_id(raw) == HEX


@pytest.mark.parametrize(
    "raw",
    [
        "",
        "123",
        "not-an-id",
        "0123456789abcdef0123456789abcdeg",
        f"http://www.notion.so/Page-{HEX}",
        f"https://example.com/Page-{HEX}",
        f"https://notion.so.example.com/Page-{HEX}",
        f"https://app.notion.com.example.com/p/{HEX}",
        "https://www.notion.so/no-id-here",
        123,
        None,
    ],
)
def test_normalize_notion_id_rejects_anything_else(raw: Any) -> None:
    with pytest.raises(TargetError):
        normalize_notion_id(raw)


# ---- single-field extractors -------------------------------------------------


def test_gmail_message_extracts_the_message_id() -> None:
    assert gmail_message({"messageId": "18f2a"}) == [Target("gmail_message", "18f2a")]


def test_gmail_message_rejects_missing_or_malformed_id() -> None:
    for value in (None, "", "bad id with spaces", 7):
        with pytest.raises(TargetError):
            gmail_message({"messageId": value})


def test_gmail_thread_extracts_the_thread_id() -> None:
    assert gmail_thread({"threadId": "18f2b"}) == [Target("gmail_thread", "18f2b")]


def test_gmail_label_name_extracts_the_display_name() -> None:
    assert gmail_label_name({"displayName": "jarvis-test/x"}) == [
        Target("gmail_label_name", "jarvis-test/x")
    ]


def test_gmail_label_name_rejects_empty_name() -> None:
    with pytest.raises(TargetError):
        gmail_label_name({"displayName": "   "})


def test_calendar_without_calendar_id_targets_primary() -> None:
    assert calendar_or_primary({}) == [Target("calendar", "primary")]


def test_calendar_with_explicit_id_targets_that_calendar() -> None:
    assert calendar_or_primary({"calendarId": "abc@group.calendar.google.com"}) == [
        Target("calendar", "abc@group.calendar.google.com")
    ]


def test_calendar_with_empty_id_fails_instead_of_falling_back_to_primary() -> None:
    with pytest.raises(TargetError):
        calendar_or_primary({"calendarId": ""})


def test_notion_field_normalizes_the_named_field() -> None:
    extract = notion_field("page_id")

    assert extract({"page_id": DASHED}) == [Target("notion", HEX)]


def test_notion_field_fails_when_the_field_is_missing() -> None:
    with pytest.raises(TargetError):
        notion_field("data_source_id")({})


def test_notion_id_list_returns_one_target_per_id() -> None:
    assert notion_id_list("page_ids")({"page_ids": [HEX, DASHED]}) == [
        Target("notion", HEX),
        Target("notion", HEX),
    ]


@pytest.mark.parametrize("value", [[], ["bad"], "not-a-list", None])
def test_notion_id_list_fails_on_empty_or_malformed_lists(value: Any) -> None:
    with pytest.raises(TargetError):
        notion_id_list("page_ids")({"page_ids": value})


# ---- parents -----------------------------------------------------------------


def test_create_parent_without_parent_is_the_workspace() -> None:
    assert notion_create_parent({"pages": []}) == [Target("workspace", "workspace")]


def test_create_parent_in_draft_mode_is_the_workspace_even_with_a_parent() -> None:
    result = notion_create_parent({"creation_mode": "draft", "parent": {"page_id": HEX}})

    assert result == [Target("workspace", "workspace")]


def test_create_parent_with_page_id_targets_that_page() -> None:
    result = notion_create_parent({"parent": {"page_id": DASHED}})

    assert result == [Target("notion", HEX)]


@pytest.mark.parametrize(
    "parent",
    [
        "elsewhere",
        {},
        {"page_id": HEX, "database_id": HEX},
        {"page_id": "bad"},
        {"unknown": HEX},
    ],
)
def test_create_parent_fails_on_anything_it_cannot_resolve(parent: Any) -> None:
    with pytest.raises(TargetError):
        notion_create_parent({"parent": parent})


def test_database_parent_without_parent_is_the_workspace() -> None:
    assert notion_database_parent({}) == [Target("workspace", "workspace")]


def test_database_parent_takes_only_a_page_parent() -> None:
    assert notion_database_parent({"parent": {"page_id": HEX}}) == [Target("notion", HEX)]
    with pytest.raises(TargetError):
        notion_database_parent({"parent": {"data_source_id": HEX}})


def test_move_destinations_include_every_item_and_the_new_parent() -> None:
    result = notion_move_destinations(
        {"page_or_database_ids": [HEX], "new_parent": {"page_id": DASHED}}
    )

    assert result == [Target("notion", HEX), Target("notion", HEX)]


def test_move_to_workspace_is_a_workspace_destination() -> None:
    result = notion_move_destinations(
        {"page_or_database_ids": [HEX], "new_parent": {"type": "workspace"}}
    )

    assert result[-1] == Target("workspace", "workspace")


def test_move_fails_without_a_new_parent() -> None:
    with pytest.raises(TargetError):
        notion_move_destinations({"page_or_database_ids": [HEX]})


# ---- source of a read (used for provenance only) -----------------------------


WORKSPACE = Target("workspace", "workspace")


def test_create_parent_in_memory_is_the_workspace() -> None:
    assert notion_create_parent({"parent": "memory", "pages": []}) == [WORKSPACE]


def test_create_parent_in_teamspace_is_the_workspace() -> None:
    assert notion_create_parent({"parent": {"teamspace_id": DASHED}}) == [WORKSPACE]


def test_create_parent_with_data_source_targets_that_data_source() -> None:
    result = notion_create_parent({"parent": {"type": "data_source_id", "data_source_id": DASHED}})

    assert result == [Target("notion", HEX)]


def test_create_parent_with_database_id_targets_that_database() -> None:
    result = notion_create_parent({"parent": {"type": "database_id", "database_id": DASHED}})

    assert result == [Target("notion", HEX)]


# ---- query source: real shapes of notion-query-data-sources (plan § 1.4) ------

VIEW_URL = f"https://app.notion.com/p/{HEX}?v=4396ca635937813eabd2000c5b25fa74"


def test_query_source_of_rows_mode_is_its_single_data_source() -> None:
    value = {"data": {"mode": "rows", "data_source_url": f"collection://{DASHED}", "limit": 100}}

    assert notion_query_source(value) == HEX


def test_query_source_of_view_mode_is_the_database_of_its_view_url() -> None:
    value = {"data": {"mode": "view", "view_url": VIEW_URL, "page_size": 100}}

    assert notion_query_source(value) == HEX


@pytest.mark.parametrize(
    "value",
    [
        {"data": {"mode": "sql", "data_source_urls": [f"collection://{DASHED}"], "query": "x"}},
        {"data": {"data_source_urls": [f"collection://{DASHED}"], "query": "x"}},
        {"data": {"mode": "view", "view_url": f"view://{DASHED}"}},
        {"data": {"mode": "view", "view_url": f"https://app.notion.com/p/{HEX}"}},
        {
            "data": {
                "mode": "rows",
                "data_source_url": f"collection://{DASHED}",
                "data_source_urls": [],
            }
        },
        {"data": {"mode": "rows", "data_source_url": "bad"}},
        {"data": {"mode": "rows"}},
        {"data_source_url": f"collection://{DASHED}"},
        {"id": DASHED},
        {},
    ],
)
def test_query_source_is_none_outside_a_single_rows_source(value: dict[str, Any]) -> None:
    assert notion_query_source(value) is None


# ---- destination of notion-create-view (D-041) --------------------------------


def test_view_destination_is_its_parent_page() -> None:
    assert notion_view_destination({"parent_page_id": DASHED}) == [Target("notion", HEX)]


def test_view_destination_is_its_database() -> None:
    assert notion_view_destination({"database_id": HEX}) == [Target("notion", HEX)]


@pytest.mark.parametrize(
    "value",
    [
        {},
        {"parent_page_id": HEX, "database_id": HEX},
        {"parent_page_id": "bad"},
        {"dashboard_view_id": "view-1"},
        {"dashboard_view_id": "view-1", "database_id": HEX},
    ],
)
def test_view_destination_needs_exactly_one_readable_container(value: dict[str, Any]) -> None:
    with pytest.raises(TargetError):
        notion_view_destination(value)


# ---- destination of local tools (D-056) ---------------------------------------


def test_local_field_targets_the_local_id() -> None:
    assert local_field("todo_id")({"todo_id": "todo-1"}) == [Target("local", "todo-1")]


@pytest.mark.parametrize("value", [None, "", "has space", 7, "x" * 129])
def test_local_field_fails_on_missing_or_malformed_id(value: Any) -> None:
    with pytest.raises(TargetError):
        local_field("todo_id")({"todo_id": value})


def test_local_fixed_targets_its_fixed_identifier() -> None:
    assert local_fixed("projects")({"anything": 1}) == [Target("local", "projects")]


# ---- view URLs of Projects and TO-DOs (D-060) ------------------------------------

VIEW_ID = "4396ca635937813eabd2000c5b25fa74"


def test_view_url_gives_the_database_and_the_view_ids() -> None:
    assert notion_view_url_ids(f"https://app.notion.com/p/{HEX}?v={VIEW_ID}") == (HEX, VIEW_ID)


def test_view_url_accepts_a_workspace_title_before_the_id() -> None:
    url = f"https://www.notion.so/team/Open-{HEX}?v={VIEW_ID}"

    assert notion_view_url_ids(url) == (HEX, VIEW_ID)


@pytest.mark.parametrize(
    "url",
    [
        f"http://app.notion.com/p/{HEX}?v={VIEW_ID}",
        f"https://example.com/p/{HEX}?v={VIEW_ID}",
        f"https://app.notion.com/p/{HEX}",
        f"https://app.notion.com/p/{HEX}?v=bad",
        f"https://app.notion.com/?v={VIEW_ID}",
        f"https://app.notion.com/p/nothex?v={VIEW_ID}",
        "",
    ],
)
def test_view_url_without_a_database_or_a_view_is_none(url: str) -> None:
    assert notion_view_url_ids(url) is None
