"""Local API security helpers (D-046): token generation, file, comparison and the Origin guard."""

import logging
from pathlib import Path

import pytest

from jarvis.api.security import (
    SESSION_FILE_NAME,
    RedactTokenFilter,
    allowed_origins,
    generate_token,
    token_matches,
    token_path,
    write_token_file,
)


def test_token_has_at_least_32_bytes_of_entropy() -> None:
    token = generate_token()

    assert len(token) >= 43  # 32 random bytes in URL-safe base64, without padding
    assert len(token.encode("utf-8")) >= 32


def test_each_start_gets_a_different_token() -> None:
    assert generate_token() != generate_token()


def test_token_file_is_written_and_replaced_atomically(tmp_path: Path) -> None:
    path = token_path(tmp_path)

    write_token_file(path, "first-token")
    write_token_file(path, "second-token")

    assert path.name == SESSION_FILE_NAME
    assert path.read_text(encoding="utf-8") == "second-token"
    assert sorted(entry.name for entry in tmp_path.iterdir()) == [SESSION_FILE_NAME]


def test_token_file_creates_its_folder(tmp_path: Path) -> None:
    path = token_path(tmp_path / "data")

    write_token_file(path, "token")

    assert path.read_text(encoding="utf-8") == "token"


def test_matching_token_is_accepted() -> None:
    assert token_matches("abc", "abc") is True


@pytest.mark.parametrize("provided", [None, "", "abd", "abc ", "ABC"])
def test_missing_or_different_token_is_refused(provided: str | None) -> None:
    assert token_matches(provided, "abc") is False


def test_allowed_origins_use_the_real_port_and_the_dev_server() -> None:
    assert allowed_origins(8765) == (
        "http://127.0.0.1:8765",
        "http://localhost:8765",
        "http://localhost:5173",
    )


def test_redacting_filter_blanks_the_token_in_a_uvicorn_line() -> None:
    record = logging.LogRecord(
        name="uvicorn.error",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "WebSocket %s" [accepted]',
        args=("127.0.0.1:55882", "/ws?token=SECRET-VALUE-123&x=1"),
        exc_info=None,
    )

    assert RedactTokenFilter().filter(record) is True

    assert record.getMessage() == ('127.0.0.1:55882 - "WebSocket /ws?token=***&x=1" [accepted]')
    assert "SECRET-VALUE-123" not in record.getMessage()


def test_redacting_filter_leaves_lines_without_a_token_alone() -> None:
    record = logging.LogRecord(
        name="uvicorn.error",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="Uvicorn running on %s",
        args=("http://127.0.0.1:8765",),
        exc_info=None,
    )

    RedactTokenFilter().filter(record)

    assert record.getMessage() == "Uvicorn running on http://127.0.0.1:8765"


def test_redacting_filter_blanks_a_ticket_in_a_uvicorn_line() -> None:
    record = logging.LogRecord(
        name="uvicorn.error",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s" [%s]',
        args=("127.0.0.1:55882", "WebSocket /ws?ticket=TICKET-VALUE-123&x=1", "accepted"),
        exc_info=None,
    )

    RedactTokenFilter().filter(record)

    assert "TICKET-VALUE-123" not in record.getMessage()
    assert "ticket=***&x=1" in record.getMessage()
