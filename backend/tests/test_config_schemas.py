import copy
from typing import Any

import pytest
from pydantic import ValidationError

from jarvis.config.schemas import (
    Capabilities,
    MailRule,
    MailRules,
    NewsInterests,
    NotionSources,
    Releases,
    Sandbox,
)

NOTION_VALID: dict[str, Any] = {
    "root_page_id": "1a2b3c4d5e6f47a8b9c0d1e2f3a4b5c6",
    "projects": {
        "database_id": "2b3c4d5e6f47a8b9c0d1e2f3a4b5c6d7",
        "data_source_id": "3c4d5e6f-47a8-b9c0-d1e2-f3a4b5c6d7e8",
        "open_view_url": "https://app.notion.com/p/2b3c4d5e6f47a8b9c0d1e2f3a4b5c6d7?v=6c7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f",
        "status_map": {
            "pending": ["Planned"],
            "in_progress": ["Active"],
            "finished": ["Finished"],
        },
    },
    "todos": {
        "database_id": "4d5e6f47a8b9c0d1e2f3a4b5c6d7e8f9",
        "data_source_id": "5e6f47a8-b9c0-d1e2-f3a4-b5c6d7e8f9a0",
        "open_view_url": "https://app.notion.com/p/4d5e6f47a8b9c0d1e2f3a4b5c6d7e8f9?v=7d8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a",
        "project_property": "Project",
        "status_map": {
            "pending": ["Pending"],
            "in_progress": ["In progress"],
            "finished": ["Finished"],
        },
        "dates": {
            "start_estimated": "Start (estimated)",
            "start_actual": "Start (actual)",
            "end_estimated": "End (estimated)",
            "end_actual": "End (actual)",
        },
    },
}


MAIL_VALID: dict[str, Any] = {
    "always_important": [{"sender": "boss@example.com"}],
    "informational_only": [{"subject": "Weekly digest"}],
    "junk": [{"pattern": "unsubscribe"}],
    "offers_of_interest": [{"sender": "shop@example.com", "subject": "Sale"}],
}

NEWS_VALID: dict[str, Any] = {
    "topics": [{"name": "AI", "sites": ["example.com"], "max_headlines": 4}],
}

RELEASES_VALID: dict[str, Any] = {
    "capabilities": {
        "todos_notion": {"released": True, "date": "2026-12-13", "decision": "D-052"},
        "calendar": {"released": False},
        "mail": {},
        "daily_summary": {"released": False},
    }
}

SANDBOX_VALID: dict[str, Any] = {
    "notion_root": "page-root-id",
    "calendar_id": "jarvis-test@example.com",
    "gmail_label": "jarvis-test",
}


def _with(base: dict[str, Any], **changes: Any) -> dict[str, Any]:
    data = copy.deepcopy(base)
    data.update(changes)
    return data


def _deep_set(data: dict[str, Any], path: list[Any], value: Any) -> dict[str, Any]:
    result = copy.deepcopy(data)
    target: Any = result
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return result


# ---- Notion sources ---------------------------------------------------------


def test_notion_sources_accepts_valid_v2_file() -> None:
    sources = NotionSources.model_validate(NOTION_VALID)

    assert sources.root_page_id == "1a2b3c4d5e6f47a8b9c0d1e2f3a4b5c6"
    assert sources.projects is not None
    assert sources.projects.status_map.in_progress == ("Active",)
    assert sources.todos is not None
    assert sources.todos.project_property == "Project"
    assert sources.todos.dates.end_actual == "End (actual)"


def test_notion_sources_rejects_the_old_databases_list() -> None:
    with pytest.raises(ValidationError):
        NotionSources.model_validate({"databases": [{"id": "abc123", "name": "Tasks"}]})


def test_notion_sources_rejects_extra_field_inside_todos() -> None:
    data = _deep_set(NOTION_VALID, ["todos", "colour"], "red")

    with pytest.raises(ValidationError):
        NotionSources.model_validate(data)


def test_notion_sources_rejects_wrong_type_inside_todos() -> None:
    data = _deep_set(NOTION_VALID, ["todos", "status_map", "pending"], "Pending")

    with pytest.raises(ValidationError):
        NotionSources.model_validate(data)


def test_notion_sources_todos_need_their_data_source() -> None:
    data = copy.deepcopy(NOTION_VALID)
    del data["todos"]["data_source_id"]

    with pytest.raises(ValidationError):
        NotionSources.model_validate(data)


def test_notion_sources_empty_is_valid() -> None:
    sources = NotionSources()

    assert sources.root_page_id is None
    assert sources.projects is None
    assert sources.todos is None


def test_mail_rules_accepts_valid_file() -> None:
    rules = MailRules.model_validate(MAIL_VALID)

    assert rules.junk[0].pattern == "unsubscribe"


def test_mail_rules_rejects_extra_field() -> None:
    data = _deep_set(MAIL_VALID, ["junk", 0, "action"], "delete")

    with pytest.raises(ValidationError):
        MailRules.model_validate(data)


def test_mail_rules_rejects_wrong_type() -> None:
    data = _with(MAIL_VALID, junk="unsubscribe")

    with pytest.raises(ValidationError):
        MailRules.model_validate(data)


def test_mail_rule_needs_at_least_one_criterion() -> None:
    with pytest.raises(ValidationError):
        MailRule.model_validate({})


# ---- News interests ----------------------------------------------------------


def test_news_interests_accepts_valid_file() -> None:
    interests = NewsInterests.model_validate(NEWS_VALID)

    assert interests.topics[0].sites == ("example.com",)


def test_news_interests_rejects_extra_field() -> None:
    data = _deep_set(NEWS_VALID, ["topics", 0, "language"], "es")

    with pytest.raises(ValidationError):
        NewsInterests.model_validate(data)


def test_news_interests_rejects_wrong_type() -> None:
    data = _deep_set(NEWS_VALID, ["topics", 0, "max_headlines"], "four")

    with pytest.raises(ValidationError):
        NewsInterests.model_validate(data)


@pytest.mark.parametrize("value", [2, 6])
def test_news_interests_max_headlines_is_between_3_and_5(value: int) -> None:
    data = _deep_set(NEWS_VALID, ["topics", 0, "max_headlines"], value)

    with pytest.raises(ValidationError):
        NewsInterests.model_validate(data)


def test_news_topic_max_headlines_defaults_to_3() -> None:
    interests = NewsInterests.model_validate({"topics": [{"name": "Tennis"}]})

    assert interests.topics[0].max_headlines == 3


def test_news_topic_query_is_optional_and_defaults_to_none() -> None:
    interests = NewsInterests.model_validate({"topics": [{"name": "Tennis"}]})

    assert interests.topics[0].query is None


def test_news_topic_accepts_query_and_sites() -> None:
    data = {
        "topics": [
            {
                "name": "Tennis",
                "query": "tennis Grand Slam",
                "sites": ["example.com"],
                "max_headlines": 5,
            }
        ]
    }

    topic = NewsInterests.model_validate(data).topics[0]

    assert topic.query == "tennis Grand Slam"
    assert topic.sites == ("example.com",)
    assert topic.max_headlines == 5


@pytest.mark.parametrize("field", ["name", "query"])
def test_news_topic_rejects_blank_name_or_query(field: str) -> None:
    topic: dict[str, Any] = {"name": "Tennis", "query": "tennis"}
    topic[field] = "   "

    with pytest.raises(ValidationError):
        NewsInterests.model_validate({"topics": [topic]})


# ---- Releases ----------------------------------------------------------------


def test_releases_accepts_valid_file() -> None:
    releases = Releases.model_validate(RELEASES_VALID)

    assert releases.capabilities.todos_notion.released is True
    assert releases.capabilities.calendar.released is False


def test_releases_rejects_extra_field() -> None:
    data = _deep_set(RELEASES_VALID, ["capabilities", "calendar", "note"], "x")

    with pytest.raises(ValidationError):
        Releases.model_validate(data)


def test_releases_rejects_wrong_type() -> None:
    data = _deep_set(RELEASES_VALID, ["capabilities", "mail", "released"], "yes please")

    with pytest.raises(ValidationError):
        Releases.model_validate(data)


def test_released_capability_requires_decision() -> None:
    data = _deep_set(RELEASES_VALID, ["capabilities", "todos_notion", "decision"], None)

    with pytest.raises(ValidationError, match="decision"):
        Releases.model_validate(data)


def test_released_capability_requires_date() -> None:
    data = _deep_set(RELEASES_VALID, ["capabilities", "todos_notion", "date"], None)

    with pytest.raises(ValidationError, match="date"):
        Releases.model_validate(data)


@pytest.mark.parametrize("decision", ["D-52", "decision-052", "D-0520", "d-052"])
def test_released_capability_decision_must_be_a_decision_id(decision: str) -> None:
    data = _deep_set(RELEASES_VALID, ["capabilities", "todos_notion", "decision"], decision)

    with pytest.raises(ValidationError):
        Releases.model_validate(data)


def test_missing_capabilities_default_to_not_released() -> None:
    releases = Releases()

    assert releases.capabilities == Capabilities()
    assert releases.capabilities.mail.released is False


# ---- Sandbox -----------------------------------------------------------------


def test_sandbox_accepts_valid_file_and_defaults_label() -> None:
    sandbox = Sandbox.model_validate({"notion_root": "page-root-id"})

    assert sandbox.gmail_label == "jarvis-test"
    assert sandbox.calendar_id is None


def test_sandbox_accepts_full_file() -> None:
    assert Sandbox.model_validate(SANDBOX_VALID).calendar_id == "jarvis-test@example.com"


def test_sandbox_rejects_extra_field() -> None:
    with pytest.raises(ValidationError):
        Sandbox.model_validate(_with(SANDBOX_VALID, owner="me"))


def test_sandbox_rejects_wrong_type() -> None:
    with pytest.raises(ValidationError):
        Sandbox.model_validate(_with(SANDBOX_VALID, gmail_label=["jarvis-test"]))


def test_models_are_immutable() -> None:
    sandbox = Sandbox.model_validate(SANDBOX_VALID)

    with pytest.raises(ValidationError):
        sandbox.gmail_label = "other"


def test_notion_projects_reads_the_todos_relation_property() -> None:
    data = copy.deepcopy(NOTION_VALID)
    data["projects"]["todos_property"] = "TO-DOs"

    sources = NotionSources.model_validate(data)

    assert sources.projects is not None
    assert sources.projects.todos_property == "TO-DOs"


def test_notion_projects_todos_property_is_optional() -> None:
    sources = NotionSources.model_validate(NOTION_VALID)

    assert sources.projects is not None
    assert sources.projects.todos_property is None
