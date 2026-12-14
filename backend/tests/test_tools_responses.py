from typing import Any

import pytest

from jarvis.tools.responses import (
    calendar_event_id,
    gmail_search_ids,
    notion_created_ids,
    notion_structural_ids,
)

HEX_A = "0123456789abcdef0123456789abcdef"
HEX_B = "fedcba9876543210fedcba9876543210"
DASHED_A = "01234567-89ab-cdef-0123-456789abcdef"

# All response shapes below are assumed (no real capture yet). Confirm in phase 2.

# ---- notion-create-pages / notion-create-database (created ids) --------------


def test_created_ids_reads_pages_list() -> None:
    response = {"pages": [{"id": DASHED_A}, {"id": HEX_B}]}

    assert notion_created_ids(response) == [HEX_A, HEX_B]


def test_created_ids_reads_results_list() -> None:
    assert notion_created_ids({"results": [{"id": HEX_A}]}) == [HEX_A]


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


# ---- notion-fetch / notion-query-data-sources (structural ids only) ----------


def test_structural_ids_takes_page_database_and_data_source_tags() -> None:
    text = (
        f'<page url="https://www.notion.so/Hijo-{HEX_A}">x</page>\n'
        f'<database url="https://www.notion.so/Base-{HEX_B}">y</database>\n'
        f'<data-source url="collection://{DASHED_A}">z</data-source>'
    )

    assert notion_structural_ids({"text": text}) == [HEX_A, HEX_B, HEX_A]


def test_structural_ids_ignores_mentions_and_links_in_the_text() -> None:
    text = (
        f'<mention-page url="https://www.notion.so/Otra-{HEX_B}"></mention-page>\n'
        f"Read more at [the doc](https://www.notion.so/Otra-{HEX_B}).\n"
        f'<page url="https://www.notion.so/Hijo-{HEX_A}">x</page>'
    )

    assert notion_structural_ids({"text": text}) == [HEX_A]


def test_structural_ids_reads_query_result_rows() -> None:
    response = {"results": [{"id": HEX_A}, {"id": DASHED_A}]}

    assert notion_structural_ids(response) == [HEX_A, HEX_A]


def test_structural_ids_accepts_a_plain_string_response() -> None:
    assert notion_structural_ids(f'<page url="https://www.notion.so/P-{HEX_A}">') == [HEX_A]


@pytest.mark.parametrize(
    "response",
    [
        None,
        42,
        {"other": "x"},
        {"results": "not-a-list"},
        {"results": [{"title": "no id"}]},
        {"text": f'<page url="https://example.com/{HEX_A}">'},
        {"text": '<page url="not an id">'},
    ],
)
def test_structural_ids_fails_closed_on_malformed_responses(response: Any) -> None:
    assert notion_structural_ids(response) is None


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
