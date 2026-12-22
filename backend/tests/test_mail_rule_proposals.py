"""Rule proposals (plan phase 4, D-082, D-087): a proposal shows the exact change; accepting it
inserts the rule into reglas-correo.yaml and reloads the rules; undoing it restores the exact bytes,
and only when the file is still what Jarvis left. Rejecting changes nothing. The local tool
``mail_rule_propose`` only proposes; it never writes the file.
"""

import sqlite3
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import pytest
from support_actions import FakeClock, make_registry, open_store

from jarvis.actions.changes import ActionChange
from jarvis.actions.service import ActionsService
from jarvis.brain.base import BrainEvent, BrainRequest
from jarvis.config.schemas import MailRules
from jarvis.mail.rule_proposals import RuleProposals, mail_rule_handlers
from jarvis.store.repositories import ActionRecord

BASE = """# Production rules.
always_important: []      # e.g. - sender: "@example.edu"
informational_only: []
junk:
  - pattern: "(?i)last chance"   # keep
offers_of_interest: []
labels: []
"""


class Recorder:
    """Counts the reloads the service asks for, and holds the rules it reports."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.reloads = 0
        self.rules = MailRules()

    def reload(self) -> None:
        self.reloads += 1
        import yaml

        self.rules = MailRules.model_validate(yaml.safe_load(self.path.read_text(encoding="utf-8")))


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_store(tmp_path / "jarvis.db")
    yield connection
    connection.close()


@pytest.fixture
def setup(
    conn: sqlite3.Connection, tmp_path: Path
) -> tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]]:
    path = tmp_path / "reglas-correo.yaml"
    path.write_text(BASE, encoding="utf-8")
    clock = FakeClock()
    registry = make_registry(conn, clock)
    recorder = Recorder(path)
    recorder.reload()
    proposals = RuleProposals(
        registry,
        path=path,
        env="production",
        rules=lambda: recorder.rules,
        reload=recorder.reload,
    )
    changes: list[ActionChange] = []
    service = ActionsService(
        registry,
        _NoBrain(),
        changes.append,
        clock=clock,
        rule_changes=proposals,
    )
    return service, proposals, path, recorder, clock, changes


class _NoBrain:
    """A rule change never runs the brain: this one fails loudly if it is asked."""

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        raise AssertionError("a rule change must not run the brain")
        yield  # pragma: no cover

    async def reset_session(self) -> None:  # pragma: no cover
        raise AssertionError("a rule change must not run the brain")

    async def aclose(self) -> None:  # pragma: no cover
        return None


def test_a_proposal_shows_the_exact_change_and_changes_nothing(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    _, proposals, path, _, _, _ = setup

    record = proposals.propose("junk", {"sender": "@shop.example.net"})

    assert record is not None
    assert record.action_type == "proposed"
    assert record.status == "pending"
    assert record.description == 'Add to junk: sender "@shop.example.net"'
    assert path.read_text(encoding="utf-8") == BASE


def test_a_rule_that_already_exists_is_not_proposed_again(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    _, proposals, _, _, _, _ = setup

    assert proposals.propose("junk", {"pattern": "(?i)last chance"}) is None


def test_a_bad_rule_is_refused(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    _, proposals, _, _, _, _ = setup

    with pytest.raises(ValueError):
        proposals.propose("junk", {"sender": "not an address"})
    with pytest.raises(ValueError):
        proposals.propose("labels", {"sender": "@x.example"})  # a label is required
    with pytest.raises(ValueError):
        proposals.propose("nonexistent", {"sender": "@x.example"})


async def test_accepting_inserts_the_rule_keeps_the_comments_and_reloads(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    service, proposals, path, recorder, _, _ = setup
    record = proposals.propose("junk", {"sender": "@shop.example.net"})
    assert record is not None

    outcome = await service.accept(record.id)

    assert outcome.ok is True
    assert outcome.status == "accepted"
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Production rules.\n")
    assert '  - sender: "@shop.example.net"\n' in text
    assert "# keep" in text
    assert recorder.rules.junk[-1].sender == "@shop.example.net"
    assert recorder.reloads >= 2


async def test_undoing_an_accepted_rule_restores_the_exact_bytes(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    service, proposals, path, _, _, _ = setup
    path.write_bytes(BASE.encode("utf-8") + b"\r\n")
    before = path.read_bytes()
    record = proposals.propose("junk", {"sender": "@shop.example.net"})
    assert record is not None
    await service.accept(record.id)

    outcome = await service.undo(record.id)

    assert outcome.ok is True
    assert outcome.status == "undone"
    assert path.read_bytes() == before


async def test_undo_refuses_when_the_file_was_edited_since(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    service, proposals, path, _, _, _ = setup
    record = proposals.propose("junk", {"sender": "@shop.example.net"})
    assert record is not None
    await service.accept(record.id)
    edited = path.read_text(encoding="utf-8") + "# edited by hand\n"
    path.write_text(edited, encoding="utf-8")

    outcome = await service.undo(record.id)

    assert outcome.ok is False
    assert outcome.status == "undo_failed"
    assert outcome.reason == "file_changed"
    assert path.read_text(encoding="utf-8") == edited


async def test_rejecting_changes_nothing(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    service, proposals, path, _, _, _ = setup
    record = proposals.propose("junk", {"sender": "@shop.example.net"})
    assert record is not None

    outcome = await service.reject(record.id)

    assert outcome.status == "rejected"
    assert path.read_text(encoding="utf-8") == BASE


async def test_a_question_is_never_accepted_or_undone_as_a_change(
    conn: sqlite3.Connection,
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    service, _, path, _, _, _ = setup
    registry = make_registry(conn, FakeClock())
    question = registry.ask(message_id="m1", sender="a@x.example", subject="s", snippet="t")

    outcome = await service.accept(question.id)

    assert outcome.ok is False
    assert outcome.reason == "invalid_state"
    assert path.read_text(encoding="utf-8") == BASE


async def test_the_local_tool_proposes_and_never_writes(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    _, proposals, path, _, _, _ = setup
    handler = mail_rule_handlers(proposals)["mail_rule_propose"]

    answer = await handler({"list": "labels", "sender": "@esen.example", "label": "ESEN"})

    assert "accepts or rejects" in answer["text"]
    assert path.read_text(encoding="utf-8") == BASE


async def test_the_local_tool_refuses_a_label_for_a_list_that_is_not_labels(
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    _, proposals, _, _, _, _ = setup
    handler = mail_rule_handlers(proposals)["mail_rule_propose"]

    with pytest.raises(ValueError):
        await handler({"list": "junk", "sender": "@x.example", "label": "ESEN"})
    with pytest.raises(ValueError):
        await handler({"list": "labels", "sender": "@x.example"})


def test_a_proposal_record_keeps_its_change_in_the_store(
    conn: sqlite3.Connection,
    setup: tuple[ActionsService, RuleProposals, Path, Recorder, FakeClock, list[ActionChange]],
) -> None:
    _, proposals, _, _, _, _ = setup
    record: ActionRecord | None = proposals.propose(
        "informational_only", {"subject": "Weekly digest"}
    )

    assert record is not None
    assert "Weekly digest" in record.call_json
    assert record.inverse_json is None
