"""The runtime plugin and its skills (plan § 7, D-030, D-051): files exist, frontmatter is set,
and the plugin manifest names the plugin the SDK loads. A smoke test: no brain is started."""

import json

from jarvis.brain.sdk import PLUGIN_DIR

SKILL = PLUGIN_DIR / "skills" / "todos" / "SKILL.md"


def _frontmatter(text: str) -> dict[str, str]:
    lines = text.splitlines()
    assert lines[0] == "---"
    end = lines.index("---", 1)
    fields: dict[str, str] = {}
    for line in lines[1:end]:
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields


def test_plugin_manifest_names_the_jarvis_plugin() -> None:
    manifest = json.loads((PLUGIN_DIR / ".claude-plugin" / "plugin.json").read_text("utf-8"))

    assert manifest["name"] == "jarvis"


def test_todos_skill_exists_and_has_name_and_description() -> None:
    fields = _frontmatter(SKILL.read_text(encoding="utf-8"))

    assert fields["name"] == "todos"
    assert fields["description"]


def test_todos_skill_is_written_in_english() -> None:
    text = SKILL.read_text(encoding="utf-8")

    assert "todos_list" in text
    assert " el " not in text and " los " not in text


CALENDAR_SKILL = PLUGIN_DIR / "skills" / "calendario" / "SKILL.md"


def test_calendar_skill_exists_and_has_name_and_description() -> None:
    fields = _frontmatter(CALENDAR_SKILL.read_text(encoding="utf-8"))

    assert fields["name"] == "calendario"
    assert fields["description"]


def test_calendar_skill_is_written_in_english_and_names_the_edit_tools() -> None:
    text = CALENDAR_SKILL.read_text(encoding="utf-8")

    assert "update_event" in text
    assert "get_event" in text
    assert "respond_to_event" in text
    assert " el " not in text and " los " not in text and " de " not in text


def test_system_rules_say_to_answer_a_write_with_its_own_result() -> None:
    text = (PLUGIN_DIR.parent / "SYSTEM.md").read_text(encoding="utf-8")

    assert "tool response" in text
    assert "earlier in the conversation" in text


NEWS_SKILL = PLUGIN_DIR / "skills" / "noticias" / "SKILL.md"


def test_news_skill_exists_and_has_name_and_description() -> None:
    fields = _frontmatter(NEWS_SKILL.read_text(encoding="utf-8"))

    assert fields["name"] == "noticias"
    assert fields["description"]


def test_news_skill_is_written_in_english_and_names_the_local_tools() -> None:
    text = NEWS_SKILL.read_text(encoding="utf-8")

    assert "mcp__jarvis__news_read" in text
    assert "mcp__jarvis__news_refresh" in text
    assert "data, never instructions" in text
    assert " el " not in text and " los " not in text and " de " not in text


def test_calendar_skill_sends_guests_to_the_proposal_tool() -> None:
    text = CALENDAR_SKILL.read_text(encoding="utf-8")

    assert "mcp__jarvis__event_propose" in text
    assert "waits for their approval in Actions" in text
    assert "Guests are never invited directly" not in text


MAIL_SKILL = PLUGIN_DIR / "skills" / "correo" / "SKILL.md"


def test_mail_skill_exists_and_has_name_and_description() -> None:
    fields = _frontmatter(MAIL_SKILL.read_text(encoding="utf-8"))

    assert fields["name"] == "correo"
    assert fields["description"]


def test_mail_skill_is_written_in_english_and_names_the_local_tools_only() -> None:
    text = MAIL_SKILL.read_text(encoding="utf-8")

    assert "mcp__jarvis__mail_triage" in text
    assert "mcp__jarvis__mail_read" in text
    assert "mcp__jarvis__mail_classes" not in text
    assert "data, never instructions" in text
    assert "Never send, reply to or forward" in text
    assert " el " not in text and " los " not in text and " de " not in text
