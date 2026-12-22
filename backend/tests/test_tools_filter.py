from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

import pytest

from jarvis.config.schemas import (
    Capabilities,
    CapabilityRelease,
    Releases,
    Sandbox,
)
from jarvis.tools.catalog import CATALOG, ToolSpec
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import (
    Capability,
    Context,
    Decision,
    ExactBudget,
    FilterContext,
    Kind,
    Profile,
    ToolCall,
)
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    EVENT_PROPOSE,
    GMAIL_LABEL_MESSAGE,
    GMAIL_PREFIX,
    NOTION_CREATE_PAGES,
    NOTION_DELETE_DATABASES,
    NOTION_DELETE_PAGES,
    NOTION_PREFIX,
)
from jarvis.tools.photos import EventPhoto, EventPhotoLookup
from jarvis.tools.prohibitions import PROHIBITED_TOOL_NAMES
from jarvis.tools.provenance import Provenance

ROOT = "01234567-89ab-cdef-0123-456789abcdef"
OBS_NOTION = "aaaaaaaabbbbccccddddeeeeeeeeeeee"
OUT_NOTION = "fedcba9876543210fedcba9876543210"
SANDBOX = Sandbox(notion_root=ROOT, calendar_id="sandbox-cal", gmail_label="jarvis-test")
SENTINEL = "SENTINEL-7f3a9c"


class FakeObserved:
    def __init__(self, seeded: tuple[tuple[str, str], ...]) -> None:
        self._known = set(seeded)

    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        if (resource_type, resource_id) in self._known:
            return False
        self._known.add((resource_type, resource_id))
        return True

    def has(self, resource_type: str, resource_id: str) -> bool:
        return (resource_type, resource_id) in self._known


def _owned(calendar: str | None, event_id: str) -> bool:
    return event_id == "evt-own"


def _releases(capability: Capability | None) -> Releases:
    """Releases with exactly ``capability`` released (None releases nothing)."""
    if capability is None:
        return Releases()
    attribute = {
        Capability.TODOS_NOTION: "todos_notion",
        Capability.CALENDAR: "calendar",
        Capability.MAIL: "mail",
    }[capability]
    release = CapabilityRelease(released=True, date=date(2026, 12, 13), decision="D-028")
    return Releases(capabilities=Capabilities(**{attribute: release}))


FULL_FIELDS: dict[str, Any] = {
    "summary": "Team sync",
    "startTime": "2026-12-23T10:00:00-06:00",
    "endTime": "2026-12-23T10:30:00-06:00",
    "allDay": False,
    "location": None,
    "description": "",
}


def _any_photo(calendar: str | None, event_id: str) -> EventPhoto | None:
    """A photo of every event, with every editable field (the destination tests need no more)."""
    return EventPhoto(fields=FULL_FIELDS)


def _filter(
    releases: Releases | None = None,
    catalog: Mapping[str, ToolSpec] = CATALOG,
    sandbox: Sandbox | None = SANDBOX,
    photos: EventPhotoLookup | None = _any_photo,
) -> ToolFilter:
    observed = FakeObserved(
        (("notion", OBS_NOTION), ("gmail_message", "obs-msg"), ("gmail_thread", "obs-thr"))
    )
    # Production (D-064): its root is ROOT too, and its own store observes OBS_NOTION.
    production_observed = FakeObserved((("notion", OBS_NOTION),))
    return ToolFilter(
        catalog=catalog,
        releases=releases or Releases(),
        provenance=Provenance(
            sandbox,
            observed,
            production_root=ROOT,
            production_observed=production_observed,
        ),
        jarvis_created_events=_owned,
        event_photo=photos,
    )


def _chat(profile: Profile = "staging") -> FilterContext:
    return FilterContext(Context.CHAT, profile, None)


def _exact(call: ToolCall) -> FilterContext:
    return FilterContext(Context.EXACT, "staging", ExactBudget([call]))


def _news() -> FilterContext:
    return FilterContext(Context.NEWS, "staging", None)


# ---- layer 1: global prohibitions ---------------------------------------------


@pytest.mark.parametrize("name", PROHIBITED_TOOL_NAMES)
@pytest.mark.parametrize("profile", ["staging", "production"])
def test_prohibited_tools_are_rejected_everywhere(name: str, profile: Profile) -> None:
    everything = Releases(
        capabilities=Capabilities(
            todos_notion=CapabilityRelease(
                released=True, date=date(2026, 12, 13), decision="D-028"
            ),
            calendar=CapabilityRelease(released=True, date=date(2026, 12, 13), decision="D-028"),
            mail=CapabilityRelease(released=True, date=date(2026, 12, 13), decision="D-028"),
        )
    )
    call = ToolCall(name, {"id": "x"})
    tool_filter = _filter(everything)

    contexts = [
        FilterContext(Context.CHAT, profile, None),
        FilterContext(Context.NEWS, profile, None),
        FilterContext(Context.EXACT, profile, ExactBudget([call])),
    ]
    for context in contexts:
        decision = tool_filter.decide(call, context)
        assert decision.allow is False
        assert decision.rule == "global_prohibition"


def test_prohibited_connector_prefix_is_rejected_even_when_unknown_to_the_catalog() -> None:
    call = ToolCall("mcp__claude_ai_Google_Docs__create_document", {})

    decision = _filter().decide(call, _chat())

    assert decision.rule == "global_prohibition"


# ---- layer 2: catalog ---------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "Bash",
        "Read",
        "Write",
        "Edit",
        "Glob",
        "Grep",
        "Task",
        "NotebookEdit",
        "mcp__unknown_server__do_thing",
        "mcp__claude_ai_Gmail__not_a_real_tool",
        "mcp__claude_ai_Notion__notion-update-view",
    ],
)
@pytest.mark.parametrize("context", [Context.CHAT, Context.NEWS])
def test_tools_outside_the_catalog_are_rejected(name: str, context: Context) -> None:
    decision = _filter().decide(ToolCall(name, {}), FilterContext(context, "staging", None))

    assert decision.allow is False
    assert decision.rule == "catalog"


def test_catalog_rejection_also_applies_to_an_exact_call() -> None:
    call = ToolCall("Bash", {"command": "ls"})

    decision = _filter().decide(call, _exact(call))

    assert decision.rule == "catalog"


# ---- layer 3: context ---------------------------------------------------------


def test_exact_call_with_identical_name_and_input_is_allowed() -> None:
    call = ToolCall(NOTION_DELETE_PAGES, {"page_ids": [OBS_NOTION]})

    assert _filter().decide(call, _exact(call)).allow is True


def test_exact_call_ignores_key_order_but_not_values() -> None:
    authorized = ToolCall(GMAIL_PREFIX + "trash_message", {"messageId": "obs-msg", "x": 1})

    same = ToolCall(GMAIL_PREFIX + "trash_message", {"x": 1, "messageId": "obs-msg"})
    different = ToolCall(GMAIL_PREFIX + "trash_message", {"x": 2, "messageId": "obs-msg"})

    assert _filter().decide(same, _exact(authorized)).allow is True
    assert _filter().decide(different, _exact(authorized)).rule == "context"


def test_exact_call_with_a_different_argument_is_rejected() -> None:
    authorized = ToolCall(NOTION_DELETE_PAGES, {"page_ids": [OBS_NOTION]})
    other = ToolCall(NOTION_DELETE_PAGES, {"page_ids": [OUT_NOTION]})

    decision = _filter().decide(other, _exact(authorized))

    assert decision.allow is False
    assert decision.rule == "context"


def test_exact_call_with_a_different_tool_is_rejected() -> None:
    authorized = ToolCall(NOTION_DELETE_PAGES, {"page_ids": [OBS_NOTION]})
    other = ToolCall(NOTION_DELETE_DATABASES, {"page_ids": [OBS_NOTION]})

    assert _filter().decide(other, _exact(authorized)).rule == "context"


def test_exact_context_without_an_authorized_call_rejects_everything() -> None:
    call = ToolCall(NOTION_PREFIX + "notion-search", {"query": "x"})

    decision = _filter().decide(call, FilterContext(Context.EXACT, "staging", None))

    assert decision.allow is False
    assert decision.rule == "context"


def test_exact_input_that_cannot_be_compared_is_rejected() -> None:
    call = ToolCall(NOTION_PREFIX + "notion-search", {"query": object()})

    decision = _filter().decide(call, _exact(call))

    assert decision.allow is False
    assert decision.rule == "context"


def test_exact_identical_call_in_production_without_release_is_rejected() -> None:
    # D-049 + revision: exact runs layers 4 and 5 too, so the release still applies.
    call = ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "obs-msg", "labelIds": ["Label_1"]})

    decision = _filter(releases=Releases()).decide(
        call, FilterContext(Context.EXACT, "production", ExactBudget([call]))
    )

    assert decision.allow is False
    assert decision.rule == "profile"


def test_exact_identical_call_in_production_with_release_needs_an_open_pass() -> None:
    # D-079: the release is not enough; the message must be read in an open triage pass.
    call = ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "obs-msg", "labelIds": ["Label_1"]})

    decision = _filter(releases=_releases(Capability.MAIL)).decide(
        call, FilterContext(Context.EXACT, "production", ExactBudget([call]))
    )

    assert decision.allow is False
    assert decision.rule == "profile"


def test_exact_identical_write_outside_the_staging_sandbox_is_rejected() -> None:
    call = ToolCall(GMAIL_PREFIX + "trash_message", {"messageId": "out-msg"})

    decision = _filter().decide(call, _exact(call))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_exact_identical_trashed_data_source_update_is_rejected_by_the_guard() -> None:
    call = ToolCall(
        NOTION_PREFIX + "notion-update-data-source",
        {"data_source_id": OBS_NOTION, "in_trash": True},
    )

    decision = _filter().decide(call, _exact(call))

    assert decision.allow is False
    assert decision.rule == "guard"


def test_exact_delete_of_notion_pages_inside_the_sandbox_is_allowed() -> None:
    for page in (OBS_NOTION, ROOT):
        call = ToolCall(NOTION_DELETE_PAGES, {"page_ids": [page]})

        assert _filter().decide(call, _exact(call)).allow is True, page


def test_exact_create_event_with_attendees_on_the_sandbox_calendar_is_allowed() -> None:
    call = ToolCall(
        CALENDAR_CREATE_EVENT,
        {"calendarId": "sandbox-cal", "attendees": ["a@example.com"]},
    )

    assert _filter().decide(call, _exact(call)).allow is True


def test_exact_delete_of_an_event_jarvis_did_not_create_is_rejected_by_the_guard() -> None:
    call = ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "sandbox-cal", "eventId": "evt-other"})

    decision = _filter().decide(call, _exact(call))

    assert decision.allow is False
    assert decision.rule == "guard"


@pytest.mark.parametrize(
    "name",
    [
        "ToolSearch",
        "Skill",
        "WebSearch",
        "WebFetch",
    ],
)
def test_news_context_allows_only_web_and_system_tools(name: str) -> None:
    assert _filter().decide(ToolCall(name, {}), _news()).allow is True


@pytest.mark.parametrize(
    "name",
    [
        NOTION_PREFIX + "notion-search",
        NOTION_PREFIX + "notion-fetch",
        GMAIL_PREFIX + "search_threads",
        GMAIL_PREFIX + "get_message",
        "mcp__claude_ai_Google_Calendar__list_events",
    ],
)
def test_news_context_rejects_connector_reads(name: str) -> None:
    decision = _filter().decide(ToolCall(name, {}), _news())

    assert decision.allow is False
    assert decision.rule == "context"


@pytest.mark.parametrize(
    "call",
    [
        ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "obs-msg", "labelIds": ["Label_1"]}),
        ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"}),
        ToolCall(NOTION_CREATE_PAGES, {"parent": {"page_id": ROOT}, "pages": []}),
    ],
)
def test_news_context_rejects_writes(call: ToolCall) -> None:
    decision = _filter().decide(call, _news())

    assert decision.allow is False
    assert decision.rule == "context"


@pytest.mark.parametrize("name", ["WebSearch", "WebFetch"])
def test_web_tools_are_rejected_in_chat(name: str) -> None:
    decision = _filter().decide(ToolCall(name, {"query": "x"}), _chat())

    assert decision.allow is False
    assert decision.rule == "context"


@pytest.mark.parametrize("name", ["WebSearch", "WebFetch"])
def test_web_tools_are_allowed_in_the_news_context(name: str) -> None:
    assert _filter().decide(ToolCall(name, {"query": "x"}), _news()).allow is True


def test_web_tools_are_allowed_in_exact_only_when_identical() -> None:
    call = ToolCall("WebSearch", {"query": "x"})

    assert _filter().decide(call, _exact(call)).allow is True


# ---- reads in both profiles ----------------------------------------------------


READS = [
    name
    for name, spec in CATALOG.items()
    if spec.kind is Kind.READ and spec.capability is not Capability.NEWS
]


@pytest.mark.parametrize("profile", ["staging", "production"])
@pytest.mark.parametrize("name", READS)
def test_reads_are_allowed_in_both_profiles_without_releases(name: str, profile: Profile) -> None:
    decision = _filter().decide(ToolCall(name, {}), _chat(profile))

    assert decision.allow is True
    assert decision.rule == "allow"


# ---- layer 4: guards ----------------------------------------------------------


def test_deleting_notion_pages_in_chat_is_rejected_by_the_guard() -> None:
    call = ToolCall(NOTION_DELETE_PAGES, {"page_ids": [OBS_NOTION]})

    decision = _filter().decide(call, _chat())

    assert decision.allow is False
    assert decision.rule == "guard"


def test_deleting_notion_databases_in_chat_is_rejected_by_the_guard() -> None:
    call = ToolCall(NOTION_DELETE_DATABASES, {"database_ids": [OBS_NOTION]})

    assert _filter().decide(call, _chat()).rule == "guard"


def test_deleting_pages_with_the_identical_exact_call_is_allowed() -> None:
    call = ToolCall(NOTION_DELETE_PAGES, {"page_ids": [OBS_NOTION]})

    assert _filter().decide(call, _exact(call)).allow is True


def test_inviting_attendees_in_chat_is_rejected() -> None:
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal", "attendees": ["a@b.c"]})

    decision = _filter().decide(call, _chat())

    assert decision.rule == "guard"


def test_inviting_attendees_with_the_identical_exact_call_is_allowed() -> None:
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal", "attendees": ["a@b.c"]})

    assert _filter().decide(call, _exact(call)).allow is True


@pytest.mark.parametrize("label", ["SPAM", "TRASH", "DRAFT", "SENT"])
def test_system_labels_are_rejected_in_chat(label: str) -> None:
    call = ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "obs-msg", "labelIds": [label]})

    assert _filter().decide(call, _chat()).rule == "guard"


def test_create_pages_with_memory_parent_is_rejected() -> None:
    call = ToolCall(NOTION_CREATE_PAGES, {"parent": "memory", "pages": []})

    assert (
        _filter(releases=_releases(Capability.TODOS_NOTION)).decide(call, _chat("production")).rule
        == "guard"
    )


def test_create_pages_with_a_skill_page_is_rejected() -> None:
    call = ToolCall(
        NOTION_CREATE_PAGES, {"parent": {"page_id": ROOT}, "pages": [{"is_skill": True}]}
    )

    assert _filter().decide(call, _chat()).rule == "guard"


def test_create_pages_in_draft_mode_is_rejected_in_staging() -> None:
    call = ToolCall(NOTION_CREATE_PAGES, {"creation_mode": "draft", "pages": [{"content": "x"}]})

    decision = _filter().decide(call, _chat())

    assert decision.allow is False
    assert decision.rule == "profile"


# ---- delete_event (own events only) -------------------------------------------


def test_deleting_an_event_jarvis_created_is_allowed_in_staging() -> None:
    call = ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "sandbox-cal", "eventId": "evt-own"})

    assert _filter().decide(call, _chat()).allow is True


def test_deleting_someone_elses_event_is_rejected() -> None:
    call = ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "sandbox-cal", "eventId": "evt-other"})

    decision = _filter().decide(call, _chat())

    assert decision.allow is False
    assert decision.rule == "guard"


def test_deleting_an_own_event_in_production_needs_the_calendar_release() -> None:
    call = ToolCall(CALENDAR_DELETE_EVENT, {"eventId": "evt-own"})

    assert _filter().decide(call, _chat("production")).rule == "profile"
    assert (
        _filter(releases=_releases(Capability.CALENDAR)).decide(call, _chat("production")).allow
        is True
    )


# ---- layer 5: data profile, per write (matrix) ----------------------------------

CATEGORIES = ("sandbox", "observed", "outside", "invalid")
INVALID = "not-an-id"


def _notion_destinations() -> dict[str, str | None]:
    return {"sandbox": ROOT, "observed": OBS_NOTION, "outside": OUT_NOTION, "invalid": INVALID}


def _gmail_message_destinations() -> dict[str, str | None]:
    return {"sandbox": None, "observed": "obs-msg", "outside": "out-msg", "invalid": ""}


def _gmail_thread_destinations() -> dict[str, str | None]:
    return {"sandbox": None, "observed": "obs-thr", "outside": "out-thr", "invalid": ""}


def _calendar_destinations() -> dict[str, str | None]:
    return {"sandbox": "sandbox-cal", "observed": None, "outside": "personal-cal", "invalid": ""}


def _label_destinations() -> dict[str, str | None]:
    return {
        "sandbox": "jarvis-test/proyecto",
        "observed": None,
        "outside": "Personal",
        "invalid": "",
    }


Builder = Callable[[str], dict[str, Any]]

# (tool, builder from one destination value, destinations per category, capability)
WRITE_MATRIX: list[tuple[str, Builder, dict[str, str | None], Capability]] = [
    (
        GMAIL_PREFIX + "label_message",
        lambda d: {"messageId": d, "labelIds": ["Label_1"]},
        _gmail_message_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "unlabel_message",
        lambda d: {"messageId": d, "labelIds": ["Label_1"]},
        _gmail_message_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "label_thread",
        lambda d: {"threadId": d, "labelIds": ["Label_1"]},
        _gmail_thread_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "unlabel_thread",
        lambda d: {"threadId": d, "labelIds": ["Label_1"]},
        _gmail_thread_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "update_message_labels",
        lambda d: {"messageId": d, "addLabelIds": ["Label_1"]},
        _gmail_message_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "trash_message",
        lambda d: {"messageId": d},
        _gmail_message_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "untrash_message",
        lambda d: {"messageId": d},
        _gmail_message_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "trash_thread",
        lambda d: {"threadId": d},
        _gmail_thread_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "untrash_thread",
        lambda d: {"threadId": d},
        _gmail_thread_destinations(),
        Capability.MAIL,
    ),
    (
        GMAIL_PREFIX + "create_label",
        lambda d: {"displayName": d},
        _label_destinations(),
        Capability.MAIL,
    ),
    (
        CALENDAR_CREATE_EVENT,
        lambda d: {"calendarId": d, "summary": "x"},
        _calendar_destinations(),
        Capability.CALENDAR,
    ),
    (
        "mcp__claude_ai_Google_Calendar__update_event",
        lambda d: {"calendarId": d, "eventId": "evt-1", "summary": "Renamed"},
        _calendar_destinations(),
        Capability.CALENDAR,
    ),
    (
        "mcp__claude_ai_Google_Calendar__delete_event",
        lambda d: {"calendarId": d, "eventId": "evt-own"},
        _calendar_destinations(),
        Capability.CALENDAR,
    ),
    (
        NOTION_CREATE_PAGES,
        lambda d: {"parent": {"page_id": d}, "pages": [{"content": "x"}]},
        _notion_destinations(),
        Capability.TODOS_NOTION,
    ),
    (
        NOTION_PREFIX + "notion-update-page",
        lambda d: {"page_id": d, "command": "replace_content"},
        _notion_destinations(),
        Capability.TODOS_NOTION,
    ),
    (
        NOTION_PREFIX + "notion-create-database",
        lambda d: {"parent": {"page_id": d}},
        _notion_destinations(),
        Capability.TODOS_NOTION,
    ),
    (
        NOTION_PREFIX + "notion-update-data-source",
        lambda d: {"data_source_id": d, "statements": "ADD COLUMN x TEXT"},
        _notion_destinations(),
        Capability.TODOS_NOTION,
    ),
    (
        NOTION_PREFIX + "notion-move-pages",
        lambda d: {"page_or_database_ids": [d], "new_parent": {"page_id": ROOT}},
        _notion_destinations(),
        Capability.TODOS_NOTION,
    ),
    (
        NOTION_PREFIX + "notion-restore-pages",
        lambda d: {"page_ids": [d]},
        _notion_destinations(),
        Capability.TODOS_NOTION,
    ),
]


def _case_id(tool: str, category: str, profile: str, released: bool) -> str:
    state = "released" if released else "locked"
    return f"{tool.rsplit('__', 1)[-1]}-{category}-{profile}-{state}"


def _matrix_cases() -> list[Any]:
    cases: list[Any] = []
    for tool, builder, destinations, capability in WRITE_MATRIX:
        for category in CATEGORIES:
            value = destinations[category]
            if value is None:
                continue
            for profile in ("staging", "production"):
                for released in (True, False):
                    cases.append(
                        pytest.param(
                            tool,
                            builder,
                            value,
                            category,
                            profile,
                            released,
                            capability,
                            id=_case_id(tool, category, profile, released),
                        )
                    )
    return cases


def _expected_allow(category: str, profile: str, released: bool, capability: Capability) -> bool:
    if profile == "staging":
        return category in ("sandbox", "observed")
    if not released or category == "invalid":
        return False
    if capability is Capability.MAIL:
        # D-079: production Gmail writes need an open triage pass that observed the message, and
        # this matrix opens none. The admitted writes are tested in test_mail_production.py.
        return False
    if capability is Capability.CALENDAR:
        # D-070: production calendar writes go to the primary calendar only, and no category of
        # this matrix is the primary calendar (see the D-070 tests above).
        return False
    if capability is Capability.TODOS_NOTION:
        # Production Notion writes stay inside the Jarvis page tree (D-064).
        return category in ("sandbox", "observed")
    return True


@pytest.mark.parametrize(
    ("tool", "builder", "value", "category", "profile", "released", "capability"), _matrix_cases()
)
def test_write_matrix(
    tool: str,
    builder: Callable[[str], dict[str, Any]],
    value: str,
    category: str,
    profile: Profile,
    released: bool,
    capability: Capability,
) -> None:
    call = ToolCall(tool, builder(value))
    tool_filter = _filter(releases=_releases(capability if released else None))
    context = FilterContext(Context.CHAT, profile, None)

    decision = tool_filter.decide(call, context)

    expected = _expected_allow(category, profile, released, capability)
    assert decision.allow is expected, decision.reason


def test_a_write_with_no_destination_is_rejected_in_staging() -> None:
    call = ToolCall(NOTION_PREFIX + "notion-restore-pages", {})

    decision = _filter().decide(call, _chat())

    assert decision.rule == "profile"


def test_production_release_only_covers_its_own_capability() -> None:
    call = ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": "x", "labelIds": ["Label_1"]})

    decision = _filter(releases=_releases(Capability.CALENDAR)).decide(call, _chat("production"))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_staging_ignores_releases_for_writes_inside_the_sandbox() -> None:
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"})

    assert _filter(releases=Releases()).decide(call, _chat("staging")).allow is True


def test_without_a_sandbox_every_staging_write_is_rejected_unless_observed() -> None:
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"})

    decision = _filter(sandbox=None).decide(call, _chat())

    assert decision.rule == "profile"


def test_a_write_tool_without_a_destination_extractor_is_rejected() -> None:
    catalog = {"Fake__write": ToolSpec("Fake__write", Capability.MAIL, Kind.WRITE)}
    tool_filter = _filter(catalog=catalog)

    assert tool_filter.decide(ToolCall("Fake__write", {}), _chat("staging")).rule == "profile"
    assert tool_filter.decide(ToolCall("Fake__write", {}), _chat("production")).rule == "profile"


def test_production_rejects_a_write_whose_destination_cannot_be_read() -> None:
    # Deny by default: an unreadable destination is rejected in both profiles (plan §5 says
    # staging only; this is the stricter reading of the NFR "deny-by-default").
    call = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": ""})
    releases = _releases(Capability.CALENDAR)

    decision = _filter(releases=releases).decide(call, _chat("production"))

    assert decision.allow is False
    assert decision.rule == "profile"


# ---- internal errors reject --------------------------------------------------


def _explode(input: Mapping[str, Any]) -> Any:
    raise RuntimeError("boom")


def test_an_extractor_failure_rejects_with_internal_error() -> None:
    catalog = {
        "Fake__write": ToolSpec("Fake__write", Capability.MAIL, Kind.WRITE, targets=_explode)
    }

    decision = _filter(catalog=catalog).decide(ToolCall("Fake__write", {}), _chat("production"))

    assert decision == Decision(False, decision.reason, "internal_error")


def test_a_guard_failure_rejects_with_internal_error() -> None:
    def broken_guard(
        input: Mapping[str, Any], context: FilterContext, owned: Any
    ) -> Decision | None:
        raise RuntimeError("boom")

    catalog = {
        "Fake__read": ToolSpec("Fake__read", Capability.MAIL, Kind.READ, guard=broken_guard),
    }

    decision = _filter(catalog=catalog).decide(ToolCall("Fake__read", {}), _chat())

    assert decision.allow is False
    assert decision.rule == "internal_error"


def test_an_ownership_failure_rejects_with_internal_error() -> None:
    def broken_owned(calendar: str | None, event_id: str) -> bool:
        raise OSError("store unavailable")

    tool_filter = ToolFilter(
        catalog=CATALOG,
        releases=Releases(),
        provenance=Provenance(SANDBOX, FakeObserved(())),
        jarvis_created_events=broken_owned,
    )
    call = ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "sandbox-cal", "eventId": "evt-own"})

    decision = tool_filter.decide(call, _chat())

    assert decision.allow is False
    assert decision.rule == "internal_error"


# ---- reasons never echo input values (D-050, D-051) -------------------------


def _exact_for(value: str) -> FilterContext:
    return FilterContext(
        Context.EXACT,
        "staging",
        ExactBudget([ToolCall(NOTION_PREFIX + "notion-fetch", {"id": value})]),
    )


def _sentinel_cases() -> list[tuple[ToolCall, FilterContext | None]]:
    return [
        (ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": SENTINEL}), None),
        (
            ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "personal", "attendees": [SENTINEL]}),
            None,
        ),
        (ToolCall(CALENDAR_DELETE_EVENT, {"calendarId": "sandbox-cal", "eventId": SENTINEL}), None),
        (
            ToolCall(GMAIL_LABEL_MESSAGE, {"messageId": SENTINEL, "labelIds": [SENTINEL, "TRASH"]}),
            None,
        ),
        (ToolCall(GMAIL_PREFIX + "trash_message", {"messageId": SENTINEL}), None),
        (ToolCall(NOTION_CREATE_PAGES, {"parent": {"page_id": SENTINEL}}), None),
        (ToolCall(NOTION_CREATE_PAGES, {"parent": SENTINEL, "pages": []}), None),
        (ToolCall(NOTION_DELETE_PAGES, {"page_ids": [SENTINEL]}), None),
        (ToolCall("Bash", {"command": SENTINEL}), None),
        (ToolCall(NOTION_PREFIX + "notion-search", {"query": SENTINEL}), _exact_for(SENTINEL)),
    ]


@pytest.mark.parametrize(("call", "context"), _sentinel_cases())
@pytest.mark.parametrize("profile", ["staging", "production"])
def test_reason_never_echoes_input_values(
    call: ToolCall, context: FilterContext | None, profile: Profile
) -> None:
    tool_filter = _filter()
    ctx = context or FilterContext(Context.CHAT, profile, None)

    decision = tool_filter.decide(call, ctx)

    assert SENTINEL not in decision.reason
    assert decision.reason.isascii()


# ---- deny-by-default branches -------------------------------------------------


def test_a_write_whose_extractor_returns_no_destinations_is_rejected() -> None:
    catalog = {
        "Fake__write": ToolSpec(
            "Fake__write", Capability.MAIL, Kind.WRITE, targets=lambda input: []
        )
    }

    assert (
        _filter(catalog=catalog).decide(ToolCall("Fake__write", {}), _chat("staging")).rule
        == "profile"
    )
    assert (
        _filter(catalog=catalog).decide(ToolCall("Fake__write", {}), _chat("production")).rule
        == "profile"
    )


def test_a_write_in_a_capability_without_a_release_is_rejected_in_production() -> None:
    catalog = {
        "Fake__write": ToolSpec(
            "Fake__write",
            Capability.SYSTEM,
            Kind.WRITE,
            targets=lambda input: [],
        )
    }
    releases = _releases(Capability.TODOS_NOTION)

    decision = _filter(releases=releases, catalog=catalog).decide(
        ToolCall("Fake__write", {}), _chat("production")
    )

    assert decision.allow is False


# ---- ToolSearch in exact (D-061) -------------------------------------------------

_FETCH = "mcp__claude_ai_Notion__notion-fetch"
_UPDATE = "mcp__claude_ai_Notion__notion-update-page"


def _exact_listing(*calls: ToolCall) -> FilterContext:
    return FilterContext(Context.EXACT, "staging", ExactBudget(list(calls)))


def test_exact_tool_search_select_of_listed_names_is_allowed_without_spending_quota() -> None:
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})
    context = _exact_listing(update)

    decision = _filter().decide(ToolCall("ToolSearch", {"query": f"select:{_UPDATE}"}), context)

    assert decision.allow is True
    assert context.exact_budget is not None
    assert context.exact_budget.has(update) is True


def test_exact_tool_search_select_may_name_several_listed_tools() -> None:
    fetch = ToolCall(_FETCH, {"id": "a" * 32})
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})

    decision = _filter().decide(
        ToolCall("ToolSearch", {"query": f"select:{_FETCH},{_UPDATE}"}),
        _exact_listing(fetch, update),
    )

    assert decision.allow is True


def test_exact_tool_search_select_of_a_name_outside_the_batch_is_rejected() -> None:
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})

    decision = _filter().decide(
        ToolCall("ToolSearch", {"query": f"select:{_FETCH}"}), _exact_listing(update)
    )

    assert (decision.allow, decision.rule) == (False, "context")


def test_exact_tool_search_with_a_keyword_query_is_rejected() -> None:
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})

    decision = _filter().decide(
        ToolCall("ToolSearch", {"query": "notion update"}), _exact_listing(update)
    )

    assert (decision.allow, decision.rule) == (False, "context")


def test_exact_tool_search_with_an_empty_select_is_rejected() -> None:
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})

    decision = _filter().decide(
        ToolCall("ToolSearch", {"query": "select:"}), _exact_listing(update)
    )

    assert (decision.allow, decision.rule) == (False, "context")


def test_exact_tool_search_with_max_results_is_allowed() -> None:
    # The real model sends max_results with the select query (staging smoke of feature 5).
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})

    decision = _filter().decide(
        ToolCall("ToolSearch", {"query": f"select:{_UPDATE}", "max_results": 5}),
        _exact_listing(update),
    )

    assert decision.allow is True


def test_exact_tool_search_with_a_non_integer_max_results_is_rejected() -> None:
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})

    decision = _filter().decide(
        ToolCall("ToolSearch", {"query": f"select:{_UPDATE}", "max_results": "5"}),
        _exact_listing(update),
    )

    assert (decision.allow, decision.rule) == (False, "context")


def test_exact_tool_search_with_other_extra_input_is_rejected() -> None:
    update = ToolCall(_UPDATE, {"page_id": "a" * 32, "command": "update_properties"})

    decision = _filter().decide(
        ToolCall("ToolSearch", {"query": f"select:{_UPDATE}", "extra": True}),
        _exact_listing(update),
    )

    assert (decision.allow, decision.rule) == (False, "context")


def test_tool_search_keeps_working_in_chat_and_news() -> None:
    assert _filter().decide(ToolCall("ToolSearch", {"query": "notion"}), _chat()).allow is True
    assert _filter().decide(ToolCall("ToolSearch", {"query": "notion"}), _news()).allow is True


# ---- calendar edits (D-068, D-070) ---------------------------------------------

UPDATE = "mcp__claude_ai_Google_Calendar__update_event"
FULL = EventPhoto(fields=FULL_FIELDS)


def _update(**changes: Any) -> ToolCall:
    return ToolCall(UPDATE, {"calendarId": "sandbox-cal", "eventId": "evt-1", **changes})


def _lookup(photo: EventPhoto | None) -> EventPhotoLookup:
    return lambda _calendar, _event_id: photo


def test_edit_without_a_photo_is_rejected_and_says_to_read_the_event_first() -> None:
    decision = _filter(photos=_lookup(None)).decide(_update(summary="Renamed"), _chat())

    assert decision.allow is False
    assert decision.rule == "guard"
    assert "get_event" in decision.reason


def test_edit_with_a_photo_is_allowed_in_staging_on_the_sandbox() -> None:
    decision = _filter(photos=_lookup(FULL)).decide(_update(summary="Renamed"), _chat())

    assert decision.allow is True


def test_edit_of_a_field_outside_the_allow_list_is_rejected_even_with_a_photo() -> None:
    decision = _filter(photos=_lookup(FULL)).decide(_update(addGoogleMeetUrl=True), _chat())

    assert decision.allow is False
    assert decision.rule == "guard"


def test_edit_of_a_recurring_master_is_rejected() -> None:
    series = EventPhoto(fields=FULL.fields, series=True)

    decision = _filter(photos=_lookup(series)).decide(_update(summary="Renamed"), _chat())

    assert decision.allow is False
    assert decision.rule == "guard"


def test_edit_of_a_field_the_photo_does_not_know_is_rejected() -> None:
    cached = EventPhoto(fields={k: v for k, v in FULL.fields.items() if k != "description"})

    decision = _filter(photos=_lookup(cached)).decide(_update(description="New agenda"), _chat())

    assert decision.allow is False
    assert decision.rule == "guard"


def test_time_edit_needs_the_whole_time_block_in_the_photo() -> None:
    cached = EventPhoto(fields={"summary": "x", "startTime": "a"})

    decision = _filter(photos=_lookup(cached)).decide(_update(startTime="b"), _chat())

    assert decision.allow is False


def test_production_edit_on_the_primary_calendar_is_allowed_when_released() -> None:
    tool_filter = _filter(releases=_releases(Capability.CALENDAR), photos=_lookup(FULL))
    for calendar in ("primary", None):
        call = ToolCall(UPDATE, {"eventId": "evt-1", "summary": "Renamed"})
        if calendar is not None:
            call = ToolCall(UPDATE, {"calendarId": calendar, "eventId": "evt-1", "summary": "x"})

        decision = tool_filter.decide(call, _chat("production"))

        assert decision.allow is True, decision.reason


def test_production_edit_with_an_explicit_calendar_is_rejected_even_if_it_is_the_principal() -> (
    None
):
    tool_filter = _filter(releases=_releases(Capability.CALENDAR), photos=_lookup(FULL))

    decision = tool_filter.decide(
        ToolCall(UPDATE, {"calendarId": "owner@example.com", "eventId": "evt-1", "summary": "x"}),
        _chat("production"),
    )

    assert decision.allow is False
    assert decision.rule == "profile"


def test_production_create_on_a_shared_calendar_is_rejected_when_released() -> None:
    tool_filter = _filter(releases=_releases(Capability.CALENDAR))

    decision = tool_filter.decide(
        ToolCall(
            CALENDAR_CREATE_EVENT,
            {"calendarId": "shared@group.calendar.google.com", "summary": "x"},
        ),
        _chat("production"),
    )

    assert decision.allow is False
    assert decision.rule == "profile"


def test_production_delete_on_the_primary_calendar_is_allowed_when_released() -> None:
    tool_filter = _filter(releases=_releases(Capability.CALENDAR))

    decision = tool_filter.decide(
        ToolCall(CALENDAR_DELETE_EVENT, {"eventId": "evt-own"}), _chat("production")
    )

    assert decision.allow is True


def test_staging_rejects_an_edit_outside_the_sandbox() -> None:
    decision = _filter(photos=_lookup(FULL)).decide(
        ToolCall(UPDATE, {"calendarId": "personal-cal", "eventId": "evt-1", "summary": "x"}),
        _chat(),
    )

    assert decision.allow is False
    assert decision.rule == "profile"


# ---- event proposals (D-052): the creation's destination rules, applied when proposed ----------

PROPOSAL = {
    "summary": "Team sync",
    "startTime": "2026-12-23T10:00:00-06:00",
    "endTime": "2026-12-23T10:30:00-06:00",
    "attendees": [{"email": "ana@example.com"}],
}


def test_proposal_on_the_sandbox_calendar_is_allowed_in_staging() -> None:
    call = ToolCall(EVENT_PROPOSE, {**PROPOSAL, "calendarId": "sandbox-cal"})

    assert _filter().decide(call, _chat()).allow is True


def test_proposal_outside_the_staging_sandbox_is_rejected_when_proposed() -> None:
    call = ToolCall(EVENT_PROPOSE, {**PROPOSAL, "calendarId": "personal-cal"})

    decision = _filter().decide(call, _chat())

    assert decision.allow is False
    assert decision.rule == "profile"


def test_proposal_without_calendar_id_is_rejected_in_staging() -> None:
    call = ToolCall(EVENT_PROPOSE, PROPOSAL)

    assert _filter().decide(call, _chat()).allow is False


def test_proposal_in_production_without_the_calendar_release_is_rejected() -> None:
    call = ToolCall(EVENT_PROPOSE, PROPOSAL)

    decision = _filter().decide(call, _chat("production"))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_proposal_in_production_with_the_release_goes_to_the_primary_calendar_only() -> None:
    primary = ToolCall(EVENT_PROPOSE, PROPOSAL)
    other = ToolCall(EVENT_PROPOSE, {**PROPOSAL, "calendarId": "personal-cal"})
    filter_ = _filter(_releases(Capability.CALENDAR))

    assert filter_.decide(primary, _chat("production")).allow is True
    assert filter_.decide(other, _chat("production")).allow is False


def test_proposal_without_guests_is_rejected_by_the_guard() -> None:
    call = ToolCall(EVENT_PROPOSE, {**PROPOSAL, "attendees": []})

    decision = _filter().decide(call, _chat())

    assert decision.allow is False
    assert decision.rule == "guard"


def test_proposal_is_not_allowed_in_the_news_context() -> None:
    call = ToolCall(EVENT_PROPOSE, {**PROPOSAL, "calendarId": "sandbox-cal"})

    assert _filter().decide(call, _news()).allow is False


def test_direct_create_with_a_field_outside_the_allow_list_is_rejected() -> None:
    call = ToolCall(
        CALENDAR_CREATE_EVENT,
        {"calendarId": "sandbox-cal", "summary": "x", "recurrence": ["RRULE:FREQ=DAILY"]},
    )

    decision = _filter().decide(call, _chat())

    assert decision.allow is False
    assert decision.rule == "guard"


def test_exact_create_with_a_field_outside_the_allow_list_is_rejected() -> None:
    call = ToolCall(
        CALENDAR_CREATE_EVENT,
        {"calendarId": "sandbox-cal", "summary": "x", "visibility": "private"},
    )

    assert _filter().decide(call, _exact(call)).allow is False
