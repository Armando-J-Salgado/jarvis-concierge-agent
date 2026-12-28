"""Loads the YAML files of one profile (``config/<env>/``) into validated models.

A missing file means an empty, safe default (everything blocked, no sources). A file
that is not valid YAML or does not match its schema raises ``ConfigError`` with the
file path and the field (D-040). Files are read with ``yaml.safe_load`` only.
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ValidationError

from jarvis.config.schemas import (
    CalendarConfig,
    MailRules,
    NewsInterests,
    NotionSources,
    Releases,
    Sandbox,
    VoiceConfig,
)
from jarvis.settings import ConfigError

NOTION_SOURCES_FILE = "fuentes-notion.yaml"
MAIL_RULES_FILE = "reglas-correo.yaml"
CALENDAR_FILE = "calendario.yaml"
NEWS_INTERESTS_FILE = "intereses-noticias.yaml"
RELEASES_FILE = "liberaciones.yaml"
SANDBOX_FILE = "sandbox.yaml"
VOICE_FILE = "voz.yaml"
SANDBOX_LABEL_PREFIX = "jarvis-test"


@dataclass(frozen=True)
class ProfileConfig:
    """Everything the backend knows about one profile. ``sandbox`` exists only in staging."""

    notion_sources: NotionSources
    mail_rules: MailRules
    news_interests: NewsInterests
    releases: Releases
    sandbox: Sandbox | None
    calendar: CalendarConfig = field(default_factory=CalendarConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)


def _format_validation_error(path: Path, exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors():
        field = ".".join(str(part) for part in error["loc"]) or "(root)"
        message = str(error["msg"]).removeprefix("Value error, ")
        parts.append(f"field '{field}': {message}")
    return f"{path}: " + "; ".join(parts)


def _load_model[ModelT: BaseModel](config_dir: Path, file_name: str, model: type[ModelT]) -> ModelT:
    path = config_dir / file_name
    if not path.is_file():
        return model()

    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"{path}: could not read ({exc.strerror})") from exc

    try:
        raw: object = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML ({exc})") from exc

    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ConfigError(f"{path}: the file must be a mapping of keys to values")

    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(_format_validation_error(path, exc)) from exc


def _check_production_labels(config_dir: Path, rules: MailRules) -> None:
    """In production the own labels never use the staging sandbox prefix (plan phase 4, § 5)."""
    for index, rule in enumerate(rules.labels):
        if rule.label.strip().casefold().startswith(SANDBOX_LABEL_PREFIX):
            raise ConfigError(
                f"{config_dir / MAIL_RULES_FILE}: field 'labels.{index}.label': "
                "a production label cannot use the staging sandbox prefix"
            )


def load_mail_rules(config_dir: Path, env: Literal["staging", "production"]) -> MailRules:
    """The rules of reglas-correo.yaml alone, read again after an accepted change (D-087). The
    same checks as the profile load: the schema, and no sandbox label in production."""
    rules = _load_model(config_dir, MAIL_RULES_FILE, MailRules)
    if env == "production":
        _check_production_labels(config_dir, rules)
    return rules


def load_profile_config(config_dir: Path, env: Literal["staging", "production"]) -> ProfileConfig:
    """Load the profile in ``config_dir``. ``sandbox.yaml`` is read only for staging."""
    mail_rules = _load_model(config_dir, MAIL_RULES_FILE, MailRules)
    if env == "production":
        _check_production_labels(config_dir, mail_rules)
    return ProfileConfig(
        notion_sources=_load_model(config_dir, NOTION_SOURCES_FILE, NotionSources),
        mail_rules=mail_rules,
        news_interests=_load_model(config_dir, NEWS_INTERESTS_FILE, NewsInterests),
        releases=_load_model(config_dir, RELEASES_FILE, Releases),
        sandbox=(_load_model(config_dir, SANDBOX_FILE, Sandbox) if env == "staging" else None),
        calendar=_load_model(config_dir, CALENDAR_FILE, CalendarConfig),
        voice=_load_model(config_dir, VOICE_FILE, VoiceConfig),
    )
