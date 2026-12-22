"""D-086: the inverse of an executed Gmail action runs in production outside a mail pass, and only
that. Chat orders open their own pass (see ``test_mail_observation.py``); a write the undo did not
list, or a trash in an undo, is refused with no pass open.
"""

from support_mail import OBSERVED, OUTSIDE, call, chat, gate

from jarvis.tools.model import Context, ExactBudget, FilterContext, ToolCall

UNDO_PROFILE = "production"


def undo(*calls: ToolCall) -> FilterContext:
    """An exact batch that is the undo of an action (D-086)."""
    return FilterContext(Context.EXACT, UNDO_PROFILE, ExactBudget(calls, undo=True))


def test_untrash_of_an_undo_runs_with_no_pass_open() -> None:
    restore = call("untrash_message", messageId=OBSERVED)

    decision = gate().decide(restore, undo(restore))

    assert decision.allow is True


def test_inbox_restore_of_an_undo_runs_with_no_pass_open() -> None:
    """D-085: INBOX comes back only as the second call of the same undo batch."""
    untrash = call("untrash_message", messageId=OBSERVED)
    restore = call("update_message_labels", messageId=OBSERVED, addLabelIds=["INBOX"])

    decision = gate().decide(restore, undo(untrash, restore))

    assert decision.allow is True


def test_a_label_inverse_of_an_undo_runs_with_no_pass_open() -> None:
    unlabel = call("unlabel_message", messageId=OBSERVED, labelIds=["Label_41"])

    decision = gate().decide(unlabel, undo(unlabel))

    assert decision.allow is True


def test_a_trash_is_never_admitted_as_an_undo_write() -> None:
    trash = call("trash_message", messageId=OBSERVED)

    decision = gate().decide(trash, undo(trash))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_an_undo_does_not_admit_a_write_it_did_not_list() -> None:
    restore = call("untrash_message", messageId=OBSERVED)
    other = call("untrash_message", messageId=OUTSIDE)

    decision = gate().decide(other, undo(restore))

    assert decision.allow is False
    assert decision.rule == "context"


def test_a_chat_restore_outside_a_pass_is_still_refused() -> None:
    restore = call("untrash_message", messageId=OBSERVED)

    decision = gate().decide(restore, chat("production"))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_an_undo_still_needs_the_capability_released() -> None:
    restore = call("untrash_message", messageId=OBSERVED)

    decision = gate(mail=False).decide(restore, undo(restore))

    assert decision.allow is False
    assert decision.rule == "profile"
