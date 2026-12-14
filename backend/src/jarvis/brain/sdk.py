"""``SdkBrain``: the real brain, on ``ClaudeSDKClient`` with the personal subscription (D-029).

Isolation (D-030, D-042): no setting sources, the runtime skills as a local plugin, and only the
integrated tools of ``INTEGRATED_TOOLS``. The filter is a ``PreToolUse`` hook that always returns
an explicit ``allow`` or ``deny`` (D-031). ``can_use_tool`` denies everything and reports
``rule="safety_net"``: if a call reaches it, the hook did not decide. Prohibitions are also in
``disallowed_tools`` (second layer).

Hooks run inside the SDK's reader, so they report to the order in progress through a queue.
The turn is consumed from a producer task and yielded as ``BrainEvent``s. Nothing in an event
or a log carries tool input or connector responses (D-050). Exact orders (D-049) run on their
own short-lived client, so they do not touch the conversation thread.
"""

import asyncio
import json
import logging
import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from claude_agent_sdk import (
    AssistantMessage,
    CanUseTool,
    ClaudeAgentOptions,
    ClaudeSDKClient,
    HookCallback,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    Message,
    PermissionResult,
    PermissionResultDeny,
    RateLimitEvent,
    ResultMessage,
    TextBlock,
    ToolPermissionContext,
)

from jarvis.brain.base import (
    BrainEvent,
    BrainRequest,
    Done,
    Error,
    Quota,
    Status,
    Text,
    ToolUse,
)
from jarvis.brain.hooks import BRAIN_LOGGER, ToolGate
from jarvis.brain.quota import quota_from_raw
from jarvis.brain.session import ClientLike, SdkSession
from jarvis.config.loader import ProfileConfig
from jarvis.logging_setup import log_tool_event
from jarvis.settings import Settings
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, Decision, FilterContext, ToolCall, deny
from jarvis.tools.prohibitions import PROHIBITED_TOOL_NAMES
from jarvis.tools.provenance import Provenance

# backend/src/jarvis/brain/sdk.py -> backend/
BACKEND_DIR = Path(__file__).resolve().parents[3]
RUNTIME_DIR = BACKEND_DIR / "runtime"
PLUGIN_DIR = RUNTIME_DIR / "plugin"
SYSTEM_PROMPT_FILE = RUNTIME_DIR / "SYSTEM.md"

# Integrated tools the runtime may use (D-042). WebSearch and WebFetch run only in news (filter).
INTEGRATED_TOOLS: tuple[str, ...] = ("ToolSearch", "Skill", "WebSearch", "WebFetch")

SAFETY_REASON = "no hook decision was made for this call"
NO_ORDER_REASON = "no order is being processed"
SESSION_TOOL_FAILED = "could not register the tool result"
_FAILED_TURN = "the brain session was restarted; the order was not completed"
_FAILED_EXACT = "the exact action could not run"
_START_FAILED = "the brain could not start a session"

_PERSONAL_DIRNAME = ".claude-personal"

BrainClientFactory = Callable[[ClaudeAgentOptions], ClientLike]


class _Channel:
    """Where the hooks report: the context of the order in progress and the sink of its events."""

    def __init__(self) -> None:
        self.context: FilterContext | None = None
        self._sink: Callable[[BrainEvent], None] | None = None

    def open(self, context: FilterContext, sink: Callable[[BrainEvent], None]) -> None:
        self.context = context
        self._sink = sink

    def close(self) -> None:
        self.context = None
        self._sink = None

    def emit(self, event: BrainEvent) -> None:
        if self._sink is not None:
            self._sink(event)


class SdkBrain:
    def __init__(
        self,
        settings: Settings,
        tool_filter: ToolFilter,
        provenance: Provenance,
        profile_config: ProfileConfig,
        *,
        client_factory: BrainClientFactory = ClaudeSDKClient,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        # The releases and the sandbox are already inside the filter; the profile config is
        # kept so that the brain can read its profile-specific values later.
        self._settings = settings
        self._profile_config = profile_config
        self._gate = ToolGate(tool_filter, provenance)
        self._factory = client_factory
        self._personal_dir = _personal_profile_dir()
        self._system_append = _system_append(settings.env)
        self._logger = logging.getLogger(BRAIN_LOGGER)
        self._main = _Channel()
        self._session = SdkSession(
            lambda model: self._open(model, self._main),
            idle_seconds=settings.session_idle_minutes * 60,
            clock=clock,
        )
        self._lock = asyncio.Lock()

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        """Process one order. Every failure becomes an ``Error`` event."""
        async with self._lock:
            if request.context is Context.EXACT:
                async for event in self._run_exact(request):
                    yield event
            else:
                async for event in self._run_chat(request):
                    yield event

    async def reset_session(self) -> None:
        await self._session.reset()

    async def aclose(self) -> None:
        await self._session.aclose()

    # ---- orders -------------------------------------------------------------

    async def _run_chat(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        context = FilterContext(
            context=request.context, profile=self._settings.env, exact_call=None
        )
        try:
            client = await self._session.acquire(request.model)
        except Exception:
            yield Error(kind="brain_unavailable", message=_START_FAILED)
            return
        failure = Error(kind="brain_restarted", message=_FAILED_TURN)
        async for event in self._converse(
            client, self._main, context, request.text, failure, self._session.discard
        ):
            yield event

    async def _run_exact(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        call = request.exact_call
        if call is None:  # BrainRequest guarantees it; kept for the type checker.
            yield Error(kind="exact_failed", message=_FAILED_EXACT)
            return
        context = FilterContext(context=Context.EXACT, profile=self._settings.env, exact_call=call)
        channel = _Channel()
        try:
            client = self._open(request.model, channel)
            await client.connect()
        except Exception:
            yield Error(kind="exact_failed", message=_FAILED_EXACT)
            return
        failure = Error(kind="exact_failed", message=_FAILED_EXACT)
        try:
            async for event in self._converse(
                client, channel, context, _exact_instruction(call), failure, None
            ):
                yield event
        finally:
            await _disconnect_quietly(client)

    async def _converse(
        self,
        client: ClientLike,
        channel: _Channel,
        context: FilterContext,
        text: str,
        failure: Error,
        on_failure: Callable[[], Awaitable[None]] | None,
    ) -> AsyncIterator[BrainEvent]:
        """Send ``text`` and yield the turn's events, produced by a task that reads the client."""
        queue: asyncio.Queue[BrainEvent | None] = asyncio.Queue()
        channel.open(context, queue.put_nowait)
        queue.put_nowait(Status(state="thinking"))
        producer = asyncio.create_task(self._produce(client, text, queue, failure, on_failure))
        try:
            while (event := await queue.get()) is not None:
                yield event
        finally:
            channel.close()
            if not producer.done():
                producer.cancel()

    async def _produce(
        self,
        client: ClientLike,
        text: str,
        queue: asyncio.Queue[BrainEvent | None],
        failure: Error,
        on_failure: Callable[[], Awaitable[None]] | None,
    ) -> None:
        try:
            await client.query(text)
            async for message in client.receive_response():
                for event in _translate(message):
                    queue.put_nowait(event)
        except Exception as exc:
            self._logger.warning(
                "brain turn failed",
                extra={"event": "brain", "reason": type(exc).__name__},
            )
            queue.put_nowait(failure)
            if on_failure is not None:
                await on_failure()
        finally:
            queue.put_nowait(None)

    # ---- client and options --------------------------------------------------

    def _open(self, model: str, channel: _Channel) -> ClientLike:
        return self._factory(self._options(model, channel))

    def _options(self, model: str, channel: _Channel) -> ClaudeAgentOptions:
        return ClaudeAgentOptions(
            setting_sources=[],
            plugins=[{"type": "local", "path": str(PLUGIN_DIR)}],
            cwd=str(RUNTIME_DIR),
            env={"CLAUDE_CONFIG_DIR": str(self._personal_dir)},
            model=model,
            tools=list(INTEGRATED_TOOLS),
            disallowed_tools=list(PROHIBITED_TOOL_NAMES),
            hooks={
                "PreToolUse": [HookMatcher(matcher=None, hooks=[self._pre_hook(channel)])],
                "PostToolUse": [HookMatcher(matcher=None, hooks=[self._post_hook(channel)])],
            },
            can_use_tool=self._safety_net(channel),
            system_prompt={
                "type": "preset",
                "preset": "claude_code",
                "append": self._system_append,
            },
        )

    def _pre_hook(self, channel: _Channel) -> HookCallback:
        async def pre_tool_use(
            input_data: HookInput, tool_use_id: str | None, context: HookContext
        ) -> HookJSONOutput:
            if input_data["hook_event_name"] != "PreToolUse":
                return {}
            try:
                decision = self._decide(
                    str(input_data["tool_name"]), input_data["tool_input"], channel
                )
            except Exception:
                decision = deny("internal error while checking the call", "internal_error")
            return {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": "allow" if decision.allow else "deny",
                    "permissionDecisionReason": decision.reason,
                }
            }

        return pre_tool_use

    def _post_hook(self, channel: _Channel) -> HookCallback:
        async def post_tool_use(
            input_data: HookInput, tool_use_id: str | None, context: HookContext
        ) -> HookJSONOutput:
            if input_data["hook_event_name"] != "PostToolUse":
                return {}
            ctx = channel.context
            if ctx is None:
                return {}
            try:
                call = ToolCall(name=input_data["tool_name"], input=dict(input_data["tool_input"]))
                self._gate.post_tool_use(call, input_data["tool_response"], ctx)
            except Exception:
                channel.emit(Error(kind="post_tool_failed", message=SESSION_TOOL_FAILED))
            return {}

        return post_tool_use

    def _decide(self, name: str, tool_input: Any, channel: _Channel) -> Decision:
        ctx = channel.context
        if ctx is None:
            return deny(NO_ORDER_REASON, "no_order")
        try:
            call = ToolCall(name=name, input=dict(tool_input))
            decision = self._gate.pre_tool_use(call, ctx)
        except Exception:
            decision = deny("internal error while checking the call", "internal_error")
        channel.emit(Status(state="acting"))
        channel.emit(
            ToolUse(name=name, allowed=decision.allow, reason=decision.reason, rule=decision.rule)
        )
        return decision

    def _safety_net(self, channel: _Channel) -> CanUseTool:
        async def can_use_tool(
            tool_name: str, tool_input: dict[str, Any], context: ToolPermissionContext
        ) -> PermissionResult:
            log_tool_event(
                self._logger,
                tool=tool_name,
                decision="deny",
                reason=SAFETY_REASON,
                capability="unknown",
                target_ids=[],
            )
            channel.emit(
                ToolUse(name=tool_name, allowed=False, reason=SAFETY_REASON, rule="safety_net")
            )
            return PermissionResultDeny(message=SAFETY_REASON)

        return can_use_tool


# ---- helpers ----------------------------------------------------------------


def _translate(message: Message) -> list[BrainEvent]:
    """Map one SDK message to brain events. Tool calls come from the hooks, not from here."""
    if isinstance(message, AssistantMessage):
        return [Text(delta=block.text) for block in message.content if isinstance(block, TextBlock)]
    if isinstance(message, RateLimitEvent):
        return [Quota(info=quota_from_raw(message.rate_limit_info.raw))]
    if isinstance(message, ResultMessage):
        if message.is_error:
            return [Error(kind="sdk_error", message=f"the brain ended with {message.subtype}")]
        return [Done(session_id=message.session_id)]
    return []


def _exact_instruction(call: ToolCall) -> str:
    """The fixed text sent to the model for an exact order: that call, and nothing else."""
    payload = json.dumps(dict(call.input), ensure_ascii=False, sort_keys=True)
    return (
        f"Call the tool {call.name} exactly once with exactly this JSON input: {payload}. "
        "Do not call any other tool and do not write anything else."
    )


def _system_append(env: str) -> str:
    rules = SYSTEM_PROMPT_FILE.read_text(encoding="utf-8").strip()
    return f"{rules}\n\nActive profile: {env}."


def _personal_profile_dir() -> Path:
    override = os.environ.get("CLAUDE_CONFIG_DIR")
    if override:
        return Path(override)
    return Path.home() / _PERSONAL_DIRNAME


async def _disconnect_quietly(client: ClientLike) -> None:
    with suppress(Exception):
        await client.disconnect()
