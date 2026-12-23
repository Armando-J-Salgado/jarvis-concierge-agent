import re
import shutil
from pathlib import Path
from typing import Literal

import pytest
import yaml

from jarvis.config.loader import load_profile_config
from jarvis.settings import REPO_ROOT

EXAMPLES_DIR = REPO_ROOT / "config" / "examples"
EXAMPLE_FILES = (
    "calendario.yaml",
    "fuentes-notion.yaml",
    "reglas-correo.yaml",
    "intereses-noticias.yaml",
    "liberaciones.yaml",
    "sandbox.yaml",
    "voz.yaml",
)


def test_one_example_per_profile_file_exists() -> None:
    for name in EXAMPLE_FILES:
        assert (EXAMPLES_DIR / name).is_file(), name


@pytest.mark.parametrize("env", ["staging", "production"])
def test_examples_validate_against_the_schemas(
    tmp_path: Path, env: Literal["staging", "production"]
) -> None:
    profile = tmp_path / env
    profile.mkdir()
    for name in EXAMPLE_FILES:
        shutil.copy(EXAMPLES_DIR / name, profile / name)

    config = load_profile_config(profile, env)

    assert config.releases.capabilities.calendar.released is False
    assert config.news_interests.topics[0].max_headlines == 4


def test_examples_do_not_release_any_capability() -> None:
    data = yaml.safe_load((EXAMPLES_DIR / "liberaciones.yaml").read_text(encoding="utf-8"))

    for capability in data["capabilities"].values():
        assert capability["released"] is False


def test_examples_contain_no_personal_paths_or_secrets() -> None:
    personal = re.compile(r"[A-Za-z]:\\|/Users/|\\Users\\|sk-ant-|ANTHROPIC_API_KEY")

    for name in EXAMPLE_FILES:
        text = (EXAMPLES_DIR / name).read_text(encoding="utf-8")
        assert personal.search(text) is None, name


def test_news_example_shows_the_optional_query() -> None:
    data = yaml.safe_load((EXAMPLES_DIR / "intereses-noticias.yaml").read_text(encoding="utf-8"))

    assert any("query" in topic for topic in data["topics"])
