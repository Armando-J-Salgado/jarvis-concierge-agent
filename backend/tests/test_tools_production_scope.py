"""Production write scope (D-064): a released Notion write stays inside the Jarvis page tree.

Staging keeps its sandbox (D-043). Production has its own root (``root_page_id`` of its
``fuentes-notion``) and its own observed store, so an id observed in one profile never
counts in the other.
"""

import json
import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from jarvis.config.schemas import Capabilities, CapabilityRelease, Releases, Sandbox
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import (
    ObservedResourcesRepository,
    ProductionObservedResourcesRepository,
)
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Capability, Context, FilterContext, Target, ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    NOTION_CREATE_PAGES,
    NOTION_CREATE_VIEW,
    NOTION_FETCH,
    NOTION_PREFIX,
    NOTION_QUERY_DATA_SOURCES,
)
from jarvis.tools.provenance import Provenance

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "notion"
# The fixtures use this id for the "Jarvis Sandbox" page, the database and the data source.
FIXTURE_ROOT = "1a2b3c4d5e6f47a8b9c0d1e2f3a4b5c6"
FIXTURE_DB = "4d5e6f47a8b9c0d1e2f3a4b5c6d7e8f9"
FIXTURE_DS = "5e6f47a8b9c0d1e2f3a4b5c6d7e8f9a0"
FIXTURE_ROW = "9c0d1e2f3a4b5c6d7e8f9a0b1c2d3e4f"
FIXTURE_CREATED_PAGE = "6f47a8b9c0d1e2f3a4b5c6d7e8f9a0b1"
OTHER_ROOT = "0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f0f"
PRODUCTION_ROW = "abababababababababababababababab"
OUTSIDE = "fedcba9876543210fedcba9876543210"
STAGING_ROOT = "4386ca635937816a8b91ec15cfec006d"


class MemoryStore:
    """Test double for an observed-resources store (``has`` and ``add``)."""

    def __init__(self, seeded: tuple[tuple[str, str], ...] = ()) -> None:
        self._known = set(seeded)

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        if (resource_type, resource_id) in self._known:
            return False
        self._known.add((resource_type, resource_id))
        return True

    def has(self, resource_type: str, resource_id: str) -> bool:
        return (resource_type, resource_id) in self._known


def _fixture(name: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((FIXTURE_DIR / name).read_text(encoding="utf-8"))
    return data


def _releases(released: bool = True, capability: Capability = Capability.TODOS_NOTION) -> Releases:
    if not released:
        return Releases()
    release = CapabilityRelease(released=True, date=date(2026, 12, 19), decision="D-064")
    if capability is Capability.CALENDAR:
        return Releases(capabilities=Capabilities(calendar=release))
    return Releases(capabilities=Capabilities(todos_notion=release))


def _build(
    *,
    production_root: str | None = FIXTURE_ROOT,
    staging_seeded: tuple[tuple[str, str], ...] = (),
    production_seeded: tuple[tuple[str, str], ...] = (),
    releases: Releases | None = None,
) -> tuple[ToolFilter, Provenance]:
    provenance = Provenance(
        Sandbox(notion_root=STAGING_ROOT, calendar_id="sandbox-cal", gmail_label="jarvis-test"),
        MemoryStore(staging_seeded),
        production_root=production_root,
        production_observed=MemoryStore(production_seeded),
    )
    tool_filter = ToolFilter(
        catalog=CATALOG,
        releases=releases if releases is not None else _releases(),
        provenance=provenance,
        jarvis_created_events=lambda _calendar, _event_id: False,
    )
    return tool_filter, provenance


def _update(page_id: str) -> ToolCall:
    return ToolCall(
        NOTION_PREFIX + "notion-update-page",
        {"page_id": page_id, "command": "update_properties", "properties": {}},
    )


def _restore(page_ids: list[str]) -> ToolCall:
    return ToolCall(NOTION_PREFIX + "notion-restore-pages", {"page_ids": page_ids})


PRODUCTION_CHAT = FilterContext(Context.CHAT, "production", None)
STAGING_CHAT = FilterContext(Context.CHAT, "staging", None)


# ---- procedure: observe then write (production) --------------------------------


def _observe_base_and_rows(provenance: Provenance, context: FilterContext) -> None:
    fetch = ToolCall(NOTION_FETCH, {"id": FIXTURE_DB})
    provenance.observe(fetch, _fixture("fetch_database.json"), context)
    query = ToolCall(
        NOTION_QUERY_DATA_SOURCES,
        {"data": {"mode": "rows", "data_source_url": f"collection://{FIXTURE_DS}"}},
    )
    provenance.observe(query, _fixture("query_rows.json"), context)


def test_production_fetch_then_query_then_update_inside_the_tree_is_allowed() -> None:
    tool_filter, provenance = _build(production_root=FIXTURE_ROOT)
    _observe_base_and_rows(provenance, PRODUCTION_CHAT)

    decision = tool_filter.decide(_update(FIXTURE_ROW), PRODUCTION_CHAT)

    assert decision.allow is True, decision.reason


def test_production_base_fetched_outside_the_tree_registers_nothing() -> None:
    tool_filter, provenance = _build(production_root=OTHER_ROOT)
    _observe_base_and_rows(provenance, PRODUCTION_CHAT)

    decision = tool_filter.decide(_update(FIXTURE_ROW), PRODUCTION_CHAT)

    assert decision.allow is False
    assert decision.rule == "profile"
    assert decision.reason == "destination is outside the Jarvis page"


def test_production_never_observed_destination_is_rejected() -> None:
    tool_filter, _ = _build(production_root=FIXTURE_ROOT)

    decision = tool_filter.decide(_update(OUTSIDE), PRODUCTION_CHAT)

    assert decision.allow is False
    assert decision.rule == "profile"


def test_an_observed_production_page_is_allowed() -> None:
    tool_filter, _ = _build(
        production_root=FIXTURE_ROOT, production_seeded=(("notion", PRODUCTION_ROW),)
    )

    decision = tool_filter.decide(_update(PRODUCTION_ROW), PRODUCTION_CHAT)

    assert decision.allow is True, decision.reason


def test_production_batch_with_one_inside_and_one_outside_is_rejected() -> None:
    tool_filter, _ = _build(production_seeded=(("notion", PRODUCTION_ROW),))

    decision = tool_filter.decide(_restore([PRODUCTION_ROW, OUTSIDE]), PRODUCTION_CHAT)

    assert decision.allow is False
    assert decision.rule == "profile"


def test_production_without_a_root_rejects_every_notion_write() -> None:
    tool_filter, _ = _build(production_root=None, production_seeded=(("notion", PRODUCTION_ROW),))

    decision = tool_filter.decide(_update(PRODUCTION_ROW), PRODUCTION_CHAT)

    assert decision.allow is False
    assert decision.rule == "profile"


def test_production_with_a_malformed_root_matches_nothing() -> None:
    tool_filter, _ = _build(
        production_root="not-an-id", production_seeded=(("notion", PRODUCTION_ROW),)
    )

    decision = tool_filter.decide(_update(PRODUCTION_ROW), PRODUCTION_CHAT)

    assert decision.allow is False


def test_production_without_the_capability_released_is_rejected_as_before() -> None:
    tool_filter, _ = _build(
        production_seeded=(("notion", PRODUCTION_ROW),), releases=_releases(released=False)
    )

    decision = tool_filter.decide(_update(PRODUCTION_ROW), PRODUCTION_CHAT)

    assert decision.allow is False
    assert decision.rule == "profile"


def test_production_creation_without_a_destination_is_rejected() -> None:
    tool_filter, _ = _build()
    draft = ToolCall(
        NOTION_CREATE_PAGES, {"creation_mode": "draft", "parent": {"page_id": FIXTURE_ROOT}}
    )
    no_parent = ToolCall(NOTION_CREATE_PAGES, {"pages": []})

    assert tool_filter.decide(draft, PRODUCTION_CHAT).allow is False
    assert tool_filter.decide(no_parent, PRODUCTION_CHAT).allow is False


# ---- scope separation: staging and production never share ids ------------------


def test_an_id_observed_in_staging_is_not_valid_in_production() -> None:
    tool_filter, _ = _build(
        production_root=FIXTURE_ROOT, staging_seeded=(("notion", PRODUCTION_ROW),)
    )

    assert tool_filter.decide(_update(PRODUCTION_ROW), PRODUCTION_CHAT).allow is False
    assert tool_filter.decide(_update(PRODUCTION_ROW), STAGING_CHAT).allow is True


def test_an_id_observed_in_production_is_not_valid_in_staging() -> None:
    tool_filter, _ = _build(
        production_root=FIXTURE_ROOT, production_seeded=(("notion", PRODUCTION_ROW),)
    )

    assert tool_filter.decide(_update(PRODUCTION_ROW), STAGING_CHAT).allow is False
    assert tool_filter.decide(_update(PRODUCTION_ROW), PRODUCTION_CHAT).allow is True


def test_staging_observation_does_not_register_into_production() -> None:
    _, provenance = _build(production_root=FIXTURE_ROOT)

    fetch = ToolCall(NOTION_FETCH, {"id": FIXTURE_DB})
    provenance.observe(fetch, _fixture("fetch_database.json"), STAGING_CHAT)

    assert provenance.is_production_destination(Target("notion", FIXTURE_ROW)) is False


def test_production_observation_does_not_register_into_staging() -> None:
    tool_filter, provenance = _build(production_root=FIXTURE_ROOT, releases=_releases())

    _observe_base_and_rows(provenance, PRODUCTION_CHAT)

    assert tool_filter.decide(_update(FIXTURE_ROW), STAGING_CHAT).allow is False


# ---- procedure: create a project in production ----------------------------------


def test_production_project_creation_then_update_of_the_new_page_is_allowed() -> None:
    tool_filter, provenance = _build(
        production_root=FIXTURE_ROOT, production_seeded=(("notion", FIXTURE_DS),)
    )
    create = ToolCall(
        NOTION_CREATE_PAGES,
        {"parent": {"data_source_id": FIXTURE_DS}, "pages": [{"properties": {"Name": "Proyecto"}}]},
    )

    assert tool_filter.decide(create, PRODUCTION_CHAT).allow is True
    provenance.observe(create, _fixture("create_pages.json"), PRODUCTION_CHAT)

    assert tool_filter.decide(_update(FIXTURE_CREATED_PAGE), PRODUCTION_CHAT).allow is True


def test_production_view_on_the_observed_todos_base_is_allowed() -> None:
    tool_filter, _ = _build(
        production_root=FIXTURE_ROOT, production_seeded=(("notion", FIXTURE_DB),)
    )
    view = ToolCall(NOTION_CREATE_VIEW, {"database_id": FIXTURE_DB, "name": "TO-DOs"})

    assert tool_filter.decide(view, PRODUCTION_CHAT).allow is True


def test_production_view_on_a_page_outside_the_tree_is_rejected() -> None:
    tool_filter, _ = _build(production_root=FIXTURE_ROOT)
    view = ToolCall(NOTION_CREATE_VIEW, {"parent_page_id": OUTSIDE})

    assert tool_filter.decide(view, PRODUCTION_CHAT).allow is False


# ---- non-Notion capabilities keep their current production rule -----------------


def test_production_calendar_write_is_limited_to_the_primary_calendar_d070() -> None:
    tool_filter, _ = _build(releases=_releases(capability=Capability.CALENDAR))

    shared = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "personal-cal"})
    primary = ToolCall(CALENDAR_CREATE_EVENT, {"summary": "x"})

    assert tool_filter.decide(shared, PRODUCTION_CHAT).allow is False
    assert tool_filter.decide(primary, PRODUCTION_CHAT).allow is True


# ---- the observed store of production (SQLite, fail closed) ---------------------


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect(tmp_path / "jarvis.db")
    migrate(connection)
    yield connection
    connection.close()


def test_production_store_records_and_reads_back(conn: sqlite3.Connection) -> None:
    store = ProductionObservedResourcesRepository(conn)

    assert store.add("notion", PRODUCTION_ROW, "notion-fetch") is True
    assert store.has("notion", PRODUCTION_ROW) is True
    assert store.has("notion", OUTSIDE) is False


def test_production_store_is_apart_from_the_staging_store(conn: sqlite3.Connection) -> None:
    ObservedResourcesRepository(conn).add("notion", PRODUCTION_ROW, "notion-fetch")

    assert ProductionObservedResourcesRepository(conn).has("notion", PRODUCTION_ROW) is False


def test_a_missing_production_table_reads_as_empty_and_writes_nothing(
    conn: sqlite3.Connection,
) -> None:
    store = ProductionObservedResourcesRepository(conn)
    conn.execute("DROP TABLE production_observed_resources")

    assert store.has("notion", PRODUCTION_ROW) is False
    assert store.add("notion", PRODUCTION_ROW, "notion-fetch") is False
