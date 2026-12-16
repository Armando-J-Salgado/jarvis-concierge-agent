"""Failure logs keep the exception name in ``reason``, the only extra the formatter writes (D-050).

The formatter drops any extra it does not allow-list, so a name passed as ``error`` would vanish.
The test reads the line the formatter would write to ``jarvis.log`` and checks the name is there
and the exception text is not.
"""

import json
import logging
from pathlib import Path

import pytest
from support_actions import FakeClock, ScriptedBrain, make_registry, make_service, open_store

from jarvis.actions.registry import canonical_call_json
from jarvis.actions.service import ActionsService
from jarvis.logging_setup import JsonLinesFormatter
from jarvis.store.repositories import ActionsRepository
from jarvis.tools.model import ToolCall
from jarvis.tools.names import CALENDAR_DELETE_EVENT

SECRET_TEXT = "SECRET-exception-text-9d2e"


def _formatted(records: list[logging.LogRecord]) -> list[dict[str, object]]:
    return [json.loads(JsonLinesFormatter().format(record)) for record in records]


async def test_failed_exact_run_logs_the_exception_name_and_no_content(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    conn = open_store(tmp_path / "jarvis.db")
    registry = make_registry(conn, FakeClock())
    repo = ActionsRepository(conn)
    call = ToolCall(name=CALENDAR_DELETE_EVENT, input={"calendarId": "c", "eventId": "e"})
    done = repo.add(
        action_type="executed",
        capability="calendar",
        description="Created a calendar event",
        call_json=canonical_call_json(call),
        inverse_json=canonical_call_json(call),
        status="done",
    )
    service = make_service(registry, ScriptedBrain(raises=True), FakeClock(), [])

    caplog.set_level(logging.ERROR, logger="jarvis.actions")
    outcome = await service.undo(done.id)

    assert outcome.reason == "brain_error"
    failures = [r for r in caplog.records if r.getMessage().startswith("action operation failed")]
    assert failures, "the service must log the failed exact run"
    lines = _formatted(failures)
    assert lines[0]["reason"] == "RuntimeError"
    assert lines[0]["event"] == "action"
    assert "error" not in lines[0]
    assert SECRET_TEXT not in json.dumps(lines)
    assert SECRET_TEXT not in " ".join(r.getMessage() for r in failures)


async def test_a_refused_publish_logs_the_exception_name(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    conn = open_store(tmp_path / "jarvis.db")
    registry = make_registry(conn, FakeClock())
    proposal = registry.propose(
        ToolCall(name=CALENDAR_DELETE_EVENT, input={"calendarId": "c", "eventId": "e"}),
        "Deleted a calendar event",
    )

    def broken(_change: object) -> None:
        raise KeyError(SECRET_TEXT)

    service = ActionsService(registry, ScriptedBrain(), broken, clock=FakeClock())

    caplog.set_level(logging.ERROR, logger="jarvis.actions")
    await service.reject(proposal.id)

    lines = _formatted([r for r in caplog.records if r.levelno >= logging.ERROR])
    assert [line["reason"] for line in lines] == ["KeyError"]
    assert SECRET_TEXT not in json.dumps(lines)
