"""Runtime settings for the Jarvis backend, read from ``JARVIS_*`` environment variables.

Also holds ``ConfigError``, the error raised for any configuration problem that
must stop the server from starting (D-044, D-040, D-046).
"""

import os
from pathlib import Path
from typing import Literal

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/src/jarvis/settings.py -> repository root. Never resolved from the cwd.
REPO_ROOT = Path(__file__).resolve().parents[3]

LOCAL_HOSTS = ("127.0.0.1", "localhost")
PERSONAL_PROFILE_DIRNAME = ".claude-personal"


class ConfigError(Exception):
    """A configuration problem that prevents Jarvis from starting."""


class Settings(BaseSettings):
    """Process settings. Every field maps to ``JARVIS_<FIELD>``."""

    model_config = SettingsConfigDict(env_prefix="JARVIS_", frozen=True)

    env: Literal["staging", "production"] = "staging"
    brain: Literal["fake", "sdk"] = "fake"
    host: str = "127.0.0.1"
    port: int = 8765
    data_dir: Path = REPO_ROOT / "data"
    config_dir: Path = REPO_ROOT / "config"
    session_idle_minutes: int = 30
    cassette_dir: Path = REPO_ROOT / "backend/tests/fixtures/brain"
    frontend_dist: Path = REPO_ROOT / "frontend/dist"
    queue_max: int = 20
    # The voice engines: "real" loads the models in models_dir (D-025); "fake" uses the test
    # engines. Tests and the e2e run with "fake" (plan phase 6, feature 1).
    voice: Literal["fake", "real"] = "real"
    models_dir: Path = REPO_ROOT / "models"

    @field_validator("host")
    @classmethod
    def _only_local_host(cls, value: str) -> str:
        if value not in LOCAL_HOSTS:
            raise ValueError("the server may only listen on 127.0.0.1 or localhost (D-046)")
        return value


def personal_profile_dir() -> Path:
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return Path(override)
    return Path.home() / PERSONAL_PROFILE_DIRNAME


def load_settings() -> Settings:
    """Load and check the settings. Raises ``ConfigError`` if the server must not start."""
    if "ANTHROPIC_API_KEY" in os.environ:
        raise ConfigError(
            "ANTHROPIC_API_KEY is set in the environment. Jarvis uses the personal "
            "subscription; unset the variable to start."
        )

    try:
        settings = Settings()
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        raise ConfigError(f"invalid setting '{field}': {first['msg']}") from exc

    if settings.brain == "sdk":
        profile = personal_profile_dir()
        if not profile.is_dir():
            raise ConfigError(
                f"the personal Claude config folder does not exist: {profile}. "
                f"Create {PERSONAL_PROFILE_DIRNAME} or set CLAUDE_CONFIG_DIR."
            )

    return settings
