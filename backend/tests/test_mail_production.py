"""The Gmail write gate of production and the INBOX rule of inverses (D-079, D-085).

Through the real ``ToolFilter`` and the real catalog: a production write needs the mail capability
released and an open pass that observed the message (and resolved the labels). Staging keeps its
sandbox rule; both profiles reject a restore of INBOX that is not part of an undo.
"""

import pytest
from support_mail import (
    OBSERVED,
    OUTSIDE,
    OWN_LABEL,
    call,
    chat,
    exact,
    gate,
    open_pass,
)

from jarvis.mail.passes import MailPasses
from jarvis.tools.model import ToolCall

# ---- production, mail released, pass open ---------------------------------------------


@pytest.mark.parametrize(
    "tool_call",
    [
        call("trash_message", messageId=OBSERVED),
        call("untrash_message", messageId=OBSERVED),
        call("update_message_labels", messageId=OBSERVED, removeLabelIds=["UNREAD"]),
        call("update_message_labels", messageId=OBSERVED, addLabelIds=["UNREAD"]),
        call("label_message", messageId=OBSERVED, labelIds=[OWN_LABEL]),
        call("unlabel_message", messageId=OBSERVED, labelIds=[OWN_LABEL]),
    ],
)
def test_the_admitted_production_writes_pass_on_an_observed_message(tool_call: ToolCall) -> None:
    decision = gate(passes=open_pass()).decide(tool_call, chat("production"))

    assert decision.allow is True, decision.reason


def test_trash_of_a_message_the_pass_did_not_observe_is_rejected() -> None:
    decision = gate(passes=open_pass()).decide(
        call("trash_message", messageId=OUTSIDE), chat("production")
    )

    assert decision.allow is False
    assert decision.rule == "profile"


def test_a_write_without_an_open_pass_is_rejected() -> None:
    decision = gate(passes=MailPasses()).decide(
        call("trash_message", messageId=OBSERVED), chat("production")
    )

    assert decision.allow is False
    assert decision.rule == "profile"


def test_a_write_with_no_pass_wired_at_all_is_rejected() -> None:
    decision = gate(passes=None).decide(
        call("trash_message", messageId=OBSERVED), chat("production")
    )

    assert decision.allow is False


@pytest.mark.parametrize(
    "label_ids",
    [["SPAM"], ["IMPORTANT"], ["CATEGORY_PROMOTIONS"], ["Label_99"], ["Label_7"], ["TRASH"]],
)
def test_label_writes_outside_the_rule_labels_are_rejected(label_ids: list[str]) -> None:
    tool_call = call("label_message", messageId=OBSERVED, labelIds=label_ids)

    decision = gate(passes=open_pass()).decide(tool_call, chat("production"))

    assert decision.allow is False


@pytest.mark.parametrize("label", ["SPAM", "IMPORTANT", "CATEGORY_PROMOTIONS", OWN_LABEL])
def test_update_message_labels_only_admits_unread_and_inbox(label: str) -> None:
    tool_call = call("update_message_labels", messageId=OBSERVED, addLabelIds=[label])

    decision = gate(passes=open_pass()).decide(tool_call, chat("production"))

    assert decision.allow is False


def test_update_message_labels_cannot_remove_anything_but_unread() -> None:
    tool_call = call("update_message_labels", messageId=OBSERVED, removeLabelIds=["INBOX"])

    assert gate(passes=open_pass()).decide(tool_call, chat("production")).allow is False


def test_a_rule_label_that_gmail_does_not_have_is_not_written() -> None:
    decision = gate(passes=open_pass(resolved=False)).decide(
        call("label_message", messageId=OBSERVED, labelIds=[OWN_LABEL]), chat("production")
    )

    assert decision.allow is False


@pytest.mark.parametrize(
    "tool_call",
    [
        call("trash_thread", threadId=OBSERVED),
        call("untrash_thread", threadId=OBSERVED),
        call("label_thread", threadId=OBSERVED, labelIds=[OWN_LABEL]),
        call("unlabel_thread", threadId=OBSERVED, labelIds=[OWN_LABEL]),
        call("create_label", displayName="Nueva"),
    ],
)
def test_thread_writes_and_label_creation_are_rejected_in_production(tool_call: ToolCall) -> None:
    decision = gate(passes=open_pass()).decide(tool_call, chat("production"))

    assert decision.allow is False


# ---- production, mail not released ----------------------------------------------------


@pytest.mark.parametrize(
    "tool_call",
    [
        call("trash_message", messageId=OBSERVED),
        call("untrash_message", messageId=OBSERVED),
        call("label_message", messageId=OBSERVED, labelIds=[OWN_LABEL]),
        call("update_message_labels", messageId=OBSERVED, removeLabelIds=["UNREAD"]),
    ],
)
def test_nothing_is_written_in_production_while_mail_is_not_released(tool_call: ToolCall) -> None:
    decision = gate(mail=False, passes=open_pass()).decide(tool_call, chat("production"))

    assert decision.allow is False
    assert decision.rule == "profile"


# ---- exact batches: the INBOX restore of an undo (D-085) ---------------------------------


def test_restoring_inbox_is_allowed_in_an_undo_of_an_observed_message() -> None:
    untrash = call("untrash_message", messageId=OBSERVED)
    restore = call("update_message_labels", messageId=OBSERVED, addLabelIds=["INBOX"])

    decision = gate(passes=open_pass()).decide(restore, exact("production", untrash, restore))

    assert decision.allow is True, decision.reason


def test_restoring_inbox_without_its_untrash_in_the_batch_is_rejected() -> None:
    restore = call("update_message_labels", messageId=OBSERVED, addLabelIds=["INBOX"])

    decision = gate(passes=open_pass()).decide(restore, exact("production", restore))

    assert decision.allow is False
    assert decision.rule == "guard"


def test_restoring_inbox_in_a_chat_order_is_rejected() -> None:
    restore = call("update_message_labels", messageId=OBSERVED, addLabelIds=["INBOX"])

    decision = gate(passes=open_pass()).decide(restore, chat("production"))

    assert decision.allow is False
    assert decision.rule == "guard"


def test_restoring_inbox_of_an_unobserved_message_is_rejected_in_production() -> None:
    untrash = call("untrash_message", messageId=OUTSIDE)
    restore = call("update_message_labels", messageId=OUTSIDE, addLabelIds=["INBOX"])

    decision = gate(passes=open_pass()).decide(restore, exact("production", untrash, restore))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_restoring_inbox_of_an_unobserved_message_is_rejected_in_staging() -> None:
    untrash = call("untrash_message", messageId=OUTSIDE)
    restore = call("update_message_labels", messageId=OUTSIDE, addLabelIds=["INBOX"])

    decision = gate().decide(restore, exact("staging", untrash, restore))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_restoring_inbox_of_an_observed_sandbox_message_is_allowed_in_staging() -> None:
    untrash = call("untrash_message", messageId=OBSERVED)
    restore = call("update_message_labels", messageId=OBSERVED, addLabelIds=["INBOX"])

    decision = gate().decide(restore, exact("staging", untrash, restore))

    assert decision.allow is True, decision.reason


def test_restoring_inbox_in_staging_outside_an_undo_is_rejected() -> None:
    restore = call("update_message_labels", messageId=OBSERVED, addLabelIds=["INBOX"])

    decision = gate().decide(restore, chat("staging"))

    assert decision.allow is False
    assert decision.rule == "guard"


# ---- staging keeps its rules ------------------------------------------------------------


def test_staging_trash_of_an_observed_sandbox_message_still_passes() -> None:
    decision = gate().decide(call("trash_message", messageId=OBSERVED), chat("staging"))

    assert decision.allow is True


def test_staging_trash_outside_the_sandbox_is_rejected() -> None:
    decision = gate().decide(call("trash_message", messageId=OUTSIDE), chat("staging"))

    assert decision.allow is False
    assert decision.rule == "profile"
