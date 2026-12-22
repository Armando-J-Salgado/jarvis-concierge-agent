"""``get_message`` in METADATA_ONLY omits subject and snippet (plan phase 4, § 1.3). Its reader
still gives the message, so a write can be observed in the open pass (D-079)."""

from jarvis.tools.responses import gmail_message, gmail_message_metadata

RAW = {
    "id": "msg0000000000001",
    "threadId": "thr0000000000001",
    "sender": "shop@shop.example.net",
    "date": "2026-12-22T10:00:00Z",
    "labelIds": ["UNREAD", "INBOX", "CATEGORY_PROMOTIONS"],
}


def test_a_metadata_only_answer_gives_the_message_with_empty_subject_and_snippet() -> None:
    message = gmail_message_metadata(RAW)

    assert message is not None
    assert message.id == "msg0000000000001"
    assert message.sender == "shop@shop.example.net"
    assert message.subject == ""
    assert message.snippet == ""
    assert message.label_ids == ("UNREAD", "INBOX", "CATEGORY_PROMOTIONS")


def test_the_full_reader_still_needs_subject_and_snippet() -> None:
    assert gmail_message(RAW) is None


def test_an_empty_or_unreadable_answer_gives_none() -> None:
    assert gmail_message_metadata({}) is None
    assert gmail_message_metadata(None) is None
    assert gmail_message_metadata({**RAW, "labelIds": "UNREAD"}) is None
