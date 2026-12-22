from pathlib import Path

import pytest

from jarvis.config.loader import ProfileConfig, load_profile_config
from jarvis.settings import ConfigError

VALID_FILES: dict[str, str] = {
    "fuentes-notion.yaml": """
root_page_id: 1a2b3c4d5e6f47a8b9c0d1e2f3a4b5c6
projects:
  database_id: 2b3c4d5e6f47a8b9c0d1e2f3a4b5c6d7
  data_source_id: 3c4d5e6f-47a8-b9c0-d1e2-f3a4b5c6d7e8
  open_view_url: "https://app.notion.com/p/2b3c4d5e6f47a8b9c0d1e2f3a4b5c6d7?v=6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f"
  status_map:
    pending: ["Planned"]
    in_progress: ["Active"]
    finished: ["Finished"]
todos:
  database_id: 4d5e6f47a8b9c0d1e2f3a4b5c6d7e8f9
  data_source_id: 5e6f47a8-b9c0-d1e2-f3a4-b5c6d7e8f9a0
  open_view_url: "https://app.notion.com/p/4d5e6f47a8b9c0d1e2f3a4b5c6d7e8f9?v=7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a"
  project_property: "Project"
  status_map:
    pending: ["Pending"]
    in_progress: ["In progress"]
    finished: ["Finished"]
  dates:
    start_estimated: "Start (estimated)"
    start_actual: "Start (actual)"
    end_estimated: "End (estimated)"
    end_actual: "End (actual)"
""",
    "reglas-correo.yaml": """
junk:
  - pattern: unsubscribe
""",
    "intereses-noticias.yaml": """
topics:
  - name: AI
    max_headlines: 3
""",
    "liberaciones.yaml": """
capabilities:
  calendar:
    released: false
""",
    "sandbox.yaml": """
notion_root: page-root-id
""",
}


def _write_profile(config_dir: Path, env: str, files: dict[str, str]) -> Path:
    profile = config_dir / env
    profile.mkdir(parents=True)
    for name, body in files.items():
        (profile / name).write_text(body, encoding="utf-8")
    return profile


def test_valid_profile_loads_all_five_files(tmp_path: Path) -> None:
    _write_profile(tmp_path, "staging", VALID_FILES)

    config = load_profile_config(tmp_path / "staging", "staging")

    assert isinstance(config, ProfileConfig)
    assert config.notion_sources.todos is not None
    assert config.notion_sources.todos.project_property == "Project"
    assert config.mail_rules.junk[0].pattern == "unsubscribe"
    assert config.news_interests.topics[0].max_headlines == 3
    assert config.releases.capabilities.calendar.released is False
    assert config.sandbox is not None
    assert config.sandbox.notion_root == "page-root-id"


def test_sandbox_is_none_in_production(tmp_path: Path) -> None:
    _write_profile(tmp_path, "production", VALID_FILES)

    config = load_profile_config(tmp_path / "production", "production")

    assert config.sandbox is None


def test_production_does_not_validate_sandbox_file(tmp_path: Path) -> None:
    files = {**VALID_FILES, "sandbox.yaml": "owner: me\n"}
    _write_profile(tmp_path, "production", files)

    assert load_profile_config(tmp_path / "production", "production").sandbox is None


def test_missing_files_give_empty_defaults(tmp_path: Path) -> None:
    profile = tmp_path / "staging"
    profile.mkdir()

    config = load_profile_config(profile, "staging")

    assert config.notion_sources.todos is None
    assert config.notion_sources.projects is None
    assert config.mail_rules.junk == ()
    assert config.news_interests.topics == ()
    assert config.releases.capabilities.todos_notion.released is False
    assert config.sandbox is not None
    assert config.sandbox.gmail_label == "jarvis-test"


def test_missing_profile_directory_is_all_defaults(tmp_path: Path) -> None:
    config = load_profile_config(tmp_path / "does-not-exist", "production")

    assert config.notion_sources.todos is None
    assert config.sandbox is None


def test_empty_yaml_file_is_treated_as_defaults(tmp_path: Path) -> None:
    _write_profile(tmp_path, "staging", {"reglas-correo.yaml": ""})

    config = load_profile_config(tmp_path / "staging", "staging")

    assert config.mail_rules.junk == ()


@pytest.mark.parametrize(
    ("file_name", "body", "field"),
    [
        ("fuentes-notion.yaml", "databases: [\n", "fuentes-notion.yaml"),
        ("reglas-correo.yaml", "- just\n- a list\n", "reglas-correo.yaml"),
    ],
)
def test_invalid_yaml_or_not_a_mapping_raises_with_path(
    tmp_path: Path, file_name: str, body: str, field: str
) -> None:
    _write_profile(tmp_path, "staging", {file_name: body})

    with pytest.raises(ConfigError, match=file_name):
        load_profile_config(tmp_path / "staging", "staging")


def test_schema_error_names_file_and_field(tmp_path: Path) -> None:
    bad_notion = VALID_FILES["fuentes-notion.yaml"].replace(
        'project_property: "Project"', 'project_property: "Project"\n  colour: red'
    )
    _write_profile(tmp_path, "staging", {"fuentes-notion.yaml": bad_notion})

    with pytest.raises(ConfigError) as info:
        load_profile_config(tmp_path / "staging", "staging")

    message = str(info.value)
    assert "fuentes-notion.yaml" in message
    assert "colour" in message
    assert "todos" in message


def test_notion_sources_error_names_the_missing_todos_field(tmp_path: Path) -> None:
    bad_notion = VALID_FILES["fuentes-notion.yaml"].replace(
        "  dates:\n    start_estimated", "  dates_missing:\n    start_estimated"
    )
    _write_profile(tmp_path, "staging", {"fuentes-notion.yaml": bad_notion})

    with pytest.raises(ConfigError) as info:
        load_profile_config(tmp_path / "staging", "staging")

    assert "todos.dates" in str(info.value)


def test_wrong_type_error_names_the_field(tmp_path: Path) -> None:
    bad_news = "topics:\n  - name: AI\n    max_headlines: four\n"
    _write_profile(tmp_path, "staging", {"intereses-noticias.yaml": bad_news})

    with pytest.raises(ConfigError) as info:
        load_profile_config(tmp_path / "staging", "staging")

    assert "intereses-noticias.yaml" in str(info.value)
    assert "topics.0.max_headlines" in str(info.value)


def test_released_capability_without_decision_fails_to_load(tmp_path: Path) -> None:
    bad_releases = "capabilities:\n  mail:\n    released: true\n    date: 2026-12-13\n"
    _write_profile(tmp_path, "production", {"liberaciones.yaml": bad_releases})

    with pytest.raises(ConfigError, match=r"liberaciones\.yaml"):
        load_profile_config(tmp_path / "production", "production")


def test_yaml_safe_load_rejects_python_tags(tmp_path: Path) -> None:
    unsafe = "junk: !!python/object/apply:os.system ['echo hi']\n"
    _write_profile(tmp_path, "staging", {"reglas-correo.yaml": unsafe})

    with pytest.raises(ConfigError):
        load_profile_config(tmp_path / "staging", "staging")


def test_calendar_exclusions_load_from_calendario_yaml(tmp_path: Path) -> None:
    profile = tmp_path / "staging"
    profile.mkdir()
    (profile / "calendario.yaml").write_text(
        'exclude:\n  - "Festivos en El Salvador"\n  - "abc@group.calendar.google.com"\n',
        encoding="utf-8",
    )

    config = load_profile_config(profile, "staging")

    assert config.calendar.exclude == (
        "Festivos en El Salvador",
        "abc@group.calendar.google.com",
    )


def test_missing_calendario_yaml_excludes_nothing(tmp_path: Path) -> None:
    profile = tmp_path / "production"
    profile.mkdir()

    config = load_profile_config(profile, "production")

    assert config.calendar.exclude == ()


def test_calendario_yaml_rejects_unknown_keys(tmp_path: Path) -> None:
    profile = tmp_path / "staging"
    profile.mkdir()
    (profile / "calendario.yaml").write_text("exclude: []\nextra: 1\n", encoding="utf-8")

    with pytest.raises(ConfigError, match=r"calendario\.yaml"):
        load_profile_config(profile, "staging")


# ---- reglas-correo.yaml: labels (plan phase 4, § 5 step 2) ---------------------------


def _with_rules(rules_body: str) -> dict[str, str]:
    return {**VALID_FILES, "reglas-correo.yaml": rules_body}


def test_own_labels_load_in_staging_with_the_sandbox_prefix(tmp_path: Path) -> None:
    _write_profile(
        tmp_path,
        "staging",
        _with_rules('labels:\n  - label: "jarvis-test/ESEN"\n    sender: "@example.edu"\n'),
    )

    config = load_profile_config(tmp_path / "staging", "staging")

    assert config.mail_rules.labels[0].label == "jarvis-test/ESEN"


def test_production_label_with_the_sandbox_prefix_fails_to_load(tmp_path: Path) -> None:
    _write_profile(
        tmp_path,
        "production",
        _with_rules('labels:\n  - label: "Jarvis-Test/ESEN"\n    sender: "@example.edu"\n'),
    )

    with pytest.raises(ConfigError) as error:
        load_profile_config(tmp_path / "production", "production")

    assert "reglas-correo.yaml" in str(error.value)
    assert "labels" in str(error.value)


def test_a_bad_pattern_fails_to_load_with_its_path_and_field(tmp_path: Path) -> None:
    _write_profile(tmp_path, "staging", _with_rules("junk:\n  - pattern: '(sin cerrar'\n"))

    with pytest.raises(ConfigError) as error:
        load_profile_config(tmp_path / "staging", "staging")

    assert "reglas-correo.yaml" in str(error.value)
    assert "junk" in str(error.value)
    assert "pattern" in str(error.value)
