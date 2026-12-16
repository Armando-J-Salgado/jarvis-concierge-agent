import json
import logging
from collections.abc import Iterator
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import pytest

from jarvis.logging_setup import (
    LOGGER_NAME,
    MAX_BYTES,
    log_tool_event,
    setup_logging,
    shutdown_logging,
)


@pytest.fixture(autouse=True)
def _reset_logging() -> Iterator[None]:
    yield
    shutdown_logging()


def _read_lines(path: Path) -> list[dict[str, object]]:
    text = path.read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_setup_creates_log_file_under_data_logs(tmp_path: Path) -> None:
    log_file = setup_logging(tmp_path)

    logging.getLogger(LOGGER_NAME).info("server started")

    assert log_file == tmp_path / "logs" / "jarvis.log"
    lines = _read_lines(log_file)
    assert lines[-1]["message"] == "server started"
    assert lines[-1]["level"] == "INFO"


def test_log_file_uses_size_based_rotation(tmp_path: Path) -> None:
    setup_logging(tmp_path)

    handlers = [
        h for h in logging.getLogger(LOGGER_NAME).handlers if isinstance(h, RotatingFileHandler)
    ]

    assert len(handlers) == 1
    assert handlers[0].maxBytes == MAX_BYTES
    assert handlers[0].backupCount >= 1


def test_setup_twice_does_not_duplicate_lines(tmp_path: Path) -> None:
    setup_logging(tmp_path)
    setup_logging(tmp_path)

    logging.getLogger(LOGGER_NAME).info("once")

    assert [line["message"] for line in _read_lines(tmp_path / "logs" / "jarvis.log")] == ["once"]


def test_tool_event_writes_only_allowed_fields(tmp_path: Path) -> None:
    setup_logging(tmp_path)
    logger = logging.getLogger(LOGGER_NAME + ".tools")

    log_tool_event(
        logger,
        tool="mcp__claude_ai_Gmail__send_message",
        decision="deny",
        reason="global prohibition",
        capability="mail",
        target_ids=["msg-1", "msg-2"],
    )

    entry = _read_lines(tmp_path / "logs" / "jarvis.log")[-1]
    assert entry["event"] == "tool"
    assert entry["tool"] == "mcp__claude_ai_Gmail__send_message"
    assert entry["decision"] == "deny"
    assert entry["reason"] == "global prohibition"
    assert entry["capability"] == "mail"
    assert entry["target_ids"] == ["msg-1", "msg-2"]
    assert set(entry) == {
        "ts",
        "level",
        "logger",
        "message",
        "event",
        "tool",
        "decision",
        "reason",
        "capability",
        "target_ids",
    }


def test_tool_event_has_no_parameter_for_content(tmp_path: Path) -> None:
    setup_logging(tmp_path)
    logger = logging.getLogger(LOGGER_NAME + ".tools")

    kwargs: dict[str, Any] = {
        "tool": "x",
        "decision": "allow",
        "reason": "r",
        "capability": "calendar",
        "target_ids": [],
        "tool_input": {"body": "private"},
    }

    with pytest.raises(TypeError):
        log_tool_event(logger, **kwargs)


def test_unlisted_extra_fields_are_dropped(tmp_path: Path) -> None:
    setup_logging(tmp_path)

    logging.getLogger(LOGGER_NAME).info(
        "tool call",
        extra={"tool_input": {"body": "private mail"}, "tool_response": "contents"},
    )

    entry = _read_lines(tmp_path / "logs" / "jarvis.log")[-1]
    assert "tool_input" not in entry
    assert "tool_response" not in entry
    assert "private mail" not in (tmp_path / "logs" / "jarvis.log").read_text(encoding="utf-8")


def test_exceptions_are_not_written_with_their_text(tmp_path: Path) -> None:
    setup_logging(tmp_path)
    logger = logging.getLogger(LOGGER_NAME)

    try:
        raise ValueError("secret page content")
    except ValueError:
        logger.exception("operation failed")

    text = (tmp_path / "logs" / "jarvis.log").read_text(encoding="utf-8")
    assert "operation failed" in text
    assert "secret page content" not in text
