"""The rules of reglas-correo.yaml: schema validation (D-040) and the pure evaluator (D-080).

Own labels (D-084) are checked too.
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from jarvis.config.schemas import LabelRule, MailRule, MailRules
from jarvis.mail.model import MailMessage
from jarvis.mail.rules import evaluate


def _message(
    sender: str = "a@example.edu",
    subject: str = "Hola",
    snippet: str = "Texto",
    labels: tuple[str, ...] = ("INBOX", "UNREAD", "CATEGORY_PERSONAL"),
) -> MailMessage:
    domain = sender.rsplit("@", 1)[1]
    return MailMessage(
        id="msg-1",
        thread_id="thr-1",
        sender=sender,
        sender_domain=domain,
        display_name="",
        subject=subject,
        snippet=snippet,
        date=datetime(2026, 12, 21, 12, 0, tzinfo=UTC),
        label_ids=labels,
    )


def _rules(**groups: object) -> MailRules:
    return MailRules.model_validate(groups)


# ---- sender: exact address or @domain (exact domain, not a suffix) -----------------


@pytest.mark.parametrize(
    ("sender", "expected"),
    [
        ("a@example.edu", True),
        ("A@Example.EDU", True),
        ("a@notexample.edu", False),
        ("a@example.edu.evil.com", False),
        ("a@sub.example.edu", False),
    ],
)
def test_a_domain_rule_matches_only_that_exact_domain(sender: str, expected: bool) -> None:
    rules = _rules(always_important=[{"sender": "@example.edu"}])

    verdict = evaluate(_message(sender=sender), rules)

    assert (verdict.klass == "important") is expected


def test_an_address_rule_matches_only_that_address() -> None:
    rules = _rules(always_important=[{"sender": "boss@example.com"}])

    assert evaluate(_message(sender="boss@example.com"), rules).klass == "important"
    assert evaluate(_message(sender="other@example.com"), rules).klass is None


# ---- subject and pattern -------------------------------------------------------------


def test_a_subject_rule_matches_text_inside_the_subject_ignoring_case() -> None:
    rules = _rules(junk=[{"subject": "[promo-test]"}])

    verdict = evaluate(_message(subject="Mira el [PROMO-TEST] de hoy"), rules)

    assert verdict.klass == "junk"
    assert verdict.matched == ("junk[0]",)


def test_a_pattern_rule_searches_subject_and_snippet() -> None:
    rules = _rules(junk=[{"pattern": "(?i)last chance"}])

    verdict = evaluate(_message(subject="Oferta", snippet="LAST CHANCE to save"), rules)

    assert verdict.klass == "junk"


def test_a_pattern_that_is_not_a_regular_expression_is_rejected_at_load() -> None:
    with pytest.raises(ValidationError) as error:
        MailRule.model_validate({"pattern": "(unclosed"})

    assert "pattern" in str(error.value)


def test_a_pattern_longer_than_200_characters_is_rejected_at_load() -> None:
    with pytest.raises(ValidationError):
        MailRule.model_validate({"pattern": "a" * 201})


def test_a_pattern_of_200_characters_is_accepted() -> None:
    assert MailRule.model_validate({"pattern": "a" * 200}).pattern == "a" * 200


# ---- a rule with several fields needs all of them -------------------------------------


def test_a_rule_with_several_fields_needs_every_one_of_them() -> None:
    rules = _rules(offers_of_interest=[{"sender": "@shop.example.net", "subject": "sale"}])

    assert evaluate(_message(sender="x@shop.example.net", subject="Big sale"), rules).klass == (
        "informational"
    )
    assert evaluate(_message(sender="x@shop.example.net", subject="News"), rules).klass is None
    assert evaluate(_message(sender="x@other.example.net", subject="Big sale"), rules).klass is None


def test_a_rule_needs_at_least_one_criterion() -> None:
    with pytest.raises(ValidationError):
        MailRule.model_validate({})


@pytest.mark.parametrize("sender", ["sin arroba", "@", "a@b@c", "@dom inio"])
def test_a_malformed_sender_is_rejected_at_load(sender: str) -> None:
    with pytest.raises(ValidationError):
        MailRule.model_validate({"sender": sender})


# ---- precedence of the classes -----------------------------------------------------------


def test_always_important_beats_junk() -> None:
    rules = _rules(
        always_important=[{"sender": "@example.edu"}],
        junk=[{"subject": "Hola"}],
    )

    verdict = evaluate(_message(subject="Hola"), rules)

    assert verdict.klass == "important"
    assert set(verdict.matched) == {"always_important[0]", "junk[0]"}


def test_junk_beats_informational() -> None:
    rules = _rules(junk=[{"subject": "Hola"}], informational_only=[{"subject": "Hola"}])

    assert evaluate(_message(subject="Hola"), rules).klass == "junk"


def test_informational_beats_offers_of_interest_which_is_informational() -> None:
    rules = _rules(
        informational_only=[{"subject": "Hola"}],
        offers_of_interest=[{"subject": "Hola"}],
    )
    assert evaluate(_message(subject="Hola"), rules).klass == "informational"

    only_offers = _rules(offers_of_interest=[{"subject": "Hola"}])
    assert evaluate(_message(subject="Hola"), only_offers).klass == "informational"


def test_no_rule_matching_gives_no_class_and_no_labels() -> None:
    verdict = evaluate(_message(), _rules())

    assert verdict.klass is None
    assert verdict.labels == ()
    assert verdict.matched == ()


# ---- labels: own Gmail labels, independent of the class (D-084) -----------------------


def test_a_label_rule_gives_its_label_with_no_class() -> None:
    rules = _rules(labels=[{"label": "jarvis-test/ESEN", "subject": "[ESEN-TEST]"}])

    verdict = evaluate(_message(subject="[ESEN-TEST] Reunion"), rules)

    assert verdict.klass is None
    assert verdict.labels == ("jarvis-test/ESEN",)


def test_every_matching_label_is_given_once() -> None:
    rules = _rules(
        labels=[
            {"label": "Finanzas", "sender": "@bank.example.net"},
            {"label": "Finanzas", "subject": "estado"},
            {"label": "ESEN", "sender": "@example.edu"},
        ]
    )

    verdict = evaluate(_message(sender="x@bank.example.net", subject="Estado de cuenta"), rules)

    assert verdict.labels == ("Finanzas",)
    assert verdict.matched == ("labels[0]", "labels[1]")


def test_a_labeled_message_can_also_match_a_class() -> None:
    rules = _rules(
        informational_only=[{"subject": "Resumen"}],
        labels=[{"label": "ESEN", "sender": "@example.edu"}],
    )

    verdict = evaluate(_message(subject="Resumen semanal"), rules)

    assert verdict.klass == "informational"
    assert verdict.labels == ("ESEN",)


# ---- LabelRule schema (plan phase 4, § 5 step 2) ---------------------------------------


@pytest.mark.parametrize(
    "label",
    ["INBOX", "UNREAD", "TRASH", "SPAM", "DRAFT", "SENT", "STARRED", "IMPORTANT", "CHAT"],
)
def test_a_gmail_system_label_cannot_be_a_rule_label(label: str) -> None:
    with pytest.raises(ValidationError):
        LabelRule.model_validate({"label": label, "sender": "@example.edu"})


def test_a_category_label_cannot_be_a_rule_label() -> None:
    with pytest.raises(ValidationError):
        LabelRule.model_validate({"label": "CATEGORY_PROMOTIONS", "sender": "@example.edu"})


def test_a_label_rule_needs_a_label_and_a_criterion() -> None:
    with pytest.raises(ValidationError):
        LabelRule.model_validate({"sender": "@example.edu"})
    with pytest.raises(ValidationError):
        LabelRule.model_validate({"label": "ESEN"})
    with pytest.raises(ValidationError):
        LabelRule.model_validate({"label": "   ", "sender": "@example.edu"})


def test_a_label_longer_than_100_characters_is_rejected() -> None:
    with pytest.raises(ValidationError):
        LabelRule.model_validate({"label": "x" * 101, "sender": "@example.edu"})


def test_mail_rules_accept_labels_and_default_to_none() -> None:
    rules = _rules(labels=[{"label": "ESEN", "sender": "@example.edu"}])

    assert rules.labels[0].label == "ESEN"
    assert _rules().labels == ()


def test_unknown_keys_in_a_label_rule_are_rejected() -> None:
    with pytest.raises(ValidationError):
        LabelRule.model_validate({"label": "ESEN", "sender": "@example.edu", "class": "junk"})
