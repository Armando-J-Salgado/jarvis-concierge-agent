"""Settings added for the API: where the FakeBrain reads cassettes and the command queue size."""

import pytest

from jarvis.settings import REPO_ROOT, Settings


def test_cassette_dir_defaults_to_the_test_fixtures(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JARVIS_CASSETTE_DIR", raising=False)
    assert Settings().cassette_dir == REPO_ROOT / "backend/tests/fixtures/brain"


def test_cassette_dir_reads_its_environment_variable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pytest.TempPathFactory
) -> None:
    monkeypatch.setenv("JARVIS_CASSETTE_DIR", str(tmp_path))
    assert Settings().cassette_dir == tmp_path


def test_queue_max_defaults_to_twenty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("JARVIS_QUEUE_MAX", raising=False)
    assert Settings().queue_max == 20


def test_queue_max_reads_its_environment_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_QUEUE_MAX", "3")
    assert Settings().queue_max == 3
