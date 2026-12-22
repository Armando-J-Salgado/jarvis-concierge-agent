"""Jarvis local tools in the filter (D-056, D-041): they pass the same layers as any tool.

They are catalogued as TODOS_NOTION (so production needs that release), their destinations are
``local`` targets (inside the sandbox in staging), and an uncatalogued ``mcp__jarvis__`` name is
rejected like any other unknown tool.
"""

from datetime import date

import pytest

from jarvis.config.schemas import Capabilities, CapabilityRelease, Releases, Sandbox
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, FilterContext, Profile, Target, ToolCall
from jarvis.tools.names import (
    LOCAL_PREFIX,
    PROJECT_CREATE,
    PROJECT_FINISH,
    TODO_SET_STATUS,
    TODOS_LIST,
    TODOS_REFRESH,
)
from jarvis.tools.provenance import Provenance

SANDBOX = Sandbox(notion_root="01234567-89ab-cdef-0123-456789abcdef", gmail_label="jarvis-test")


class _Observed:
    def add(self, resource_type: str, resource_id: str, source_tool: str) -> bool:
        return True

    def has(self, resource_type: str, resource_id: str) -> bool:
        return False


def _filter(releases: Releases | None = None) -> ToolFilter:
    return ToolFilter(
        catalog=CATALOG,
        releases=releases or Releases(),
        provenance=Provenance(SANDBOX, _Observed()),
        jarvis_created_events=lambda _calendar, _event_id: False,
    )


def _todos_released() -> Releases:
    release = CapabilityRelease(released=True, date=date(2026, 12, 17), decision="D-028")
    return Releases(capabilities=Capabilities(todos_notion=release))


def _chat(profile: Profile = "staging") -> FilterContext:
    return FilterContext(Context.CHAT, profile, None)


def test_local_names_share_the_jarvis_prefix() -> None:
    assert LOCAL_PREFIX == "mcp__jarvis__"
    assert TODOS_LIST == "mcp__jarvis__todos_list"
    assert PROJECT_FINISH == "mcp__jarvis__project_finish"


@pytest.mark.parametrize(
    "name",
    [TODOS_LIST, TODO_SET_STATUS, TODOS_REFRESH, PROJECT_CREATE, PROJECT_FINISH],
)
def test_every_local_tool_is_catalogued_as_todos_notion(name: str) -> None:
    assert CATALOG[name].capability.value == "todos_notion"


def test_the_local_read_is_allowed_in_chat() -> None:
    decision = _filter().decide(ToolCall(TODOS_LIST, {}), _chat())

    assert decision.allow is True


def test_refresh_only_schedules_a_read_so_production_without_release_allows_it() -> None:
    # "What is on my agenda today" must be able to refresh the cache (D-057, plan § 6).
    decision = _filter().decide(ToolCall(TODOS_REFRESH, {}), _chat("production"))

    assert decision.allow is True


def test_a_local_write_is_allowed_in_staging() -> None:
    call = ToolCall(TODO_SET_STATUS, {"todo_id": "todo-1", "status": "Finished"})

    decision = _filter().decide(call, _chat("staging"))

    assert decision.allow is True
    assert decision.rule == "allow"


def test_a_local_write_is_rejected_in_production_without_release() -> None:
    call = ToolCall(TODO_SET_STATUS, {"todo_id": "todo-1", "status": "Finished"})

    decision = _filter().decide(call, _chat("production"))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_a_local_write_is_allowed_in_production_with_todos_released() -> None:
    call = ToolCall(PROJECT_CREATE, {"name": "Home"})

    decision = _filter(releases=_todos_released()).decide(call, _chat("production"))

    assert decision.allow is True


def test_a_local_write_without_its_id_is_rejected_by_the_profile_layer() -> None:
    call = ToolCall(TODO_SET_STATUS, {"status": "Finished"})

    decision = _filter().decide(call, _chat("staging"))

    assert decision.allow is False
    assert decision.rule == "profile"


def test_an_uncatalogued_local_tool_is_rejected() -> None:
    decision = _filter().decide(ToolCall(LOCAL_PREFIX + "shell_run", {}), _chat())

    assert decision.rule == "catalog"


def test_local_targets_are_inside_the_staging_sandbox() -> None:
    provenance = Provenance(SANDBOX, _Observed())

    assert provenance.is_sandbox(Target("local", "todo-1")) is True
    assert provenance.is_sandbox(Target("local", "projects")) is True
