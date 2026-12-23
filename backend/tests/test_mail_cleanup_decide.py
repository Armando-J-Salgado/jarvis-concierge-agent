"""The decision of one message in the inbox cleanup (plan phase 4, § 7, D-088, D-089): rules first,
then the category shortcut for Promotions and Social, then the model for Updates and Primary, and
the planned action. Pure: no connector, no model, no store (D-012)."""

from datetime import UTC, datetime

from support_mail import OWN_LABEL, mail_message

from jarvis.config.schemas import MailRules
from jarvis.mail.cleanup_plan import cleanup_decision, cleanup_plan
from jarvis.mail.cleanup_store import Category
from jarvis.mail.model import MailMessage
from jarvis.mail.rules import evaluate

RULES = MailRules.model_validate(
    {
        "always_important": [{"sender": "@uni.example.edu"}],
        "junk": [{"subject": "[PROMO-TEST]"}],
        "labels": [{"label": "ESEN", "subject": "[ESEN-TEST]"}],
    }
)
PROMO = ("INBOX", "UNREAD", "CATEGORY_PROMOTIONS")
SOCIAL = ("INBOX", "UNREAD", "CATEGORY_SOCIAL")
UPDATES = ("INBOX", "UNREAD", "CATEGORY_UPDATES")
LABEL_IDS = {"ESEN": OWN_LABEL}


def _with(subject: str, labels: tuple[str, ...], sender: str = "shop@example.net") -> MailMessage:
    base = mail_message("m1", labels)
    return MailMessage(
        id=base.id,
        thread_id=base.thread_id,
        sender=sender,
        sender_domain=sender.split("@", 1)[1],
        display_name="",
        subject=subject,
        snippet="texto",
        date=datetime(2026, 12, 21, tzinfo=UTC),
        label_ids=labels,
    )


def _decide(
    category: Category,
    message: MailMessage,
    *,
    model_class: str | None = None,
    model_failed: bool = False,
    questioned: bool = False,
) -> tuple[str, str, str]:
    verdict = evaluate(message, RULES)
    decision = cleanup_decision(
        message,
        category,
        verdict,
        model_class=model_class,
        model_failed=model_failed,
        questioned=questioned,
    )
    plan = cleanup_plan(decision, LABEL_IDS)
    return decision.klass, decision.source, plan.action


def test_a_promotion_without_a_rule_goes_to_the_trash_by_category() -> None:
    assert _decide("promotions", _with("Oferta", PROMO)) == ("junk", "category", "trash")


def test_a_social_message_without_a_rule_is_informational_and_marked_read() -> None:
    assert _decide("social", _with("Alguien te etiquetó", SOCIAL)) == (
        "informational",
        "category",
        "read",
    )


def test_an_always_important_sender_is_kept_even_in_promotions() -> None:
    message = _with("Oferta", PROMO, sender="ana@uni.example.edu")
    assert _decide("promotions", message) == ("important", "rule", "none")


def test_a_label_rule_in_promotions_labels_the_message_and_never_trashes_it() -> None:
    klass, source, action = _decide("promotions", _with("[ESEN-TEST] Oferta", PROMO))

    assert (klass, source, action) == ("doubtful", "category", "label")


def test_a_label_rule_already_applied_leaves_the_message_alone() -> None:
    message = _with("[ESEN-TEST] Oferta", (*PROMO, OWN_LABEL))
    assert _decide("promotions", message) == ("doubtful", "category", "none")


def test_a_junk_rule_trashes_an_update_without_the_model() -> None:
    assert _decide("updates", _with("[PROMO-TEST] Aviso", UPDATES)) == (
        "junk",
        "rule",
        "trash",
    )


def test_an_update_goes_by_the_model_and_junk_needs_promotions_to_trash() -> None:
    message = _with("Tu factura", UPDATES)
    assert _decide("updates", message, model_class="junk") == ("doubtful", "model", "none")
    assert _decide("updates", message, model_class="informational") == (
        "informational",
        "model",
        "read",
    )


def test_a_doubtful_update_is_left_alone() -> None:
    assert _decide("updates", _with("Hola", UPDATES), model_class="doubtful") == (
        "doubtful",
        "model",
        "none",
    )


def test_a_failed_batch_is_left_alone_with_its_fallback_source() -> None:
    assert _decide("primary", _with("Hola", UPDATES), model_failed=True) == (
        "doubtful",
        "fallback",
        "none",
    )


def test_a_message_with_a_pending_question_is_never_written() -> None:
    assert _decide("promotions", _with("Oferta", PROMO), questioned=True) == (
        "doubtful",
        "fallback",
        "none",
    )
