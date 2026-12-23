"""Actions of an inbox cleanup batch (plan phase 4, § 7): the batch id is kept, and a batch is
undone in exact batches of at most 20 inverse calls (D-049, D-055, D-086). A stub brain runs the
calls through the real registry hook, as the brain does. Nothing here calls Gmail (D-012)."""

from pathlib import Path

import pytest
from support_actions import FakeClock, make_registry, open_store
from support_cleanup import UndoBrain
from support_mail import mail_message

from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import ActionsService
from jarvis.mail.passes import MailPasses
from jarvis.tools.model import Context, FilterContext, ToolCall

GMAIL = "mcp__claude_ai_Gmail__"
CHAT = FilterContext(Context.CHAT, "staging", None)


Setup = tuple[ActionsRegistry, MailPasses, ActionsService, UndoBrain]


@pytest.fixture
def setup(tmp_path: Path) -> Setup:
    conn = open_store(tmp_path / "jarvis.db")
    passes = MailPasses()
    registry = make_registry(conn, FakeClock(), passes=passes)
    brain = UndoBrain(registry)
    service = ActionsService(registry, brain, _no_publish, clock=FakeClock())
    return registry, passes, service, brain


async def _no_publish(_change: object) -> None:
    return None


def _trash(registry: ActionsRegistry, passes: MailPasses, message_id: str, batch_id: str) -> None:
    """A trash the batch wrote. The pass observed the message with INBOX, so the inverse exists."""
    mail_pass = passes.current()
    if mail_pass is None:
        mail_pass = passes.open([])
    if not mail_pass.is_observed(message_id):
        mail_pass.observe([mail_message(message_id, ("INBOX", "UNREAD"))])
    call = ToolCall(GMAIL + "trash_message", {"messageId": message_id})
    registry.record_executed(call, {}, CHAT, batch_id=batch_id)


def test_a_recorded_write_keeps_the_batch_of_its_run(setup: Setup) -> None:
    registry, passes, _service, _brain = setup
    _trash(registry, passes, "msg-a", "batch-1")

    records = registry.of_batch("batch-1")
    assert len(records) == 1
    assert records[0].batch_id == "batch-1"
    assert records[0].inverse_json is not None


async def test_undoing_a_batch_runs_its_inverses_once_and_marks_the_actions_undone(
    setup: Setup,
) -> None:
    registry, passes, service, brain = setup
    _trash(registry, passes, "msg-a", "batch-1")
    _trash(registry, passes, "msg-b", "batch-1")
    ids = [record.id for record in registry.of_batch("batch-1")]

    outcome = await service.undo_batch(ids)

    assert outcome.ok
    assert len(brain.requests) == 1
    assert brain.requests[0].undo
    names = [call.name for call in brain.requests[0].exact_calls]
    # Each trash has two inverses: untrash, then INBOX back (D-085).
    assert names.count(GMAIL + "untrash_message") == 2
    assert {record.status for record in registry.of_batch("batch-1")} == {"undone"}


async def test_a_long_batch_is_undone_in_exact_batches_of_at_most_twenty_calls(
    setup: Setup,
) -> None:
    registry, passes, service, brain = setup
    for number in range(12):  # 12 trashes = 24 inverse calls, so two exact batches
        _trash(registry, passes, f"msg-{number:02d}", "batch-2")
    ids = [record.id for record in registry.of_batch("batch-2")]

    outcome = await service.undo_batch(ids)

    assert outcome.ok
    assert len(brain.requests) == 2
    assert all(len(request.exact_calls) <= 20 for request in brain.requests)
    assert sum(len(request.exact_calls) for request in brain.requests) == 24


async def test_a_batch_without_an_inverse_is_not_undone(
    setup: Setup,
) -> None:
    registry, _passes, service, brain = setup
    # A trash whose message was not observed has no inverse: the batch is not undoable.
    registry.record_executed(
        ToolCall(GMAIL + "trash_message", {"messageId": "msg-x"}), {}, CHAT, batch_id="batch-3"
    )
    ids = [record.id for record in registry.of_batch("batch-3")]

    outcome = await service.undo_batch(ids)

    assert not outcome.ok
    assert outcome.reason == "not_undoable"
    assert brain.requests == []
