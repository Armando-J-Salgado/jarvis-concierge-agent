"""MailPass: what one triage pass observed (D-079, D-084). Only one pass is open at a time, and a
closed pass records nothing and answers nothing."""

from datetime import UTC, datetime

import pytest

from jarvis.mail.model import MailMessage
from jarvis.mail.passes import MailPass, MailPasses, PassAlreadyOpenError


def _message(message_id: str, labels: tuple[str, ...] = ("INBOX", "UNREAD")) -> MailMessage:
    return MailMessage(
        id=message_id,
        thread_id="thr-" + message_id,
        sender="a@example.edu",
        sender_domain="example.edu",
        display_name="",
        subject="Hola",
        snippet="Texto",
        date=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        label_ids=labels,
    )


# ---- observation ----------------------------------------------------------------------


def test_an_observed_message_is_known_to_the_pass() -> None:
    mail_pass = MailPass(frozenset({"ESEN"}))

    mail_pass.observe([_message("msg-1")])

    assert mail_pass.is_observed("msg-1") is True
    assert mail_pass.is_observed("msg-2") is False


def test_the_first_reading_is_the_photo_of_the_labels() -> None:
    mail_pass = MailPass(frozenset())
    mail_pass.observe([_message("msg-1", ("INBOX", "UNREAD"))])

    # A later reading, after a write, must not replace the state from before it.
    mail_pass.observe([_message("msg-1", ("TRASH",))])

    assert mail_pass.labels_before("msg-1") == ("INBOX", "UNREAD")


def test_no_photo_is_known_for_an_unobserved_message() -> None:
    assert MailPass(frozenset()).labels_before("msg-9") is None


# ---- own labels: name to id, only the names the rules use ------------------------------


def test_only_the_label_names_of_the_rules_become_writable_ids() -> None:
    mail_pass = MailPass(frozenset({"ESEN"}))

    mail_pass.resolve_labels({"ESEN": "Label_41", "Personal": "Label_7", "INBOX": "INBOX"})

    assert mail_pass.own_label_ids() == frozenset({"Label_41"})


def test_a_rule_label_missing_in_gmail_is_not_writable() -> None:
    mail_pass = MailPass(frozenset({"ESEN", "Finanzas"}))

    mail_pass.resolve_labels({"ESEN": "Label_41"})

    assert mail_pass.own_label_ids() == frozenset({"Label_41"})


def test_no_label_is_writable_before_the_labels_are_resolved() -> None:
    assert MailPass(frozenset({"ESEN"})).own_label_ids() == frozenset()


# ---- closing ----------------------------------------------------------------------------


def test_a_closed_pass_records_nothing_and_writes_nothing() -> None:
    mail_pass = MailPass(frozenset({"ESEN"}))
    mail_pass.resolve_labels({"ESEN": "Label_41"})
    mail_pass.close()

    mail_pass.observe([_message("msg-1")])

    assert mail_pass.is_open is False
    assert mail_pass.is_observed("msg-1") is False
    assert mail_pass.own_label_ids() == frozenset()


# ---- MailPasses: one open pass at a time ---------------------------------------------------


def test_nothing_is_open_before_a_pass_is_opened() -> None:
    passes = MailPasses()

    assert passes.current() is None
    assert passes.labels_before("msg-1") is None


def test_opening_gives_the_open_pass_and_closing_ends_it() -> None:
    passes = MailPasses()

    opened = passes.open(["ESEN"])

    assert passes.current() is opened
    passes.close()
    assert passes.current() is None
    assert opened.is_open is False


def test_a_second_pass_cannot_open_while_one_is_open() -> None:
    passes = MailPasses()
    passes.open(["ESEN"])

    with pytest.raises(PassAlreadyOpenError):
        passes.open(["Finanzas"])


def test_the_photo_is_read_from_the_open_pass() -> None:
    passes = MailPasses()
    mail_pass = passes.open([])
    mail_pass.observe([_message("msg-1", ("INBOX",))])

    assert passes.labels_before("msg-1") == ("INBOX",)


def test_closing_without_an_open_pass_is_harmless() -> None:
    MailPasses().close()
