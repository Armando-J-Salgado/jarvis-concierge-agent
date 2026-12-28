from pathlib import Path

import pytest
from pydantic import ValidationError

from jarvis.settings import REPO_ROOT, ConfigError, Settings, load_settings

ENV_VARS = (
    "JARVIS_ENV",
    "JARVIS_BRAIN",
    "JARVIS_HOST",
    "JARVIS_PORT",
    "JARVIS_DATA_DIR",
    "JARVIS_CONFIG_DIR",
    "JARVIS_SESSION_IDLE_MINUTES",
    "ANTHROPIC_API_KEY",
    "CLAUDE_CONFIG_DIR",
    "JARVIS_VOICE",
    "JARVIS_MODELS_DIR",
)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    for name in ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    # Fake home so the real .claude-personal is never touched.
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    return tmp_path


def test_defaults_are_the_documented_ones() -> None:
    settings = Settings()

    assert settings.env == "staging"
    assert settings.brain == "fake"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8765
    assert settings.session_idle_minutes == 30
    assert settings.data_dir == REPO_ROOT / "data"
    assert settings.config_dir == REPO_ROOT / "config"
    assert settings.frontend_dist == REPO_ROOT / "frontend" / "dist"


def test_default_paths_do_not_depend_on_cwd(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)

    settings = Settings()

    assert settings.data_dir == REPO_ROOT / "data"
    assert settings.config_dir == REPO_ROOT / "config"


def test_values_come_from_jarvis_prefixed_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_ENV", "production")
    monkeypatch.setenv("JARVIS_BRAIN", "sdk")
    monkeypatch.setenv("JARVIS_HOST", "localhost")
    monkeypatch.setenv("JARVIS_PORT", "9000")
    monkeypatch.setenv("JARVIS_SESSION_IDLE_MINUTES", "10")

    settings = Settings()

    assert settings.env == "production"
    assert settings.brain == "sdk"
    assert settings.host == "localhost"
    assert settings.port == 9000
    assert settings.session_idle_minutes == 10


@pytest.mark.parametrize("host", ["10.0.0.1", "192.168.1.10", "example.com", "::1"])
def test_non_local_host_is_rejected(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    monkeypatch.setenv("JARVIS_HOST", host)

    with pytest.raises(ValidationError):
        Settings()


def test_load_settings_wraps_bad_host_in_config_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_HOST", "203.0.113.5")

    with pytest.raises(ConfigError, match="host"):
        load_settings()


def test_load_settings_aborts_when_api_key_is_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test-not-real")

    with pytest.raises(ConfigError, match="ANTHROPIC_API_KEY"):
        load_settings()


def test_load_settings_with_fake_brain_needs_no_claude_profile() -> None:
    settings = load_settings()

    assert settings.brain == "fake"


def test_sdk_brain_requires_personal_profile_dir(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_BRAIN", "sdk")

    with pytest.raises(ConfigError, match=r"\.claude-personal"):
        load_settings()


def test_sdk_brain_accepts_existing_personal_profile(
    monkeypatch: pytest.MonkeyPatch, clean_env: Path
) -> None:
    (clean_env / "home" / ".claude-personal").mkdir()
    monkeypatch.setenv("JARVIS_BRAIN", "sdk")

    assert load_settings().brain == "sdk"


def test_sdk_brain_accepts_claude_config_dir_pointing_to_existing_dir(
    monkeypatch: pytest.MonkeyPatch, clean_env: Path
) -> None:
    profile = clean_env / "elsewhere"
    profile.mkdir()
    monkeypatch.setenv("JARVIS_BRAIN", "sdk")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(profile))

    assert load_settings().brain == "sdk"


def test_sdk_brain_rejects_missing_claude_config_dir(
    monkeypatch: pytest.MonkeyPatch, clean_env: Path
) -> None:
    (clean_env / "home" / ".claude-personal").mkdir()
    monkeypatch.setenv("JARVIS_BRAIN", "sdk")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(clean_env / "missing"))

    with pytest.raises(ConfigError, match=r"CLAUDE_CONFIG_DIR|claude"):
        load_settings()


def test_voice_defaults_to_real_and_models_under_the_repo() -> None:
    settings = Settings()

    assert settings.voice == "real"
    assert settings.models_dir == REPO_ROOT / "models"


def test_voice_and_models_dir_come_from_the_environment(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("JARVIS_VOICE", "fake")
    monkeypatch.setenv("JARVIS_MODELS_DIR", str(tmp_path))

    settings = Settings()

    assert settings.voice == "fake"
    assert settings.models_dir == tmp_path


def test_an_unknown_voice_mode_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_VOICE", "cloud")

    with pytest.raises(ValidationError):
        Settings()
