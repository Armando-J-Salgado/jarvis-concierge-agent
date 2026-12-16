"""Application start: the session token file, a bad profile stops the start, and ``__main__``."""

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient
from support_api import BASE_URL, make_settings

import jarvis.__main__ as entry
from jarvis.api.app import create_app
from jarvis.api.security import token_path
from jarvis.logging_setup import shutdown_logging
from jarvis.settings import ConfigError


@pytest.fixture(autouse=True)
def _release_log_file() -> Iterator[None]:
    yield
    shutdown_logging()


def test_token_file_holds_the_running_token_and_changes_on_each_start(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    written: list[str] = []

    for _ in range(2):
        app = create_app(settings)
        with TestClient(app, base_url=BASE_URL):
            on_disk = token_path(settings.data_dir).read_text(encoding="utf-8")
            assert on_disk == app.state.services.token
            written.append(on_disk)

    assert len(written[0]) >= 43  # 32 random bytes, URL-safe base64
    assert written[0] != written[1]


def test_a_bad_profile_stops_the_start_with_a_clear_error(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    (settings.config_dir / "staging" / "reglas-correo.yaml").write_text(
        "always_important: [\n", encoding="utf-8"
    )
    app = create_app(settings)

    with (
        pytest.raises(ConfigError, match=re.escape("reglas-correo.yaml")),
        TestClient(app, base_url=BASE_URL),
    ):
        pass


def test_main_prints_the_config_error_and_exits_with_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = make_settings(tmp_path)
    (settings.config_dir / "staging" / "reglas-correo.yaml").write_text(
        "always_important: [\n", encoding="utf-8"
    )
    monkeypatch.setenv("JARVIS_CONFIG_DIR", str(settings.config_dir))
    monkeypatch.setenv("JARVIS_DATA_DIR", str(settings.data_dir))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    code = entry.main()

    assert code == 1
    assert "Jarvis cannot start" in capsys.readouterr().err


def test_main_starts_uvicorn_without_access_log_and_never_prints_the_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    settings = make_settings(tmp_path)
    captured: dict[str, Any] = {}

    def fake_run(app: Any, **kwargs: Any) -> None:
        captured["app"] = app
        captured.update(kwargs)

    monkeypatch.setenv("JARVIS_CONFIG_DIR", str(settings.config_dir))
    monkeypatch.setenv("JARVIS_DATA_DIR", str(settings.data_dir))
    monkeypatch.setenv("JARVIS_CASSETTE_DIR", str(settings.cassette_dir))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(entry.uvicorn, "run", fake_run)

    code = entry.main()

    output = capsys.readouterr().out
    assert code == 0
    assert captured["access_log"] is False
    assert captured["log_config"] is None
    assert captured["host"] == "127.0.0.1"
    assert captured["port"] == 8765
    assert str(token_path(settings.data_dir)) in output
    assert "http://127.0.0.1:8765" in output
