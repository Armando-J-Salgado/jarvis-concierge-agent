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

    @field_validator("host")
    @classmethod
    def _only_local_host(cls, value: str) -> str:
        if value not in LOCAL_HOSTS:
            raise ValueError("solo se permite escuchar en 127.0.0.1 o localhost (D-046)")
        return value


def _personal_profile_dir() -> Path:
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return Path(override)
    return Path.home() / PERSONAL_PROFILE_DIRNAME


def load_settings() -> Settings:
    """Load and check the settings. Raises ``ConfigError`` if the server must not start."""
    if "ANTHROPIC_API_KEY" in os.environ:
        raise ConfigError(
            "ANTHROPIC_API_KEY está definida en el entorno. Jarvis usa la suscripción de la "
            "cuenta personal; quita la variable para arrancar."
        )

    try:
        settings = Settings()
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first["loc"])
        raise ConfigError(f"configuración inválida en '{field}': {first['msg']}") from exc

    if settings.brain == "sdk":
        profile = _personal_profile_dir()
        if not profile.is_dir():
            raise ConfigError(
                f"no existe la carpeta de la cuenta personal de Claude: {profile}. "
                f"Crea {PERSONAL_PROFILE_DIRNAME} o ajusta CLAUDE_CONFIG_DIR."
            )

    return settings
