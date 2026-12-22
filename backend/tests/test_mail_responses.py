"""Readers of the real Gmail responses (plan phase 4, § 1.3). Each reader is pure and tolerant: a
malformed message is discarded and counted, never raised (NFR: resilience)."""

import copy
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from jarvis.mail.model import MailMessage
from jarvis.tools.responses import (
    gmail_labels,
    gmail_message,
    gmail_messages,
    gmail_messages_read,
    gmail_next_page,
    gmail_search_ids,
)

FIXTURES = Path(__file__).parent / "fixtures" / "gmail"


def _search_fixture() -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURES / "search_threads.json").read_text("utf-8"))
    return data


def _first_message(response: dict[str, Any]) -> dict[str, Any]:
    message: dict[str, Any] = response["threads"][0]["messages"][0]
    return message


# ---- search_threads ---------------------------------------------------------------


def test_the_captured_search_gives_all_eight_messages_with_their_metadata() -> None:
    result = gmail_messages_read(_search_fixture())

    assert result is not None
    assert len(result.messages) == 8
    assert result.discarded == 0
    assert all(isinstance(message, MailMessage) for message in result.messages)


def test_first_message_fields_are_read_as_captured() -> None:
    message = gmail_messages(_search_fixture())[0]

    assert message.id == "msg0000000000001"
    assert message.thread_id == "thr0000000000001"
    assert message.sender == "boss@example.com"
    assert message.sender_domain == "example.com"
    assert message.display_name == "Jefe Ejemplo"
    assert message.subject == "[ESEN-TEST] Reunion del proyecto"
    assert message.date == datetime(2026, 12, 21, 14, 5, tzinfo=UTC)
    assert message.unread is True
    assert message.in_inbox is True
    assert message.category == "CATEGORY_PERSONAL"
    assert "Label_41" in message.label_ids


def test_snippet_is_one_plain_line() -> None:
    message = gmail_messages(_search_fixture())[0]

    assert message.snippet == "Hola, confirmo la reunion de manana a las 9."


def test_snippet_is_cut_to_300_characters() -> None:
    response = _search_fixture()
    _first_message(response)["snippet"] = "x" * 500

    message = gmail_messages(response)[0]

    assert len(message.snippet) == 300


def test_sender_is_lowercased_and_its_domain_is_exact() -> None:
    response = _search_fixture()
    _first_message(response)["sender"] = "Boss@Example.COM"

    message = gmail_messages(response)[0]

    assert message.sender == "boss@example.com"
    assert message.sender_domain == "example.com"


def test_display_name_is_empty_when_the_answer_has_none() -> None:
    message = gmail_messages(_search_fixture())[2]

    assert message.display_name == ""


def test_category_is_none_without_a_category_label() -> None:
    response = _search_fixture()
    _first_message(response)["labelIds"] = ["INBOX", "UNREAD"]

    assert gmail_messages(response)[0].category is None


def test_a_thread_without_messages_gives_no_messages_and_no_discards() -> None:
    result = gmail_messages_read({"threads": [{"id": "thr0000000000009"}]})

    assert result is not None
    assert result.messages == ()
    assert result.discarded == 0


def test_an_empty_or_missing_result_gives_no_messages() -> None:
    assert gmail_messages({}) == ()
    assert gmail_messages({"resultCountEstimate": "0"}) == ()


@pytest.mark.parametrize(
    "key", ["id", "threadId", "sender", "subject", "snippet", "date", "labelIds"]
)
def test_a_message_missing_a_field_is_discarded_and_counted(key: str) -> None:
    response = _search_fixture()
    del _first_message(response)[key]

    result = gmail_messages_read(response)

    assert result is not None
    assert result.discarded == 1
    assert len(result.messages) == 7


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("sender", "Sin direccion"),
        ("sender", "no-es-direccion@"),
        ("date", "2026-12-21T14:05:00"),
        ("date", "ayer por la tarde"),
        ("labelIds", "INBOX"),
        ("id", "bad id!"),
        ("threadId", "../etc"),
    ],
)
def test_a_message_with_an_invalid_field_is_discarded(key: str, value: object) -> None:
    response = _search_fixture()
    _first_message(response)[key] = value

    result = gmail_messages_read(response)

    assert result is not None
    assert result.discarded == 1


def test_a_response_that_is_not_an_object_gives_none_for_the_read() -> None:
    assert gmail_messages_read("texto") is None
    assert gmail_messages_read({"threads": "no es lista"}) is None


def test_search_ids_come_from_the_real_shape() -> None:
    assert gmail_search_ids(_search_fixture()) is not None
    thread_ids, message_ids = gmail_search_ids(_search_fixture()) or ([], [])
    assert len(thread_ids) == 5
    assert len(message_ids) == 8


# ---- pagination -------------------------------------------------------------------


def test_next_page_is_the_token_of_the_answer() -> None:
    assert gmail_next_page(_search_fixture()) == "page-2"


def test_next_page_is_none_on_the_last_page() -> None:
    assert gmail_next_page({"threads": []}) is None
    assert gmail_next_page({"nextPageToken": ""}) is None


# ---- get_message ------------------------------------------------------------------


def test_get_message_reads_the_same_message_object() -> None:
    message = gmail_message(_first_message(_search_fixture()))

    assert message is not None
    assert message.id == "msg0000000000001"


def test_get_message_with_a_missing_field_gives_none() -> None:
    raw = copy.deepcopy(_first_message(_search_fixture()))
    del raw["labelIds"]

    assert gmail_message(raw) is None


# ---- list_labels ------------------------------------------------------------------


def test_labels_map_each_name_to_its_id() -> None:
    response = {
        "labels": [
            {"labelId": "INBOX", "name": "INBOX", "labelType": "SYSTEM"},
            {"labelId": "Label_41", "name": "jarvis-test/ESEN", "labelType": "USER"},
        ]
    }

    assert gmail_labels(response) == {"INBOX": "INBOX", "jarvis-test/ESEN": "Label_41"}


def test_a_malformed_label_is_skipped_and_the_others_are_kept() -> None:
    response = {
        "labels": [
            {"labelId": "Label_41", "name": "Finanzas", "labelType": "USER"},
            {"name": "sin id"},
            "no es objeto",
        ]
    }

    assert gmail_labels(response) == {"Finanzas": "Label_41"}


def test_a_labels_answer_that_is_not_a_list_gives_no_labels() -> None:
    assert gmail_labels({"labels": "x"}) == {}
    assert gmail_labels("texto") == {}
