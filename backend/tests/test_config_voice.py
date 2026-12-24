"""voz.yaml: the voice settings of a profile, with defaults when the file is missing."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from jarvis.config.loader import load_profile_config
from jarvis.config.schemas import VoiceConfig
from jarvis.settings import ConfigError


def test_defaults_match_the_plan() -> None:
    config = VoiceConfig()

    assert config.voice == "am_liam"
    assert config.speed == 0.9
    assert config.lang == "en-us"
    assert config.stt_model == "small"
    assert config.stt_language == "en"


@pytest.mark.parametrize("speed", [0.4, 2.1])
def test_speed_outside_the_range_is_rejected(speed: float) -> None:
    with pytest.raises(ValidationError):
        VoiceConfig(speed=speed)


@pytest.mark.parametrize("speed", [0.5, 2.0])
def test_speed_at_the_limits_is_accepted(speed: float) -> None:
    assert VoiceConfig(speed=speed).speed == speed


def test_unknown_key_is_rejected() -> None:
    with pytest.raises(ValidationError):
        VoiceConfig.model_validate({"volume": 1})


def test_unknown_stt_model_is_rejected() -> None:
    with pytest.raises(ValidationError):
        VoiceConfig.model_validate({"stt_model": "large"})


def test_missing_file_gives_the_defaults(tmp_path: Path) -> None:
    profile = load_profile_config(tmp_path, "staging")

    assert profile.voice == VoiceConfig()


def test_the_file_is_read_by_the_profile_loader(tmp_path: Path) -> None:
    (tmp_path / "voz.yaml").write_text("speed: 1.25\nvoice: af_heart\n", encoding="utf-8")

    profile = load_profile_config(tmp_path, "production")

    assert profile.voice.speed == 1.25
    assert profile.voice.voice == "af_heart"
    assert profile.voice.lang == "en-us"


def test_invalid_file_names_the_file_and_the_field(tmp_path: Path) -> None:
    (tmp_path / "voz.yaml").write_text("speed: 3\n", encoding="utf-8")

    with pytest.raises(ConfigError, match=r"voz\.yaml.*speed"):
        load_profile_config(tmp_path, "staging")
