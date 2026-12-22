"""Undo of the Gmail writes (D-049, D-055, D-085): the inverse of a trash is a batch of one or two
calls, built from the labels the pass read before the trash. Without that photo it is not undoable.
"""

import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from support_actions import (
    FakeClock,
    RecordingBrain,
    chat_cassette,
    exact_cassette,
    make_brain,
    make_observed,
    make_service,
    open_store,
)

from jarvis.actions.registry import ActionsRegistry, canonical_calls_json, parse_calls_json
from jarvis.actions.service import ActionChange
from jarvis.brain.base import BrainRequest
from jarvis.mail.model import MailMessage
from jarvis.mail.passes import MailPasses
from jarvis.store.repositories import ActionsRepository
from jarvis.tools.catalog import CATALOG
from jarvis.tools.inverses import mail_trash_inverse, swap_label_lists_inverse
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    GMAIL_LABEL_MESSAGE,
    GMAIL_PREFIX,
    GMAIL_UNLABEL_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)

MESSAGE = "msg-observed"
TRASH = GMAIL_PREFIX + "trash_message"
UNTRASH = GMAIL_PREFIX + "untrash_message"


def _restore_inbox() -> ToolCall:
    return ToolCall(GMAIL_UPDATE_MESSAGE_LABELS, {"messageId": MESSAGE, "addLabelIds": ["INBOX"]})


def _untrash() -> ToolCall:
    return ToolCall(UNTRASH, {"messageId": MESSAGE})


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


def _message(labels: tuple[str, ...]) -> MailMessage:
    return MailMessage(
        id=MESSAGE,
        thread_id="thr-1",
        sender="a@example.edu",
        sender_domain="example.edu",
        display_name="",
        subject="Hola",
        snippet="Texto",
        date=datetime(2026, 12, 21, tzinfo=UTC),
        label_ids=labels,
    )


# ---- the inverse of a trash (D-085) -------------------------------------------------------


def test_a_trash_of_a_message_that_had_inbox_is_undone_by_two_calls() -> None:
    result = mail_trash_inverse({"messageId": MESSAGE}, ("INBOX", "UNREAD"))

    assert result == (_untrash(), _restore_inbox())


def test_a_trash_of_a_message_without_inbox_is_undone_by_one_call() -> None:
    result = mail_trash_inverse({"messageId": MESSAGE}, ("UNREAD", "CATEGORY_PROMOTIONS"))

    assert result == _untrash()


def test_a_trash_without_a_photo_is_not_undoable() -> None:
    assert mail_trash_inverse({"messageId": MESSAGE}, None) is None


def test_a_trash_without_a_message_id_is_not_undoable() -> None:
    assert mail_trash_inverse({}, ("INBOX",)) is None


def test_the_inverse_of_marking_read_is_marking_unread() -> None:
    inverse = swap_label_lists_inverse({"messageId": MESSAGE, "removeLabelIds": ["UNREAD"]}, {})

    assert inverse == ToolCall(
        GMAIL_UPDATE_MESSAGE_LABELS, {"messageId": MESSAGE, "addLabelIds": ["UNREAD"]}
    )


def test_the_inverse_of_labelling_is_unlabelling_with_the_same_label() -> None:
    inverse = CATALOG[GMAIL_LABEL_MESSAGE].inverse
    assert inverse is not None

    result = inverse({"messageId": MESSAGE, "labelIds": ["Label_41"]}, {})

    assert result == ToolCall(
        GMAIL_UNLABEL_MESSAGE, {"messageId": MESSAGE, "labelIds": ["Label_41"]}
    )


# ---- the registry keeps the photo the pass read -----------------------------------------


async def _chat_trash(conn: sqlite3.Connection, registry: ActionsRegistry, cassettes: Path) -> None:
    observed = make_observed(conn)
    observed.add("gmail_message", MESSAGE, "test")
    chat_cassette(cassettes, "trash.yaml", "trash", TRASH, {"messageId": MESSAGE}, {})
    brain = make_brain(cassettes, registry, observed)
    async for _event in brain.run(BrainRequest(text="trash")):
        pass


def _saved_inverse(conn: sqlite3.Connection) -> str | None:
    """The inverse of the trash action, or None when the trash was not recorded at all."""
    for record in ActionsRepository(conn).list_by_status("done"):
        if TRASH in record.call_json:
            return record.inverse_json
    raise AssertionError("the trash was not recorded")


async def test_the_inverse_of_a_trash_is_saved_with_the_labels_read_before_it(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    passes = MailPasses()
    passes.open([]).observe([_message(("INBOX", "UNREAD"))])
    registry = ActionsRegistry(
        ActionsRepository(conn), clock=FakeClock(), previous_labels=passes.labels_before
    )

    await _chat_trash(conn, registry, tmp_path / "trash")

    assert _saved_inverse(conn) == canonical_calls_json([_untrash(), _restore_inbox()])


async def test_a_trash_with_no_pass_open_is_not_undoable(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    registry = ActionsRegistry(
        ActionsRepository(conn), clock=FakeClock(), previous_labels=MailPasses().labels_before
    )

    await _chat_trash(conn, registry, tmp_path / "trash")

    assert _saved_inverse(conn) is None


async def test_a_message_without_inbox_keeps_a_single_inverse_call(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    passes = MailPasses()
    passes.open([]).observe([_message(("UNREAD",))])
    registry = ActionsRegistry(
        ActionsRepository(conn), clock=FakeClock(), previous_labels=passes.labels_before
    )

    await _chat_trash(conn, registry, tmp_path / "trash")

    saved = _saved_inverse(conn)
    assert saved is not None
    assert parse_calls_json(saved) == [_untrash()]


# ---- undo runs the whole batch in one exact order (D-055) ----------------------------------


async def test_undo_of_a_trash_runs_both_calls_in_one_exact_order(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    clock = FakeClock()
    passes = MailPasses()
    passes.open([]).observe([_message(("INBOX", "UNREAD"))])
    registry = ActionsRegistry(
        ActionsRepository(conn), clock=clock, previous_labels=passes.labels_before
    )
    await _chat_trash(conn, registry, tmp_path / "trash")
    action_id = next(
        record.id
        for record in ActionsRepository(conn).list_by_status("done")
        if TRASH in record.call_json
    )
    cassettes = tmp_path / "undo"
    exact_cassette(cassettes, response={})
    changes: list[ActionChange] = []
    brain = RecordingBrain(make_brain(cassettes, registry, make_observed(conn)))
    service = make_service(registry, brain, clock, changes)

    outcome = await service.undo(action_id)

    assert outcome.ok is True
    assert [request.exact_calls for request in brain.requests] == [(_untrash(), _restore_inbox())]
