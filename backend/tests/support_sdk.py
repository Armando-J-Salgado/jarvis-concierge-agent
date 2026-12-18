"""A scripted stand-in for ``ClaudeSDKClient``: records calls and replays messages.

The script receives the client and the prompt, may call the hooks and the permission callback
the way the CLI would (``call_hook``, ``ask_permission``), and returns the messages to yield.
Nothing here starts the Claude Code subprocess.
"""

from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable
from typing import Any, cast

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    Message,
    PermissionResult,
    RateLimitEvent,
    RateLimitInfo,
    ResultMessage,
    TextBlock,
    ToolPermissionContext,
)
from claude_agent_sdk.types import HookEvent, HookInput

Script = Callable[["ScriptedClient", str], Awaitable[list[Message]]]


class ScriptedClient:
    def __init__(
        self,
        options: ClaudeAgentOptions,
        script: Script | None = None,
        *,
        fail_connect: bool = False,
    ) -> None:
        self.options = options
        self._script = script
        self._fail_connect = fail_connect
        self._pending: list[Message] = []
        self.connected = False
        self.disconnected = False
        self.queries: list[str] = []
        self.models: list[str | None] = []

    async def connect(self, prompt: str | AsyncIterable[dict[str, Any]] | None = None) -> None:
        if self._fail_connect:
            raise RuntimeError("cannot start the subprocess")
        self.connected = True

    async def query(
        self, prompt: str | AsyncIterable[dict[str, Any]], session_id: str = "default"
    ) -> None:
        assert isinstance(prompt, str)
        self.queries.append(prompt)
        self._pending = await self._script(self, prompt) if self._script is not None else []

    async def receive_response(self) -> AsyncIterator[Message]:
        for message in self._pending:
            yield message
            if isinstance(message, ResultMessage):
                return

    async def set_model(self, model: str | None = None) -> None:
        self.models.append(model)

    async def disconnect(self) -> None:
        self.disconnected = True

    async def call_hook(
        self,
        event: HookEvent,
        tool_name: str,
        tool_input: dict[str, Any],
        tool_response: Any = None,
        tool_use_id: str = "tool-1",
    ) -> dict[str, Any]:
        """Run the first hook registered for ``event`` the way the CLI would."""
        hooks = self.options.hooks or {}
        hook = hooks[event][0].hooks[0]
        payload: dict[str, Any] = {
            "hook_event_name": event,
            "tool_name": tool_name,
            "tool_input": tool_input,
            "session_id": "sess-1",
            "transcript_path": "",
            "cwd": "",
            "tool_use_id": tool_use_id,
        }
        if event == "PostToolUse":
            payload["tool_response"] = tool_response
        if event == "PostToolUseFailure":
            payload["error"] = "the connector refused the call"
        output = await hook(cast(HookInput, payload), tool_use_id, {"signal": None})
        return dict(output)

    async def ask_permission(self, tool_name: str, tool_input: dict[str, Any]) -> PermissionResult:
        """Call the ``can_use_tool`` callback, as the CLI does when a call reaches it."""
        callback = self.options.can_use_tool
        assert callback is not None
        return await callback(tool_name, tool_input, ToolPermissionContext())


def assistant_text(text: str) -> AssistantMessage:
    return AssistantMessage(content=[TextBlock(text=text)], model="claude-sonnet")


def result(session_id: str = "sess-1", *, is_error: bool = False) -> ResultMessage:
    return ResultMessage(
        subtype="error_during_execution" if is_error else "success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=is_error,
        num_turns=1,
        session_id=session_id,
    )


def rate_limit(five_hour: float = 0.16, seven_day: float = 0.04) -> RateLimitEvent:
    raw: dict[str, Any] = {
        "unifiedWindows": {
            "five_hour": {"utilization": five_hour, "resetsAt": 1797221400},
            "seven_day": {"utilization": seven_day, "resetsAt": 1797642000},
        }
    }
    info = RateLimitInfo(status="allowed", raw=raw)
    return RateLimitEvent(rate_limit_info=info, uuid="uuid-1", session_id="sess-1")
