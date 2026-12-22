"""The decision of each message (D-081, D-084) and the Gmail calls it implies (D-079, D-085)."""

from datetime import UTC, datetime

from jarvis.mail.model import MailMessage
from jarvis.mail.plan import decide, planned_writes
from jarvis.tools.names import (
    GMAIL_LABEL_MESSAGE,
    GMAIL_TRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)

PROMOTIONS = ("UNREAD", "INBOX", "CATEGORY_PROMOTIONS")
UPDATES = ("UNREAD", "INBOX", "CATEGORY_UPDATES")
ESEN = "Label_41"


def message(labels: tuple[str, ...] = UPDATES) -> MailMessage:
    return MailMessage(
        id="m1",
        thread_id="t1",
        sender="a@example.org",
        sender_domain="example.org",
        display_name="",
        subject="s",
        snippet="x",
        date=datetime(2026, 12, 21, tzinfo=UTC),
        label_ids=labels,
    )


def test_a_rule_junk_is_trashed_without_a_second_signal() -> None:
    decision = decide(
        message(UPDATES), rule_class="junk", rule_labels=(), model_class=None, model_failed=False
    )

    assert (decision.klass, decision.source) == ("junk", "rule")


def test_a_model_junk_is_trashed_only_from_promotions() -> None:
    promo = decide(
        message(PROMOTIONS), rule_class=None, rule_labels=(), model_class="junk", model_failed=False
    )
    updates = decide(
        message(UPDATES), rule_class=None, rule_labels=(), model_class="junk", model_failed=False
    )

    assert promo.klass == "junk"
    assert updates.klass == "doubtful"


def test_an_own_label_protects_from_the_trash() -> None:
    rule = decide(
        message(PROMOTIONS),
        rule_class="junk",
        rule_labels=("jarvis-test/ESEN",),
        model_class=None,
        model_failed=False,
    )
    model = decide(
        message(PROMOTIONS),
        rule_class=None,
        rule_labels=("jarvis-test/ESEN",),
        model_class="junk",
        model_failed=False,
    )

    assert rule.klass == "doubtful"
    assert model.klass == "doubtful"


def test_a_rule_class_wins_over_the_model() -> None:
    decision = decide(
        message(),
        rule_class="informational",
        rule_labels=(),
        model_class="junk",
        model_failed=False,
    )

    assert (decision.klass, decision.source) == ("informational", "rule")


def test_a_message_without_any_class_is_doubtful_and_a_failed_batch_is_skipped() -> None:
    none = decide(message(), rule_class=None, rule_labels=(), model_class=None, model_failed=False)
    failed = decide(message(), rule_class=None, rule_labels=(), model_class=None, model_failed=True)

    assert (none.klass, none.source, none.skipped) == ("doubtful", "fallback", False)
    assert (failed.klass, failed.skipped, failed.status) == ("doubtful", True, "unclassified")


def test_informational_unread_is_marked_read_with_its_own_call() -> None:
    decision = decide(
        message(UPDATES),
        rule_class="informational",
        rule_labels=(),
        model_class=None,
        model_failed=False,
    )

    writes, missing = planned_writes(decision, {})

    assert [w.call.name for w in writes] == [GMAIL_UPDATE_MESSAGE_LABELS]
    assert writes[0].call.input == {"messageId": "m1", "removeLabelIds": ["UNREAD"]}
    assert missing == ()


def test_a_label_is_added_only_when_the_message_lacks_it() -> None:
    have = decide(
        message((*UPDATES, ESEN)),
        rule_class="important",
        rule_labels=("jarvis-test/ESEN",),
        model_class=None,
        model_failed=False,
    )
    lack = decide(
        message(UPDATES),
        rule_class="important",
        rule_labels=("jarvis-test/ESEN",),
        model_class=None,
        model_failed=False,
    )

    assert planned_writes(have, {"jarvis-test/ESEN": ESEN})[0] == ()
    writes, _ = planned_writes(lack, {"jarvis-test/ESEN": ESEN})
    assert [w.call.name for w in writes] == [GMAIL_LABEL_MESSAGE]
    assert writes[0].call.input == {"messageId": "m1", "labelIds": [ESEN]}


def test_a_label_gmail_does_not_have_is_reported_and_not_written() -> None:
    decision = decide(
        message(UPDATES),
        rule_class="important",
        rule_labels=("jarvis-test/Finanzas",),
        model_class=None,
        model_failed=False,
    )

    writes, missing = planned_writes(decision, {})

    assert writes == ()
    assert missing == ("jarvis-test/Finanzas",)


def test_a_trash_is_one_call_and_a_skipped_message_writes_nothing() -> None:
    trash = decide(
        message(PROMOTIONS), rule_class="junk", rule_labels=(), model_class=None, model_failed=False
    )
    skipped = decide(
        message(PROMOTIONS), rule_class=None, rule_labels=(), model_class=None, model_failed=True
    )

    assert [w.call.name for w in planned_writes(trash, {})[0]] == [GMAIL_TRASH_MESSAGE]
    assert planned_writes(skipped, {}) == ((), ())
