"""The reads of a triage pass fill the pass (D-079): the provenance hook observes the Gmail reads
of production while a pass is open, and nothing otherwise."""

import json
from pathlib import Path
from typing import Any

from support_mail import ROOT, SANDBOX, Store

from jarvis.mail.passes import MailPasses
from jarvis.tools.model import Context, FilterContext, ToolCall
from jarvis.tools.names import GMAIL_GET_MESSAGE, GMAIL_LIST_LABELS, GMAIL_SEARCH_THREADS
from jarvis.tools.provenance import Provenance

FIXTURE = Path(__file__).parent / "fixtures" / "gmail" / "search_threads.json"
PRODUCTION = FilterContext(Context.CHAT, "production", None)
STAGING = FilterContext(Context.CHAT, "staging", None)
SEARCH = ToolCall(GMAIL_SEARCH_THREADS, {"query": "is:unread in:inbox"})


def _provenance(passes: MailPasses) -> Provenance:
    return Provenance(
        SANDBOX,
        Store(set()),
        production_root=ROOT,
        production_observed=Store(set()),
        mail_passes=passes,
    )


def _search_response() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def test_a_production_search_fills_the_open_pass() -> None:
    passes = MailPasses()
    mail_pass = passes.open([])

    _provenance(passes).observe(SEARCH, _search_response(), PRODUCTION)

    assert mail_pass.is_observed("msg0000000000001") is True
    assert mail_pass.labels_before("msg0000000000001") == (
        "UNREAD",
        "INBOX",
        "CATEGORY_PERSONAL",
        "Label_41",
    )
    assert mail_pass.is_observed("msg0000000000008") is True


def test_a_production_get_message_fills_the_open_pass() -> None:
    passes = MailPasses()
    mail_pass = passes.open([])
    raw = _search_response()["threads"][0]["messages"][0]

    _provenance(passes).observe(
        ToolCall(GMAIL_GET_MESSAGE, {"messageId": "msg0000000000001"}), raw, PRODUCTION
    )

    assert mail_pass.is_observed("msg0000000000001") is True


def test_list_labels_resolves_the_own_labels_of_the_open_pass() -> None:
    passes = MailPasses()
    mail_pass = passes.open(["ESEN"])
    answer = {"labels": [{"labelId": "Label_41", "name": "ESEN", "labelType": "USER"}]}

    _provenance(passes).observe(ToolCall(GMAIL_LIST_LABELS, {}), answer, PRODUCTION)

    assert mail_pass.own_label_ids() == frozenset({"Label_41"})


def test_reads_with_no_open_pass_record_nothing() -> None:
    passes = MailPasses()

    _provenance(passes).observe(SEARCH, _search_response(), PRODUCTION)

    assert passes.current() is None


def test_a_staging_read_fills_the_pass_with_the_label_photo() -> None:
    """D-086: in staging the pass keeps the labels of each message read, so a chat trash of the
    sandbox has its photo and its undo."""
    passes = MailPasses()
    mail_pass = passes.open([])

    _provenance(passes).observe(SEARCH, _search_response(), STAGING)

    assert mail_pass.is_observed("msg0000000000001") is True
    assert mail_pass.labels_before("msg0000000000001") is not None


def test_a_malformed_read_records_nothing_and_does_not_raise() -> None:
    passes = MailPasses()
    mail_pass = passes.open([])

    _provenance(passes).observe(SEARCH, "no es una respuesta", PRODUCTION)

    assert mail_pass.is_observed("msg0000000000001") is False
