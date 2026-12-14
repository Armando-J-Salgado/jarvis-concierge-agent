"""JSON-lines logging to ``data/logs/jarvis.log`` with size-based rotation.

Logs never carry content (D-050): no tool input, no connector responses, no text of
mails or pages. Tool events go through ``log_tool_event``, which only accepts the
allowed fields, and the formatter drops any other extra field a caller might attach.
"""

import json
import logging
from collections.abc import Sequence
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Literal

LOGGER_NAME = "jarvis"
LOG_FILE_NAME = "jarvis.log"
MAX_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 5

# Fields a log record may carry besides the base ones (ts, level, logger, message).
ALLOWED_FIELDS: tuple[str, ...] = (
    "event",
    "tool",
    "decision",
    "reason",
    "capability",
    "target_ids",
)

_handler: RotatingFileHandler | None = None


class JsonLinesFormatter(logging.Formatter):
    """One JSON object per line. Only allow-listed extra fields are written."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="seconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        for field in ALLOWED_FIELDS:
            if hasattr(record, field):
                entry[field] = getattr(record, field)
        # Tracebacks are deliberately not written: exception text can contain content.
        return json.dumps(entry, ensure_ascii=False, default=str)


def setup_logging(data_dir: Path) -> Path:
    """Send the ``jarvis`` logger to ``<data_dir>/logs/jarvis.log``. Safe to call twice."""
    global _handler

    shutdown_logging()
    log_dir = data_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / LOG_FILE_NAME

    handler = RotatingFileHandler(
        log_file, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8"
    )
    handler.setFormatter(JsonLinesFormatter())

    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.INFO)
    logger.addHandler(handler)
    _handler = handler
    return log_file


def shutdown_logging() -> None:
    """Detach and close the file handler installed by ``setup_logging``."""
    global _handler

    if _handler is None:
        return
    logging.getLogger(LOGGER_NAME).removeHandler(_handler)
    _handler.close()
    _handler = None


def log_tool_event(
    logger: logging.Logger,
    *,
    tool: str,
    decision: Literal["allow", "deny"],
    reason: str,
    capability: str,
    target_ids: Sequence[str],
) -> None:
    """Record one tool decision. Takes identifiers and the decision only, never content."""
    logger.info(
        "tool decision",
        extra={
            "event": "tool",
            "tool": tool,
            "decision": decision,
            "reason": reason,
            "capability": capability,
            "target_ids": list(target_ids),
        },
    )
