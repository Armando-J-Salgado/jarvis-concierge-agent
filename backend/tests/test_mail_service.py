"""MailTriageService (plan phase 4, § 5 step 6, D-079 to D-086): one pass over scripted answers.

The reads and the writes go through stubs that answer like the connector, and the model is a stub
that reads the batch text and answers with the classes the test chose. Nothing here calls Gmail,
the Agent SDK or the store of the application (D-012).
"""

import json
import sqlite3
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from support_actions import FakeClock, make_registry, open_store

from jarvis.brain.base import ExactResult, ExactStatus
from jarvis.config.schemas import MailRules
from jarvis.mail.classify import BatchClassifier
from jarvis.mail.passes import MailPasses
from jarvis.mail.seen import SeenStore
from jarvis.mail.service import MAX_PER_PASS, MailTriageService
from jarvis.mail.store import MailStore
from jarvis.tools.model import ToolCall
from jarvis.tools.names import (
    GMAIL_LABEL_MESSAGE,
    GMAIL_LIST_LABELS,
    GMAIL_SEARCH_THREADS,
    GMAIL_TRASH_MESSAGE,
    GMAIL_UPDATE_MESSAGE_LABELS,
)

GMAIL = "mcp__claude_ai_Gmail__"
ESEN_ID = "Label_41"
BASE = datetime(2026, 12, 21, 9, 0, tzinfo=UTC)
RULES = MailRules.model_validate(
    {
        "junk": [{"subject": "[PROMO-TEST]"}],
        "labels": [{"label": "jarvis-test/ESEN", "subject": "[ESEN-TEST]"}],
    }
)


def raw(
    number: int,
    subject: str,
    labels: Sequence[str] = ("UNREAD", "INBOX", "CATEGORY_PERSONAL"),
    *,
    minutes: int | None = None,
) -> dict[str, Any]:
    """One message as ``search_threads`` returns it (captured shape)."""
    date = BASE + timedelta(minutes=number if minutes is None else minutes)
    return {
        "id": f"msg{number:04d}",
        "threadId": f"thr{number:04d}",
        "sender": f"sender{number}@example.org",
        "addressDisplayNames": [],
        "toRecipients": [],
        "subject": subject,
        "snippet": f"snippet {number}",
        "date": date.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "internalDate": str(int(date.timestamp() * 1000)),
        "labelIds": list(labels),
    }


class Gmail:
    """Scripted connector answers. ``failing`` names the writes that answer an error; the search
    answers ``search_status`` when it is not ``executed``."""

    def __init__(
        self,
        messages: Sequence[dict[str, Any]],
        *,
        token: str | None = None,
        failing: frozenset[str] = frozenset(),
        search_status: ExactStatus = "executed",
    ) -> None:
        self.messages = list(messages)
        self.token = token
        self.failing = failing
        self.search_status: ExactStatus = search_status
        self.calls: list[ToolCall] = []

    async def run_exact(self, calls: Sequence[ToolCall]) -> list[ExactResult]:
        results: list[ExactResult] = []
        for call in calls:
            self.calls.append(call)
            if call.name == GMAIL_SEARCH_THREADS and self.search_status != "executed":
                results.append(ExactResult(call, self.search_status, None))
            elif call.name == GMAIL_SEARCH_THREADS:
                answer: dict[str, Any] = {
                    "threads": [
                        {"id": f"t{index}", "messages": [message]}
                        for index, message in enumerate(self.messages)
                    ]
                }
                if self.token is not None:
                    answer["nextPageToken"] = self.token
                results.append(ExactResult(call, "executed", answer))
            elif call.name == GMAIL_LIST_LABELS:
                labels = [{"labelId": ESEN_ID, "name": "jarvis-test/ESEN"}]
                results.append(ExactResult(call, "executed", {"labels": labels}))
            elif call.name in self.failing:
                results.append(ExactResult(call, "executed", {"isError": True}))
            else:
                results.append(ExactResult(call, "executed", {}))
        return results

    def writes(self) -> list[ToolCall]:
        return [c for c in self.calls if c.name not in (GMAIL_SEARCH_THREADS, GMAIL_LIST_LABELS)]


class Model:
    """A stub of the classification brain: it reads the ids from the batch text, as the real
    prompt lists them, and answers with ``classes`` (default doubtful). ``finished=False`` is a
    brain that failed (quota or an error)."""

    def __init__(self, classes: dict[str, str], *, finished: bool = True) -> None:
        self.classes = classes
        self.finished = finished
        self.texts: list[str] = []
        self.classifier: BatchClassifier | None = None

    async def run(self, text: str) -> bool:
        self.texts.append(text)
        ids = [json.loads(line)["id"] for line in text.splitlines() if line.startswith("{")]
        if self.finished and self.classifier is not None:
            payload = [{"id": i, "class": self.classes.get(i, "doubtful")} for i in ids]
            self.classifier.record({"classes": payload})
        return self.finished


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


def make_service(
    conn: sqlite3.Connection,
    gmail: Gmail,
    model: Model,
    *,
    profile: str = "production",
    enabled: bool = True,
    clock: FakeClock | None = None,
    rules: MailRules = RULES,
) -> tuple[MailTriageService, MailPasses, FakeClock]:
    now = clock if clock is not None else FakeClock(BASE + timedelta(hours=1))
    passes = MailPasses()
    registry = make_registry(conn, now, passes=passes)
    classifier = BatchClassifier()
    model.classifier = classifier
    events: list[object] = []
    service = MailTriageService(
        conn,
        run_exact=gmail.run_exact,
        run_classify=model.run,
        passes=passes,
        registry=registry,
        classifier=classifier,
        publish=events.append,
        clock=now,
        profile=profile,  # type: ignore[arg-type]
        sandbox_label="jarvis-test",
        rules=rules,
        enabled=enabled,
    )
    return service, passes, now


async def test_without_a_baseline_the_pass_reads_nothing(conn: sqlite3.Connection) -> None:
    gmail = Gmail([raw(1, "Hola")])
    service, _, _ = make_service(conn, gmail, Model({}))

    await service.refresh()

    assert gmail.calls == []
    assert service.panel_data()["status"] == "no_baseline"


async def test_a_profile_without_mail_reads_nothing(conn: sqlite3.Connection) -> None:
    gmail = Gmail([raw(1, "Hola")])
    service, _, _ = make_service(conn, gmail, Model({}), enabled=False)

    await service.refresh(days=7)

    assert gmail.calls == []


async def test_a_rule_junk_goes_to_the_trash_without_the_model(conn: sqlite3.Connection) -> None:
    gmail = Gmail([raw(1, "[PROMO-TEST] Oferta", ("UNREAD", "INBOX", "CATEGORY_PERSONAL"))])
    model = Model({})
    service, _, _ = make_service(conn, gmail, model)

    await service.refresh(days=7)

    assert [c.name for c in gmail.writes()] == [GMAIL_TRASH_MESSAGE]
    assert model.texts == []
    assert service.panel_data()["counts"]["trashed"] == 1


async def test_model_junk_is_trashed_only_with_the_promotions_category(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail(
        [
            raw(1, "Promo", ("UNREAD", "INBOX", "CATEGORY_PROMOTIONS")),
            raw(2, "Estado", ("UNREAD", "INBOX", "CATEGORY_UPDATES")),
        ]
    )
    model = Model({"msg0001": "junk", "msg0002": "junk"})
    service, _, _ = make_service(conn, gmail, model)

    await service.refresh(days=7)

    trashed = [c.input["messageId"] for c in gmail.writes() if c.name == GMAIL_TRASH_MESSAGE]
    assert trashed == ["msg0001"]
    assert service.panel_data()["counts"]["doubtful"] == 1


async def test_informational_loses_unread_and_important_is_left_alone(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail([raw(1, "Boletin"), raw(2, "Hola")])
    service, _, _ = make_service(
        conn, gmail, Model({"msg0001": "informational", "msg0002": "important"})
    )

    await service.refresh(days=7)

    writes = gmail.writes()
    assert [c.name for c in writes] == [GMAIL_UPDATE_MESSAGE_LABELS]
    assert writes[0].input == {"messageId": "msg0001", "removeLabelIds": ["UNREAD"]}
    assert service.panel_data()["counts"]["read"] == 1
    assert service.panel_data()["counts"]["important"] == 1


async def test_an_own_label_is_added_only_when_the_message_lacks_it(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail(
        [
            raw(1, "[ESEN-TEST] Reunion", ("UNREAD", "INBOX", "CATEGORY_PERSONAL")),
            raw(2, "[ESEN-TEST] Ya", ("UNREAD", "INBOX", ESEN_ID)),
        ]
    )
    service, _, _ = make_service(
        conn, gmail, Model({"msg0001": "important", "msg0002": "important"})
    )

    await service.refresh(days=7)

    labels = [c.input for c in gmail.writes() if c.name == GMAIL_LABEL_MESSAGE]
    assert labels == [{"messageId": "msg0001", "labelIds": [ESEN_ID]}]
    assert service.panel_data()["counts"]["labeled"] == 1


async def test_a_label_that_gmail_does_not_have_is_reported_and_not_written(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail([raw(1, "[ESEN-TEST] x")])
    # The rule names a label that the list of Gmail does not have.
    rules = MailRules.model_validate(
        {"labels": [{"label": "jarvis-test/Finanzas", "subject": "[ESEN-TEST]"}]}
    )
    service, _, _ = make_service(conn, gmail, Model({"msg0001": "important"}), rules=rules)

    await service.refresh(days=7)

    assert gmail.writes() == []
    assert service.panel_data()["missing_labels"] == ["jarvis-test/Finanzas"]


async def test_a_failed_model_batch_writes_nothing_for_its_messages(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail([raw(1, "Boletin"), raw(2, "[PROMO-TEST] Oferta")])
    service, _, _ = make_service(conn, gmail, Model({"msg0001": "informational"}, finished=False))

    await service.refresh(days=7)

    assert [c.name for c in gmail.writes()] == [GMAIL_TRASH_MESSAGE]
    assert gmail.writes()[0].input == {"messageId": "msg0002"}
    rows = MailStore(conn).results_of(_only_pass_id(conn))
    assert {row["message_id"]: row["status"] for row in rows} == {
        "msg0001": "unclassified",
        "msg0002": "done",
    }


async def test_a_failed_write_is_annotated_and_the_others_still_run(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail(
        [raw(1, "[PROMO-TEST] a"), raw(2, "[PROMO-TEST] b")],
        failing=frozenset({GMAIL_TRASH_MESSAGE}),
    )
    service, _, _ = make_service(conn, gmail, Model({}))

    await service.refresh(days=7)

    assert len(gmail.writes()) == 2
    assert service.panel_data()["counts"]["trashed"] == 0
    statuses = [row["status"] for row in MailStore(conn).results_of(_only_pass_id(conn))]
    assert statuses == ["failed", "failed"]


async def test_a_failed_read_saves_failed_keeps_the_marker_and_closes_the_pass(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail([raw(1, "Hola")], search_status="failed")
    service, passes, _ = make_service(conn, gmail, Model({}))

    await service.refresh(days=7)

    assert service.panel_data()["status"] == "failed"
    assert passes.current() is None
    assert MailStore(conn).state().marker_epoch is None


async def test_a_pass_that_failed_in_the_model_still_closes_the_pass(
    conn: sqlite3.Connection,
) -> None:
    class Broken(Model):
        async def run(self, text: str) -> bool:
            raise RuntimeError("the brain crashed")

    gmail = Gmail([raw(1, "Hola")])
    service, passes, _ = make_service(conn, gmail, Broken({}))

    await service.refresh(days=7)

    assert passes.current() is None
    assert service.panel_data()["counts"]["doubtful"] == 1


async def test_more_than_fifty_unread_process_fifty_then_the_rest(conn: sqlite3.Connection) -> None:
    messages = [raw(number, f"Mensaje {number}") for number in range(1, 61)]
    gmail = Gmail(messages)
    model = Model({})
    service, _, clock = make_service(conn, gmail, model)

    await service.refresh(days=7)
    first = service.panel_data()
    assert MAX_PER_PASS == 50
    assert len(model.texts) == 2  # 50 messages in batches of 25
    assert first["more"] is True
    assert first["counts"]["doubtful"] == 50

    clock.advance(timedelta(minutes=5))
    await service.refresh()
    second = service.panel_data()

    assert second["more"] is False
    assert second["counts"]["doubtful"] == 10
    assert len(model.texts) == 3


async def test_seen_messages_are_not_processed_again(conn: sqlite3.Connection) -> None:
    # The first pass trashes msg0001 (no longer unread in Gmail); msg0002 is a doubtful one that
    # stays unread in the inbox, so the next passes see it again.
    gmail = Gmail([raw(1, "[PROMO-TEST] a")])
    model = Model({})
    service, _, _ = make_service(conn, gmail, model)
    await service.refresh(days=7)
    gmail.messages = [raw(2, "Duda", ("UNREAD", "INBOX", "CATEGORY_PERSONAL"))]
    await service.refresh()
    gmail.calls.clear()
    await service.refresh()

    assert [c.name for c in gmail.calls] == [GMAIL_SEARCH_THREADS, GMAIL_LIST_LABELS]
    assert len(model.texts) == 1  # msg0002 was classified once, in the second pass


async def test_the_writes_of_a_pass_are_actions_with_their_inverse(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail([raw(1, "[PROMO-TEST] a")])
    service, _, _ = make_service(conn, gmail, Model({}))

    await service.refresh(days=7)

    rows = conn.execute("SELECT description, inverse_json FROM actions").fetchall()
    assert len(rows) == 1
    assert rows[0]["inverse_json"] is not None
    assert "untrash_message" in rows[0]["inverse_json"]


async def test_a_pass_write_says_its_verb_sender_subject_and_reason(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail([raw(1, "[PROMO-TEST] a")])
    service, _, _ = make_service(conn, gmail, Model({}))

    await service.refresh(days=7)

    row = conn.execute("SELECT description, sender, subject, mail_reason FROM actions").fetchone()
    assert row["description"] == "Moved to trash"
    assert row["sender"]
    assert row["subject"]
    assert row["mail_reason"] == "junk rule"


async def test_the_panel_data_has_counts_and_codes_only(conn: sqlite3.Connection) -> None:
    gmail = Gmail([raw(1, "[PROMO-TEST] secreto", ("UNREAD", "INBOX", "CATEGORY_PERSONAL"))])
    service, _, _ = make_service(conn, gmail, Model({}))

    await service.refresh(days=7)

    text = json.dumps(service.panel_data())
    assert "secreto" not in text
    assert "sender1@example.org" not in text
    assert set(service.panel_data()) == {"updated_at", "status", "counts", "more", "missing_labels"}


def _only_pass_id(conn: sqlite3.Connection) -> str:
    row = conn.execute("SELECT pass_id FROM mail_triage ORDER BY id DESC LIMIT 1").fetchone()
    assert row is not None
    return str(row["pass_id"])


async def test_a_pass_keeps_the_important_and_informational_mail_locally(
    conn: sqlite3.Connection,
) -> None:
    """D-096: the important and informational mail keep sender, subject and snippet; Jarvis's own
    read mark takes an important message out of today, but the informational list keeps it."""
    gmail = Gmail([raw(1, "Contrato para firmar"), raw(2, "Boletin semanal")])
    model = Model({"msg0001": "important", "msg0002": "informational"})
    service, _, now = make_service(conn, gmail, model)
    service_seen = SeenStore(conn)

    await service.refresh(days=7)

    important = service_seen.important_since(now() - timedelta(hours=24))
    assert [(m.message_id, m.subject) for m in important] == [("msg0001", "Contrato para firmar")]
    assert important[0].sender == "sender1@example.org"
    informational = service_seen.informational_since(now() - timedelta(hours=24))
    assert [m.subject for m in informational] == ["Boletin semanal"]


async def test_informational_mail_read_by_the_pass_stays_in_the_list(
    conn: sqlite3.Connection,
) -> None:
    gmail = Gmail([raw(2, "Boletin semanal")])
    model = Model({"msg0002": "informational"})
    service, _, now = make_service(conn, gmail, model)

    await service.refresh(days=7)

    listed = SeenStore(conn).informational_since(now() - timedelta(hours=24))
    assert [m.message_id for m in listed] == ["msg0002"]
