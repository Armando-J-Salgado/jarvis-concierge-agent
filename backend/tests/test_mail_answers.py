"""Answering a doubtful message (plan phase 4, D-082, D-087): the answer reads the message in an
open pass, writes one exact batch, records the write with its inverse, and proposes a rule. A
that is gone is dismissed; a failed read or write keeps the question pending with the reason.
Nothing here calls Gmail, the Agent SDK or the application (D-012).
"""

import json
import sqlite3
from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
import yaml
from support_actions import FakeClock, make_registry, open_store

from jarvis.actions.changes import ActionChange
from jarvis.actions.service import ActionsService
from jarvis.brain.base import BrainEvent, BrainRequest, ExactResult, ExactStatus
from jarvis.config.schemas import MailRules
from jarvis.mail.answers import QuestionAnswers
from jarvis.mail.passes import MailPasses
from jarvis.mail.rule_proposals import RuleProposals
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    GMAIL_GET_MESSAGE,
    GMAIL_TRASH_MESSAGE,
    GMAIL_UNTRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)
from jarvis.tools.responses import gmail_message_metadata

BASE = (
    "always_important: []\ninformational_only: []\njunk: []\noffers_of_interest: []\nlabels: []\n"
)
MSG = "msg0000000000001"


class Gmail:
    """Scripted connector answers. ``message`` is the get_message answer (None: the message is
    gone); ``read_status`` and ``write_status`` are what the brain reports for the batches."""

    def __init__(
        self,
        *,
        message: dict[str, Any] | None,
        read_status: ExactStatus = "executed",
        write_status: ExactStatus = "executed",
        passes: MailPasses | None = None,
    ) -> None:
        self.message = message
        self.read_status: ExactStatus = read_status
        self.write_status: ExactStatus = write_status
        self.passes = passes
        self.calls: list[ToolCall] = []

    async def run_exact(self, calls: Sequence[ToolCall]) -> list[ExactResult]:
        results: list[ExactResult] = []
        for call in calls:
            self.calls.append(call)
            if call.name == GMAIL_GET_MESSAGE:
                if self.read_status != "executed":
                    results.append(ExactResult(call, self.read_status, None))
                    continue
                response = {} if self.message is None else self.message
                message = gmail_message_metadata(response)
                if message is not None and self.passes is not None:
                    current = self.passes.current()
                    if current is not None:
                        current.observe([message])
                results.append(ExactResult(call, "executed", response))
            else:
                results.append(ExactResult(call, self.write_status, {}))
        return results


def message(labels: Sequence[str] = ("UNREAD", "INBOX", "CATEGORY_PERSONAL")) -> dict[str, Any]:
    return {
        "id": MSG,
        "threadId": "thr0000000000001",
        "sender": "shop@shop.example.net",
        "date": "2026-12-22T10:00:00Z",
        "labelIds": list(labels),
    }


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


def build(
    conn: sqlite3.Connection,
    tmp_path: Path,
    gmail: Gmail,
    *,
    rules_text: str = BASE,
    busy: bool = False,
) -> tuple[QuestionAnswers, ActionsService, Path, list[ActionChange], MailPasses, Any]:
    clock = FakeClock()
    passes = MailPasses()
    gmail.passes = passes
    registry = make_registry(conn, clock, passes=passes)
    path = tmp_path / "reglas-correo.yaml"
    path.write_text(rules_text, encoding="utf-8")
    rules = MailRules.model_validate(yaml.safe_load(rules_text))
    proposals = RuleProposals(
        registry,
        path=path,
        env="production",
        rules=lambda: rules,
        reload=lambda: None,
    )
    changes: list[ActionChange] = []
    answers = QuestionAnswers(
        registry,
        passes=passes,
        run_exact=gmail.run_exact,
        rule_labels=lambda: (),
        proposals=proposals,
        publish=changes.append,
    )
    if busy:
        passes.open(())
    service = ActionsService(registry, _NoBrain(), changes.append, clock=clock)
    return answers, service, path, changes, passes, registry


class _NoBrain:
    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        raise AssertionError("the answer never runs the brain through the actions service")
        yield  # pragma: no cover

    async def reset_session(self) -> None:  # pragma: no cover
        return None

    async def aclose(self) -> None:  # pragma: no cover
        return None


def ask(registry: Any, sender: str = "shop@shop.example.net") -> int:
    question = registry.ask(message_id=MSG, sender=sender, subject="Oferta", snippet="Texto corto")
    return int(question.id)


async def test_junk_moves_the_message_to_the_trash_records_it_and_proposes_the_domain(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _service, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "junk")

    assert outcome.ok is True
    assert outcome.status == "answered"
    assert [c.name for c in gmail.calls] == [GMAIL_GET_MESSAGE, GMAIL_TRASH_MESSAGE]
    answered = registry.get(question_id)
    assert answered is not None
    assert (answered.status, answered.answer) == ("answered", "junk")
    executed = [r for r in conn.execute("SELECT type, status FROM actions").fetchall()]
    assert ("executed", "done") in [tuple(r) for r in executed]
    proposal = [r for r in conn.execute("SELECT description FROM actions WHERE type = 'proposed'")]
    assert [tuple(r) for r in proposal] == [('Add to junk: sender "@shop.example.net"',)]
    context = conn.execute(
        "SELECT description, sender, mail_reason FROM actions WHERE type = 'executed'"
    ).fetchone()
    assert tuple(context) == ("Moved to trash", "shop@shop.example.net", "answered: junk")


async def test_the_trash_is_recorded_with_its_inverse_back_to_the_inbox(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    await answers.answer(question_id, "junk")

    row = conn.execute("SELECT inverse_json FROM actions WHERE type = 'executed'").fetchone()
    inverse = json.loads(row[0])
    assert [item["name"] for item in inverse] == [
        GMAIL_UNTRASH_MESSAGE,
        GMAIL_UPDATE_MESSAGE_LABELS,
    ]
    assert inverse[1]["input"] == {"messageId": MSG, "addLabelIds": ["INBOX"]}


async def test_informational_removes_unread_and_proposes_the_rule(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "informational")

    assert outcome.ok is True
    write = gmail.calls[-1]
    assert write.name == GMAIL_UPDATE_MESSAGE_LABELS
    assert write.input == {"messageId": MSG, "removeLabelIds": ["UNREAD"]}
    proposal = conn.execute("SELECT description FROM actions WHERE type = 'proposed'").fetchone()
    assert proposal[0] == 'Add to informational only: sender "@shop.example.net"'


async def test_informational_on_a_read_message_writes_nothing(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message(("INBOX", "CATEGORY_PERSONAL")))
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "informational")

    assert outcome.status == "answered"
    assert [c.name for c in gmail.calls] == [GMAIL_GET_MESSAGE]


async def test_important_writes_nothing_and_proposes_always_important(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "important")

    assert outcome.status == "answered"
    assert [c.name for c in gmail.calls] == [GMAIL_GET_MESSAGE]
    proposal = conn.execute("SELECT description FROM actions WHERE type = 'proposed'").fetchone()
    assert proposal[0] == 'Add to always important: sender "@shop.example.net"'


async def test_a_generic_domain_is_proposed_by_its_exact_address(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry, sender="amiga@gmail.com")

    await answers.answer(question_id, "important")

    proposal = conn.execute("SELECT description FROM actions WHERE type = 'proposed'").fetchone()
    assert proposal[0] == 'Add to always important: sender "amiga@gmail.com"'


async def test_no_proposal_when_the_same_rule_already_exists(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    rules = 'always_important:\n  - sender: "@shop.example.net"\n' + BASE.split("\n", 1)[1]
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail, rules_text=rules)
    question_id = ask(registry)

    await answers.answer(question_id, "important")

    assert conn.execute("SELECT COUNT(*) FROM actions WHERE type = 'proposed'").fetchone()[0] == 0


async def test_a_message_that_is_gone_dismisses_the_question_and_writes_nothing(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=None)
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "junk")

    assert outcome.status == "dismissed"
    assert outcome.reason == "message_gone"
    dismissed = registry.get(question_id)
    assert dismissed is not None
    assert (dismissed.status, dismissed.reason) == ("dismissed", "message_gone")
    assert [c.name for c in gmail.calls] == [GMAIL_GET_MESSAGE]


async def test_a_failed_read_keeps_the_question_pending_with_the_reason(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message(), read_status="not_executed")
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "junk")

    assert outcome.ok is False
    assert outcome.status == "pending"
    pending = registry.get(question_id)
    assert pending is not None
    assert (pending.status, pending.reason) == ("pending", "read_failed")
    assert [c.name for c in gmail.calls] == [GMAIL_GET_MESSAGE]


async def test_a_failed_write_keeps_the_question_pending_with_the_reason(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message(), write_status="failed")
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "junk")

    assert outcome.status == "pending"
    pending = registry.get(question_id)
    assert pending is not None
    assert (pending.status, pending.reason) == ("pending", "write_failed")
    assert conn.execute("SELECT COUNT(*) FROM actions WHERE type = 'proposed'").fetchone()[0] == 0


async def test_answering_twice_is_refused_as_an_invalid_state(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)
    await answers.answer(question_id, "important")

    outcome = await answers.answer(question_id, "junk")

    assert outcome.ok is False
    assert outcome.reason == "invalid_state"
    assert [c.name for c in gmail.calls] == [GMAIL_GET_MESSAGE]


async def test_an_open_pass_elsewhere_keeps_the_question_pending(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _, _, _, _, registry = build(conn, tmp_path, gmail, busy=True)
    question_id = ask(registry)

    outcome = await answers.answer(question_id, "junk")

    assert outcome.status == "pending"
    assert outcome.reason == "pass_busy"
    assert gmail.calls == []
    pending = registry.get(question_id)
    assert pending is not None
    assert pending.reason == "pass_busy"


async def test_the_pass_is_closed_after_the_answer(
    conn: sqlite3.Connection, tmp_path: Path
) -> None:
    gmail = Gmail(message=message())
    answers, _, _, _, passes, registry = build(conn, tmp_path, gmail)
    question_id = ask(registry)

    await answers.answer(question_id, "junk")

    assert passes.current() is None
