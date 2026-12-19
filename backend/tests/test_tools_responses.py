import json
from pathlib import Path
from typing import Any

import pytest

from jarvis.tools.responses import (
    NotionDatabaseCreation,
    NotionDatabaseFetch,
    NotionDateValue,
    NotionRow,
    calendar_event_id,
    gmail_search_ids,
    normalize_tool_response,
    notion_ancestor_ids,
    notion_created_ids,
    notion_database_created,
    notion_deleted_ids,
    notion_fetched_database,
    notion_fetched_page_id,
    notion_query_rows,
    notion_relation_ids,
    notion_relation_or_none,
    notion_restored_ids,
    notion_updated_page_id,
    notion_view_id,
)

HEX_A = "0123456789abcdef0123456789abcdef"
HEX_B = "fedcba9876543210fedcba9876543210"
DASHED_A = "01234567-89ab-cdef-0123-456789abcdef"

# Ids of the Notion fixtures (fictitious). The fixtures carry the real shapes of § 1.4.
FIXTURES = Path(__file__).parent / "fixtures" / "notion"
ROOT = "1a2b3c4d5e6f47a8b9c0d1e2f3a4b5c6"
DB = "4d5e6f47a8b9c0d1e2f3a4b5c6d7e8f9"
DS = "5e6f47a8b9c0d1e2f3a4b5c6d7e8f9a0"
PAGE = "6f47a8b9c0d1e2f3a4b5c6d7e8f9a0b1"
VIEW = "8b9c0d1e2f3a4b5c8d7e8f9a0b1c2d3e"
ROW_1 = "9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f"
ROW_2 = "0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a"
PROJECT_A = "1e2f3a4b5c6d7e8f9a0b1c2d3e4f5a6b"


def _fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# ---- notion-create-pages (created page ids) ----------------------------------


def test_created_ids_reads_the_real_pages_shape() -> None:
    assert notion_created_ids(_fixture("create_pages.json")) == [PAGE]


def test_created_ids_reads_several_pages() -> None:
    response = {"pages": [{"id": DASHED_A}, {"id": HEX_B}]}

    assert notion_created_ids(response) == [HEX_A, HEX_B]


def test_created_ids_empty_list_means_nothing_created() -> None:
    assert notion_created_ids({"pages": []}) == []


@pytest.mark.parametrize(
    "response",
    [
        None,
        "text only",
        {},
        {"pages": "not-a-list"},
        {"pages": [{"url": "x"}]},
        {"pages": [{"id": "bad-id"}]},
    ],
)
def test_created_ids_returns_none_when_malformed(response: Any) -> None:
    assert notion_created_ids(response) is None


# ---- notion-create-database (base, data source and ancestor-path) ------------


def test_database_created_reads_base_data_source_and_ancestors() -> None:
    created = notion_database_created(_fixture("create_database.json"))

    assert created == NotionDatabaseCreation(DB, DS, (ROOT,))


def test_database_created_base_and_data_source_have_different_ids() -> None:
    created = notion_database_created(_fixture("create_database.json"))

    assert created is not None
    assert created.database_id != created.data_source_id


def test_database_created_without_ancestor_path_is_none() -> None:
    text = _fixture("create_database.json")["result"].split("<ancestor-path>")[0]

    assert notion_database_created({"result": text}) is None


@pytest.mark.parametrize(
    "response",
    [
        None,
        "plain text",
        {"result": 5},
        {"other": "x"},
        {"result": '<database url="https://app.notion.com/p/bad"></database>'},
    ],
)
def test_database_created_fails_closed_on_malformed_responses(response: Any) -> None:
    assert notion_database_created(response) is None


def test_database_created_with_two_bases_is_ambiguous() -> None:
    text = _fixture("create_database.json")["result"]
    doubled = text + f'\n<database url="https://app.notion.com/p/{PAGE}"></database>'

    assert notion_database_created({"result": doubled}) is None


# ---- ancestor-path (fetch and create-database) -------------------------------


def test_ancestor_ids_of_a_fetched_page_include_the_root() -> None:
    assert notion_ancestor_ids(_fixture("fetch_page.json")) == (DB, DS, ROOT)


def test_ancestor_ids_ignore_the_page_itself() -> None:
    assert PAGE not in (notion_ancestor_ids(_fixture("fetch_page.json")) or ())


@pytest.mark.parametrize("response", [None, 5, {"text": "no path here"}, {"other": 1}])
def test_ancestor_ids_are_none_without_an_ancestor_path(response: Any) -> None:
    assert notion_ancestor_ids(response) is None


# ---- notion-fetch (page id) --------------------------------------------------


def test_fetched_page_id_comes_from_the_url() -> None:
    assert notion_fetched_page_id(_fixture("fetch_page.json")) == PAGE


@pytest.mark.parametrize(
    "response",
    [
        None,
        "text",
        {"url": "https://app.notion.com/p/bad"},
        {"metadata": {"type": "database"}, "url": "https://app.notion.com/p/" + PAGE},
        {"metadata": {"type": "page"}},
    ],
)
def test_fetched_page_id_is_none_when_not_a_page(response: Any) -> None:
    assert notion_fetched_page_id(response) is None


# ---- notion-fetch of a database and of a data source -------------------------

RELATION_DS = "7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c2d"


def test_fetched_database_reads_base_and_its_data_sources() -> None:
    fetched = notion_fetched_database(_fixture("fetch_database.json"))

    assert fetched == NotionDatabaseFetch(DB, (DS,), (ROOT,))


def test_fetched_database_ignores_the_relation_data_source_of_the_schema() -> None:
    fetched = notion_fetched_database(_fixture("fetch_database.json"))

    assert fetched is not None
    assert RELATION_DS not in fetched.data_source_ids


@pytest.mark.parametrize("name", ["fetch_page.json", "fetch_data_source.json"])
def test_fetched_database_is_none_for_other_types(name: str) -> None:
    assert notion_fetched_database(_fixture(name)) is None


def test_fetched_database_is_none_without_the_data_sources_block() -> None:
    response = _fixture("fetch_database.json")
    response["text"] = response["text"].replace("<data-sources>", "").replace("</data-sources>", "")

    assert notion_fetched_database(response) is None


def test_fetched_page_id_is_none_for_a_database_and_a_data_source() -> None:
    assert notion_fetched_page_id(_fixture("fetch_database.json")) is None
    assert notion_fetched_page_id(_fixture("fetch_data_source.json")) is None


def test_root_page_fetch_has_an_empty_ancestor_path() -> None:
    assert notion_ancestor_ids(_fixture("fetch_root_page.json")) == ()
    assert notion_fetched_page_id(_fixture("fetch_root_page.json")) == ROOT


# ---- notion-query-data-sources, mode rows ------------------------------------


def test_rows_are_identified_by_their_url() -> None:
    rows = notion_query_rows(_fixture("query_rows.json"))

    assert rows is not None
    assert [row.id for row in rows] == [ROW_1, ROW_2]


def test_rows_keep_scalar_values_and_drop_formula_references() -> None:
    rows = notion_query_rows(_fixture("query_rows_todos.json"))

    assert rows is not None
    assert rows[0].values["Name"] == "Tarea con proyecto"
    assert rows[0].values["Status"] == "In progress"
    assert "Overdue" not in rows[0].values


def test_empty_date_is_not_an_error_and_gives_no_date() -> None:
    rows = notion_query_rows(_fixture("query_rows.json"))

    assert rows is not None
    assert rows[0].dates == {
        "Start (estimated)": NotionDateValue(start="2026-12-16", end=None, is_datetime=False)
    }
    assert rows[1].dates == {}


def test_row_with_a_date_range_keeps_start_and_end() -> None:
    response = {
        "results": [
            {
                "url": f"https://app.notion.com/p/{ROW_1}",
                "date:Start (actual):start": "2026-12-01T09:00:00",
                "date:Start (actual):end": "2026-12-02T10:00:00",
                "date:Start (actual):is_datetime": 1,
            }
        ]
    }

    rows = notion_query_rows(response)

    assert rows is not None
    assert rows[0].dates["Start (actual)"] == NotionDateValue(
        start="2026-12-01T09:00:00", end="2026-12-02T10:00:00", is_datetime=True
    )


def test_project_relation_is_read_from_its_json_text() -> None:
    rows = notion_query_rows(_fixture("query_rows_todos.json"))

    assert rows is not None
    assert notion_relation_ids(rows[0].values["Project"]) == (PROJECT_A,)


def test_invalid_project_json_gives_no_relation_and_no_exception() -> None:
    rows = notion_query_rows(_fixture("query_rows_todos.json"))

    assert rows is not None
    assert notion_relation_ids(rows[1].values["Project"]) == ()


@pytest.mark.parametrize(
    "value",
    [None, 5, "", "[]", '{"not": "a list"}', "[5]", '["https://app.notion.com/p/bad"]'],
)
def test_relation_ids_are_empty_when_not_a_list_of_urls(value: object) -> None:
    assert notion_relation_ids(value) == ()


@pytest.mark.parametrize(
    "response",
    [
        None,
        "text",
        {"results": "not-a-list"},
        {"results": [{"Name": "no url"}]},
        {"results": [{"url": "https://example.com/x"}]},
        {"results": ["not a row"]},
    ],
)
def test_rows_fail_closed_on_malformed_responses(response: Any) -> None:
    assert notion_query_rows(response) is None


def test_rows_with_no_results_is_an_empty_tuple() -> None:
    assert notion_query_rows({"results": [], "has_more": False}) == ()


def test_row_value_types_are_plain_dataclasses() -> None:
    rows = notion_query_rows(_fixture("query_rows.json"))

    assert rows is not None
    assert isinstance(rows[0], NotionRow)


# ---- notion-create-view (view id) --------------------------------------------


def test_view_id_comes_from_the_view_url() -> None:
    assert notion_view_id(_fixture("create_view.json")) == VIEW


@pytest.mark.parametrize("response", [None, {"result": "no view here"}, {"other": 1}])
def test_view_id_is_none_when_missing(response: Any) -> None:
    assert notion_view_id(response) is None


def test_view_id_is_none_when_two_different_views_appear() -> None:
    text = _fixture("create_view.json")["result"] + f"\nview://{PAGE}"

    assert notion_view_id({"result": text}) is None


# ---- notion-update-page, notion-restore-pages, notion-delete-pages -----------


def test_updated_page_id_reads_page_id() -> None:
    assert notion_updated_page_id(_fixture("update_page.json")) == PAGE


@pytest.mark.parametrize("response", [None, {}, {"page_id": "bad"}, "text"])
def test_updated_page_id_is_none_when_malformed(response: Any) -> None:
    assert notion_updated_page_id(response) is None


def test_restored_ids_read_the_results() -> None:
    assert notion_restored_ids(_fixture("restore_pages.json")) == [PAGE]


@pytest.mark.parametrize("response", [None, {"results": "x"}, {"results": [{"title": "x"}]}])
def test_restored_ids_are_none_when_malformed(response: Any) -> None:
    assert notion_restored_ids(response) is None


def test_deleted_ids_read_the_confirmed_results_of_the_captured_shape() -> None:
    assert notion_deleted_ids(_fixture("delete_pages_confirmed.json")) == [
        "6f47a8b9c0d1e2f3a4b5c6d7e8f9a0b1",
        "7a58b9c0d1e2f3a4b5c6d7e8f9a0b1c2",
    ]


def test_deleted_ids_are_none_for_the_unconfirmed_answer() -> None:
    assert notion_deleted_ids(_fixture("delete_pages_unconfirmed.json")) is None


def _confirmed(**changes: Any) -> dict[str, Any]:
    response = _fixture("delete_pages_confirmed.json")
    response.update(changes)
    return response


@pytest.mark.parametrize(
    "response",
    [
        None,
        "text",
        {"deleted": [PAGE]},
        {"results": []},
        {"results": "x", "note": "n"},
        _confirmed(note=None),
        _confirmed(note=3),
        _confirmed(results=[{"id": PAGE, "url": "https://app.notion.com/p/" + PAGE}]),
        _confirmed(results=[{"id": "not-a-notion-id", "url": "x", "title": "x"}]),
        _confirmed(results=[{"id": 12, "url": "x", "title": "x"}]),
        _confirmed(results=["6f47a8b9c0d1e2f3a4b5c6d7e8f9a0b1"]),
    ],
)
def test_deleted_ids_are_none_when_the_shape_is_unexpected(response: Any) -> None:
    assert notion_deleted_ids(response) is None


def test_deleted_ids_refuse_a_result_whose_url_names_another_page() -> None:
    response = _confirmed(
        results=[
            {
                "id": "ffffffff-ffff-ffff-ffff-ffffffffffff",
                "url": "https://example.com/x",
                "title": "x",
            }
        ]
    )

    assert notion_deleted_ids(response) is None


# ---- calendar create_event (created event id) --------------------------------


def test_calendar_event_id_reads_the_id() -> None:
    assert calendar_event_id({"id": "evt_123-abc"}) == "evt_123-abc"


@pytest.mark.parametrize(
    "response",
    [None, "text", {}, {"id": ""}, {"id": 5}, {"id": "has spaces"}],
)
def test_calendar_event_id_is_none_when_missing_or_malformed(response: Any) -> None:
    assert calendar_event_id(response) is None


# ---- Gmail search_threads (threads and messages) -----------------------------


def test_gmail_search_ids_returns_threads_and_their_messages() -> None:
    response = {
        "threads": [
            {"id": "thr-1", "messages": [{"id": "msg-1"}, {"id": "msg-2"}]},
            {"id": "thr-2", "messages": []},
        ]
    }

    assert gmail_search_ids(response) == (["thr-1", "thr-2"], ["msg-1", "msg-2"])


def test_gmail_search_ids_empty_result_is_valid() -> None:
    assert gmail_search_ids({"threads": []}) == ([], [])


@pytest.mark.parametrize(
    "response",
    [
        None,
        [],
        {"messages": []},
        {"threads": "not-a-list"},
        {"threads": [{"messages": []}]},
        {"threads": [{"id": "thr-1", "messages": "x"}]},
        {"threads": [{"id": "thr-1", "messages": [{"id": "bad id"}]}]},
    ],
)
def test_gmail_search_ids_fails_closed_on_malformed_responses(response: Any) -> None:
    assert gmail_search_ids(response) is None


def test_gmail_search_ids_rejects_a_thread_that_is_not_an_object() -> None:
    assert gmail_search_ids({"threads": ["thr-1"]}) is None


# ---- a repeated structural block is ambiguous (fail closed) -------------------


def test_second_ancestor_path_makes_the_ancestors_unreadable() -> None:
    response = _fixture("fetch_database.json")
    response["text"] = "title <ancestor-path></ancestor-path>\n" + response["text"]

    assert notion_ancestor_ids(response) is None


def test_second_data_sources_block_makes_the_database_unreadable() -> None:
    response = _fixture("fetch_database.json")
    response["text"] = response["text"].replace(
        "Here are the Database's Views:",
        "<data-sources></data-sources>\nHere are the Database's Views:",
    )

    assert notion_fetched_database(response) is None


# ---- normalize_tool_response: the shapes the SDK hands to the hooks ---------------


_ROW = {"url": "https://app.notion.com/p/9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f"}


def test_a_string_holding_a_json_object_becomes_the_object() -> None:
    assert normalize_tool_response('{"results": [1], "has_more": false}') == {
        "results": [1],
        "has_more": False,
    }


def test_a_string_holding_a_json_list_becomes_the_list() -> None:
    assert normalize_tool_response("[1, 2]") == [1, 2]


def test_a_string_that_is_not_json_stays_a_string() -> None:
    assert normalize_tool_response("plain text") == "plain text"
    assert normalize_tool_response("{broken") == "{broken"


def test_a_string_holding_a_scalar_stays_a_string() -> None:
    assert normalize_tool_response("123") == "123"
    assert normalize_tool_response('"quoted"') == '"quoted"'


def test_a_list_of_text_blocks_is_joined_and_parsed() -> None:
    blocks = [{"type": "text", "text": '{"results": ['}, {"type": "text", "text": "]}"}]

    assert normalize_tool_response(blocks) == {"results": []}


def test_a_list_of_text_blocks_that_is_not_json_becomes_its_text() -> None:
    assert normalize_tool_response([{"type": "text", "text": "hello"}]) == "hello"


def test_a_list_with_a_non_text_block_is_unchanged() -> None:
    blocks = [{"type": "image", "data": "x"}]

    assert normalize_tool_response(blocks) == blocks


def test_call_tool_result_with_text_blocks_is_parsed() -> None:
    result = {"content": [{"type": "text", "text": json.dumps(_ROW)}]}

    assert normalize_tool_response(result) == _ROW


def test_call_tool_result_keeps_is_error_of_a_parsed_object() -> None:
    result = {"content": [{"type": "text", "text": '{"message": "bad"}'}], "isError": True}

    assert normalize_tool_response(result) == {"message": "bad", "isError": True}


def test_call_tool_result_keeps_is_error_of_plain_text() -> None:
    result = {"content": [{"type": "text", "text": "boom"}], "isError": True}

    assert normalize_tool_response(result) == {"isError": True, "text": "boom"}


def test_call_tool_result_without_text_blocks_is_unchanged() -> None:
    result = {"content": [{"type": "image", "data": "x"}]}

    assert normalize_tool_response(result) == result


def test_other_values_are_unchanged() -> None:
    value = {"results": [_ROW]}

    assert normalize_tool_response(value) is value
    assert normalize_tool_response(None) is None
    assert normalize_tool_response(42) == 42


def test_normalization_never_raises_on_strange_input() -> None:
    class Hostile(str):
        def strip(self, chars: str | None = None) -> str:
            raise RuntimeError("boom")

    assert normalize_tool_response(Hostile("{}")) == Hostile("{}")


def test_relation_or_none_tells_empty_from_unreadable() -> None:
    url = f"https://app.notion.com/p/{HEX_A}"
    assert notion_relation_or_none(json.dumps([url])) == (HEX_A,)
    assert notion_relation_or_none("[]") == ()
    assert notion_relation_or_none(None) is None
    assert notion_relation_or_none("not json") is None
    assert notion_relation_or_none(json.dumps(["not a url"])) is None
