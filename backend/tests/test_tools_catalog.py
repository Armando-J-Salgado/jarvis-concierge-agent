import pytest

from jarvis.tools.catalog import CATALOG, ToolSpec, index_specs
from jarvis.tools.model import Capability, Kind
from jarvis.tools.prohibitions import prohibition_label

G = "mcp__claude_ai_Gmail__"
C = "mcp__claude_ai_Google_Calendar__"
N = "mcp__claude_ai_Notion__"

M = Capability.MAIL
CAL = Capability.CALENDAR
NOT = Capability.TODOS_NOTION
R = Kind.READ
W = Kind.WRITE
D = Kind.DELETE

# name -> (capability, kind, has destination, has guard, has inverse)
# This table is the declared catalog (D-041). Changing it needs a plan or a decision.
EXPECTED: dict[str, tuple[Capability, Kind, bool, bool, bool]] = {
    G + "search_threads": (M, R, False, False, False),
    G + "get_thread": (M, R, False, False, False),
    G + "get_message": (M, R, False, False, False),
    G + "list_labels": (M, R, False, False, False),
    G + "label_message": (M, W, True, True, True),
    G + "unlabel_message": (M, W, True, True, True),
    G + "label_thread": (M, W, True, True, True),
    G + "unlabel_thread": (M, W, True, True, True),
    G + "update_message_labels": (M, W, True, True, True),
    G + "trash_message": (M, W, True, False, True),
    G + "untrash_message": (M, W, True, False, True),
    G + "trash_thread": (M, W, True, False, True),
    G + "untrash_thread": (M, W, True, False, True),
    G + "create_label": (M, W, True, False, False),
    C + "list_calendars": (CAL, R, False, False, False),
    C + "list_events": (CAL, R, False, False, False),
    C + "get_event": (CAL, R, False, False, False),
    C + "search_events": (CAL, R, False, False, False),
    C + "suggest_time": (CAL, R, False, False, False),
    C + "create_event": (CAL, W, True, True, True),
    C + "update_event": (CAL, W, True, True, True),  # its inverse needs the photo (D-068)
    C + "delete_event": (CAL, D, True, True, False),
    N + "notion-search": (NOT, R, False, False, False),
    N + "notion-fetch": (NOT, R, False, False, False),
    N + "notion-query-data-sources": (NOT, R, False, False, False),
    N + "notion-get-self": (NOT, R, False, False, False),
    N + "notion-get-users": (NOT, R, False, False, False),
    N + "notion-get-teams": (NOT, R, False, False, False),
    N + "notion-list-pages": (NOT, R, False, False, False),
    N + "notion-get-async-task": (NOT, R, False, False, False),
    N + "notion-create-pages": (NOT, W, True, True, True),
    N + "notion-update-page": (NOT, W, True, True, False),
    N + "notion-create-database": (NOT, W, True, False, False),
    N + "notion-create-view": (NOT, W, True, False, False),
    N + "notion-update-data-source": (NOT, W, True, True, False),
    N + "notion-move-pages": (NOT, W, True, False, False),
    N + "notion-delete-pages": (NOT, D, True, True, True),
    N + "notion-delete-databases": (NOT, D, True, True, True),
    N + "notion-restore-pages": (NOT, W, True, False, False),
    "ToolSearch": (Capability.SYSTEM, R, False, False, False),
    "Skill": (Capability.SYSTEM, R, False, False, False),
    "WebSearch": (Capability.NEWS, R, False, False, False),
    "WebFetch": (Capability.NEWS, R, False, False, False),
    "mcp__jarvis__todos_list": (NOT, R, False, False, False),
    "mcp__jarvis__todo_set_status": (NOT, W, True, False, False),
    "mcp__jarvis__todos_refresh": (NOT, R, False, False, False),
    "mcp__jarvis__project_create": (NOT, W, True, False, False),
    "mcp__jarvis__project_finish": (NOT, W, True, False, False),
    # Event proposal (D-052): a calendar write with the creation's guard; it has no inverse.
    "mcp__jarvis__event_propose": (CAL, W, True, True, False),
    # News local tools (plan phase 3, § 6 step 5): system capability, no connector, no web.
    "mcp__jarvis__news_read": (Capability.SYSTEM, R, False, False, False),
    "mcp__jarvis__news_refresh": (Capability.SYSTEM, R, False, False, False),
    # Mail triage (plan phase 4, § 5 step 7): local, metadata only, no connector and no write.
    "mcp__jarvis__mail_read": (Capability.SYSTEM, R, False, False, False),
    "mcp__jarvis__mail_triage": (Capability.SYSTEM, R, False, False, False),
    "mcp__jarvis__mail_classes": (Capability.SYSTEM, R, False, False, False),
    "mcp__jarvis__mail_rule_propose": (Capability.SYSTEM, R, False, False, False),
    "mcp__jarvis__summary_run": (Capability.SYSTEM, R, False, False, False),
}


def _flags(spec: ToolSpec) -> tuple[Capability, Kind, bool, bool, bool]:
    return (
        spec.capability,
        spec.kind,
        spec.targets is not None,
        spec.guard is not None,
        spec.inverse is not None or spec.photo_inverse is not None or spec.pass_inverse is not None,
    )


def test_catalog_has_exactly_the_declared_tools() -> None:
    assert set(CATALOG) == set(EXPECTED)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_each_tool_is_declared_with_its_capability_kind_and_rules(name: str) -> None:
    assert _flags(CATALOG[name]) == EXPECTED[name]


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_catalog_key_matches_the_spec_name(name: str) -> None:
    assert CATALOG[name].name == name


def test_no_catalog_tool_is_globally_prohibited() -> None:
    for name in CATALOG:
        assert prohibition_label(name) is None, name


def test_every_write_or_delete_has_a_destination_extractor() -> None:
    for name, spec in CATALOG.items():
        if spec.kind is not Kind.READ:
            assert spec.targets is not None, name


def test_reads_never_have_a_destination_extractor() -> None:
    for name, spec in CATALOG.items():
        if spec.kind is Kind.READ:
            assert spec.targets is None, name


def test_web_tools_only_exist_as_news_reads() -> None:
    for name in ("WebSearch", "WebFetch"):
        assert CATALOG[name].capability is Capability.NEWS
        assert CATALOG[name].kind is Kind.READ


def test_index_specs_rejects_duplicate_names() -> None:
    spec = CATALOG["ToolSearch"]

    with pytest.raises(ValueError):
        index_specs([spec, spec])


def test_index_specs_returns_a_mapping_by_name() -> None:
    result = index_specs([CATALOG["Skill"]])

    assert result == {"Skill": CATALOG["Skill"]}


def test_update_event_has_the_allow_list_guard_and_a_photo_inverse() -> None:
    spec = CATALOG[C + "update_event"]

    assert spec.guard is not None
    assert spec.inverse is None
    assert spec.photo_inverse is not None
