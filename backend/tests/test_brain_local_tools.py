"""Local tools of the brain (D-056): names, injected handlers, failures, and the server."""

import logging
from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool

from jarvis.brain.local_tools import (
    LocalHandlers,
    build_jarvis_server,
    build_local_tools,
    stub_handlers,
)
from jarvis.tools.names import LOCAL_TOOL_NAMES

SENTINEL = "SENTINEL-2a7c1e"


def _by_name(handlers: LocalHandlers | None = None) -> dict[str, SdkMcpTool[Any]]:
    return {tool.name: tool for tool in build_local_tools(handlers)}


def test_the_server_exposes_exactly_the_declared_local_tools() -> None:
    names = sorted(f"mcp__jarvis__{tool.name}" for tool in build_local_tools())

    assert names == sorted(LOCAL_TOOL_NAMES)


async def test_stub_handlers_answer_with_a_fixed_stub_result() -> None:
    tool = _by_name()["todos_list"]

    result = await tool.handler({})

    assert result["content"][0]["type"] == "text"
    assert '"stub": true' in result["content"][0]["text"]
    assert "is_error" not in result


async def test_an_injected_handler_replaces_the_stub() -> None:
    async def todos_list(_arguments: dict[str, object]) -> object:
        return {"todos": [{"id": "t-1"}]}

    tool = _by_name({"todos_list": todos_list})["todos_list"]

    result = await tool.handler({})

    assert result["content"][0]["text"] == '{"todos": [{"id": "t-1"}]}'


async def test_the_handler_receives_the_arguments_of_the_call() -> None:
    received: list[dict[str, object]] = []

    async def project_create(arguments: dict[str, object]) -> object:
        received.append(arguments)
        return {"ok": True}

    tool = _by_name({"project_create": project_create})["project_create"]

    await tool.handler({"name": "Home"})

    assert received == [{"name": "Home"}]


async def test_a_failing_handler_becomes_an_error_result_and_logs_no_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def todo_set_status(_arguments: dict[str, object]) -> object:
        raise RuntimeError(SENTINEL)

    tool = _by_name({"todo_set_status": todo_set_status})["todo_set_status"]
    caplog.set_level(logging.WARNING, logger="jarvis.brain")

    result = await tool.handler({"todo_id": "t-1"})

    assert result["is_error"] is True
    assert SENTINEL not in result["content"][0]["text"]
    assert SENTINEL not in caplog.text
    assert caplog.records[-1].__dict__["reason"] == "RuntimeError"


def test_a_handler_for_an_unknown_tool_is_refused() -> None:
    async def nope(_arguments: dict[str, object]) -> object:
        return {}

    with pytest.raises(ValueError):
        build_local_tools({"shell_run": nope})


def test_every_build_gets_a_new_server_instance() -> None:
    first = build_jarvis_server()
    second = build_jarvis_server()

    assert first["name"] == "jarvis"
    assert first["type"] == "sdk"
    assert first["instance"] is not second["instance"]


def test_stub_handlers_cover_every_local_tool() -> None:
    assert sorted(stub_handlers()) == sorted(
        name.removeprefix("mcp__jarvis__") for name in LOCAL_TOOL_NAMES
    )
