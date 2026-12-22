"""tools/qa-analysis/ws_client.py: token reading, one line per event, and exit codes (D-050).

The script lives outside the backend, so the tests load it by path. Only the pure helpers and
the two exit paths that do not need a running server are tested here; the full flow runs by hand
against the server (see tools/qa-analysis/README.md).
"""

import importlib.util
import socket
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "tools" / "qa-analysis" / "ws_client.py"
SESSION_VALUE = "SESSION_VALUE-VALUE-for-tests-7c1e"
PRIVATE_TEXT = "PRIVATE-order-text-42"


def _load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("ws_client", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ws_client = _load_script()


def _event(kind: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"v": 1, "type": kind, "command_id": "c1", "ts": "t", "payload": payload or {}}


# ---- token ---------------------------------------------------------------------


def test_read_token_is_none_when_the_file_is_missing(tmp_path: Path) -> None:
    assert ws_client.read_token(tmp_path / "session.token") is None


def test_read_token_strips_the_line_break(tmp_path: Path) -> None:
    path = tmp_path / "session.token"
    path.write_text(f"{SESSION_VALUE}\n", encoding="utf-8")

    assert ws_client.read_token(path) == SESSION_VALUE


def test_read_token_is_none_for_an_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "session.token"
    path.write_text("  \n", encoding="utf-8")

    assert ws_client.read_token(path) is None


def test_default_token_file_is_under_the_repository_data_folder() -> None:
    assert ws_client.TOKEN_FILE == ws_client.REPO_ROOT / "data" / "session.token"
    assert (ws_client.REPO_ROOT / "backend" / "pyproject.toml").is_file()


# ---- one line per event -----------------------------------------------------------


def test_status_line_shows_the_state_and_the_position_when_queued() -> None:
    queued = _event("status", {"state": "queued", "position": 2})
    idle = _event("status", {"state": "idle", "position": None})

    assert ws_client.format_event(queued, show_text=False) == "status queued (position 2)"
    assert ws_client.format_event(idle, show_text=False) == "status idle"


def test_text_line_shows_only_the_length_unless_asked(
    capsys: pytest.CaptureFixture[str],
) -> None:
    message = _event("text", {"delta": "Hola mundo"})

    hidden = ws_client.format_event(message, show_text=False)
    shown = ws_client.format_event(message, show_text=True)

    assert hidden == "text: 10 characters"
    assert "Hola" not in hidden
    assert shown == "text: Hola mundo"


def test_text_line_with_show_text_keeps_one_line() -> None:
    message = _event("text", {"delta": "primera\nsegunda"})

    assert ws_client.format_event(message, show_text=True) == "text: primera\\nsegunda"


def test_tool_line_has_name_verdict_rule_and_reason() -> None:
    message = _event(
        "tool",
        {
            "name": "mcp__claude_ai_Gmail__send_message",
            "allowed": False,
            "reason": "prohibited",
            "rule": "global_prohibition",
        },
    )

    assert ws_client.format_event(message, show_text=True) == (
        "tool mcp__claude_ai_Gmail__send_message allowed=False "
        "rule=global_prohibition reason=prohibited"
    )


def test_quota_line_shows_the_percentages_and_n_a_when_unknown() -> None:
    message = _event("quota", {"five_hour_pct": 16.0, "seven_day_pct": None})

    assert ws_client.format_event(message, show_text=False) == "quota: 5h 16.0%  7d n/a"


def test_action_line_shows_identifiers_and_the_fixed_description() -> None:
    message = _event(
        "action",
        {
            "action_id": 3,
            "action_type": "executed",
            "status": "undone",
            "capability": "calendar",
            "description": "Deleted a calendar event",
            "reason": None,
        },
    )

    line = ws_client.format_event(message, show_text=False)

    assert line == "action 3 undone (executed): Deleted a calendar event"


def test_error_and_done_lines() -> None:
    error = _event("error", {"kind": "action_rejected", "message": "action not undone: not_found"})

    assert ws_client.format_event(error, show_text=False) == (
        "error action_rejected: action not undone: not_found"
    )
    assert ws_client.format_event(_event("done", {"session_id": None}), show_text=False) == "done"


# ---- exit codes without a server -------------------------------------------------


def test_missing_token_exits_with_2_without_touching_the_network(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = ws_client.main(["hola"], token_file=tmp_path / "session.token")

    assert code == 2
    assert "no session token" in capsys.readouterr().out


def test_a_server_that_is_not_running_exits_with_2_and_never_prints_the_token(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    token_file = tmp_path / "session.token"
    token_file.write_text(SESSION_VALUE, encoding="utf-8")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    code = ws_client.main([PRIVATE_TEXT, "--port", str(port)], token_file=token_file)

    out = capsys.readouterr().out
    assert code == 2
    assert "does not answer" in out
    assert SESSION_VALUE not in out
    assert PRIVATE_TEXT not in out


# ---- --data-dir: the folder that holds session.token (F-03) -------------------------


def test_data_dir_option_reads_the_token_from_that_folder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "session.token").write_text(SESSION_VALUE, encoding="utf-8")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    code = ws_client.main(
        [PRIVATE_TEXT, "--port", str(port), "--data-dir", str(tmp_path)],
        token_file=tmp_path / "unused" / "session.token",
    )

    out = capsys.readouterr().out
    assert code == 2
    assert "does not answer" in out
    assert SESSION_VALUE not in out


def test_data_dir_option_without_a_token_says_there_is_no_session(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = ws_client.main(["hola", "--data-dir", str(tmp_path)])

    assert code == 2
    assert "no session token" in capsys.readouterr().out


def test_default_data_dir_is_the_repository_data_folder() -> None:
    assert ws_client.DATA_DIR == ws_client.REPO_ROOT / "data"
    assert ws_client.TOKEN_FILE == ws_client.DATA_DIR / "session.token"
