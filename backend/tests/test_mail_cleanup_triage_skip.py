"""The daily triage does not process what the inbox cleanup already handled (plan phase 4, § 7).
A stub connector answers the pass; nothing reaches Gmail (D-012)."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from support_actions import FakeClock, make_registry, open_store
from support_cleanup import raw

from jarvis.brain.base import ExactResult
from jarvis.config.schemas import MailRules
from jarvis.mail.classify import BatchClassifier
from jarvis.mail.passes import MailPasses
from jarvis.mail.service import MailTriageService
from jarvis.tools.model import ToolCall
from jarvis.tools.names import GMAIL_LIST_LABELS, GMAIL_SEARCH_THREADS, GMAIL_TRASH_MESSAGE

RULES = MailRules.model_validate({"junk": [{"subject": "[PROMO-TEST]"}]})


async def test_the_triage_skips_the_messages_the_cleanup_already_handled(tmp_path: Path) -> None:
    conn = open_store(tmp_path / "jarvis.db")
    clock = FakeClock()
    answer: dict[str, Any] = {
        "threads": [
            {"id": "t1", "messages": [raw(1, subject="[PROMO-TEST] a")]},
            {"id": "t2", "messages": [raw(2, subject="[PROMO-TEST] b")]},
        ]
    }
    sent: list[ToolCall] = []

    async def run_exact(calls: Sequence[ToolCall]) -> list[ExactResult]:
        results: list[ExactResult] = []
        for call in calls:
            sent.append(call)
            if call.name == GMAIL_SEARCH_THREADS:
                results.append(ExactResult(call, "executed", answer))
            elif call.name == GMAIL_LIST_LABELS:
                results.append(ExactResult(call, "executed", {"labels": []}))
            else:
                results.append(ExactResult(call, "executed", {}))
        return results

    async def run_classify(_text: str) -> bool:
        return True

    service = MailTriageService(
        conn,
        run_exact=run_exact,
        run_classify=run_classify,
        passes=MailPasses(),
        registry=make_registry(conn, clock),
        classifier=BatchClassifier(),
        publish=lambda _event: None,
        clock=clock,
        profile="production",
        sandbox_label="jarvis-test",
        rules=RULES,
        enabled=True,
        handled=lambda: frozenset({"msg0001"}),
    )

    await service.refresh(days=7)

    trashed = [call.input["messageId"] for call in sent if call.name == GMAIL_TRASH_MESSAGE]
    assert trashed == ["msg0002"]
