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
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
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
    PreToolUseHookSpecificOutput,
    RateLimitEvent,
    ResultMessage,
    TextBlock,
    ToolPermissionContext,
)

from jarvis.brain.base import (
    DEFAULT_EXACT_TIMEOUT,
    BrainEvent,
    BrainRequest,
    Done,
    Error,
    ExactResult,
    Quota,
    QuotaInfo,
    Status,
    Text,
    ToolUse,
    exact_batch_request,
    run_missing_once_more,
)
from jarvis.brain.hooks import BRAIN_LOGGER, ExactCollector, OnExecuted, ToolGate, drain_exact
from jarvis.brain.local_tools import LocalHandlers, build_jarvis_server
from jarvis.brain.quota import quota_from_raw
from jarvis.brain.session import ClientLike, SdkSession
from jarvis.config.loader import ProfileConfig
from jarvis.logging_setup import log_tool_event
from jarvis.settings import Settings, personal_profile_dir
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, Decision, ExactBudget, FilterContext, ToolCall, deny
from jarvis.tools.names import LOCAL_SERVER_NAME, LOCAL_TOOL_NAMES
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
# The requests that run on their own short-lived client, never on the chat session: a mail
# classification (D-080) and the daily summary wording (D-095). Neither carries conversation.
OWN_CLIENT_CONTEXTS = frozenset({Context.MAIL, Context.SUMMARY})


BrainClientFactory = Callable[[ClaudeAgentOptions], ClientLike]


class _Channel:
    """Where the hooks report: the context of the order in progress, its sink, and its batch.

    ``collector`` is set only for an exact batch (D-055): it receives every executed call.
    ``chosen`` maps the ``tool_use_id`` of each allowed call to the call that ran in its place
    (D-059), so that ``PostToolUse`` records the authorized call and not the model's.
    """

    def __init__(self, collector: ExactCollector | None = None) -> None:
        self.context: FilterContext | None = None
        self.collector = collector
        self.chosen: dict[str, ToolCall] = {}
        self._sink: Callable[[BrainEvent], None] | None = None

    def open(self, context: FilterContext, sink: Callable[[BrainEvent], None]) -> None:
        self.context = context
        self._sink = sink

    def close(self) -> None:
        self.context = None
        self.chosen.clear()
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
        on_executed: OnExecuted | None = None,
        local_handlers: LocalHandlers | None = None,
        on_quota: Callable[[QuotaInfo], None] | None = None,
    ) -> None:
        # The releases and the sandbox are already inside the filter; the profile config is
        # kept so that the brain can read its profile-specific values later.
        self._settings = settings
        self._profile_config = profile_config
        self._gate = ToolGate(tool_filter, provenance, on_executed=on_executed)
        self._factory = client_factory
        self._personal_dir = personal_profile_dir()
        self._system_append = _system_append(settings.env)
        self._local_handlers = local_handlers
        self._logger = logging.getLogger(BRAIN_LOGGER)
        self._main = _Channel()
        self._session = SdkSession(
            lambda model: self._open(model, self._main),
            idle_seconds=settings.session_idle_minutes * 60,
            clock=clock,
        )
        self._lock = asyncio.Lock()
        self._on_quota = on_quota

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        """Process one order. Every failure becomes an ``Error`` event."""
        async for event in self._turn(request, None):
            yield event

    async def run_exact(
        self,
        calls: Sequence[ToolCall],
        *,
        timeout: float = DEFAULT_EXACT_TIMEOUT,
        context: Context = Context.EXACT,
    ) -> list[ExactResult]:
        """Run ``calls`` as one batch on Haiku and return their results in order (D-055). The
        ``context`` is EXACT, or NEWS for the news Refresh (D-042).

        Never raises. A call whose response does not arrive in ``timeout`` seconds is
        ``not_executed``.
        """

        async def once(batch: Sequence[ToolCall]) -> list[ExactResult]:
            collector = ExactCollector(batch)
            request = exact_batch_request(batch, context)
            await drain_exact(self._turn(request, collector), timeout, on_quota=self._on_quota)
            return collector.results()

        return await run_missing_once_more(calls, once)

    async def reset_session(self) -> None:
        await self._session.reset()

    async def aclose(self) -> None:
        await self._session.aclose()

    # ---- orders -------------------------------------------------------------

    async def _turn(
        self, request: BrainRequest, collector: ExactCollector | None
    ) -> AsyncIterator[BrainEvent]:
        async with self._lock:
            if request.exact_calls or request.context in OWN_CLIENT_CONTEXTS:
                async for event in self._run_own_client(request, collector):
                    yield event
            else:
                async for event in self._run_chat(request):
                    yield event

    async def _run_chat(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        context = FilterContext(
            context=request.context, profile=self._settings.env, exact_budget=None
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

    async def _run_own_client(
        self, request: BrainRequest, collector: ExactCollector | None
    ) -> AsyncIterator[BrainEvent]:
        """An exact batch (D-055) or a mail classification (D-080) runs on its own short-lived
        client, so it never touches the conversation of the chat. The mail context has no calls:
        its text is the whole instruction, and the filter lets through only ``mail_classes``."""
        budget = (
            ExactBudget(request.exact_calls, undo=request.undo) if request.exact_calls else None
        )
        context = FilterContext(
            context=request.context, profile=self._settings.env, exact_budget=budget
        )
        channel = _Channel(collector)
        try:
            instruction = (
                _exact_instruction(request.exact_calls) if request.exact_calls else request.text
            )
            client = self._open(request.model, channel)
            await client.connect()
        except Exception:
            yield Error(kind="exact_failed", message=_FAILED_EXACT)
            return
        failure = Error(kind="exact_failed", message=_FAILED_EXACT)
        try:
            async for event in self._converse(client, channel, context, instruction, failure, None):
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
            tools=[*INTEGRATED_TOOLS, *LOCAL_TOOL_NAMES],
            mcp_servers={LOCAL_SERVER_NAME: build_jarvis_server(self._local_handlers)},
            disallowed_tools=list(PROHIBITED_TOOL_NAMES),
            hooks={
                "PreToolUse": [HookMatcher(matcher=None, hooks=[self._pre_hook(channel)])],
                "PostToolUse": [HookMatcher(matcher=None, hooks=[self._post_hook(channel)])],
                "PostToolUseFailure": [
                    HookMatcher(matcher=None, hooks=[self._failure_hook(channel)])
                ],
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
            chosen: ToolCall | None = None
            try:
                chosen, decision = self._decide(
                    str(input_data["tool_name"]), input_data["tool_input"], channel
                )
            except Exception:
                decision = deny("internal error while checking the call", "internal_error")
            output: PreToolUseHookSpecificOutput = {
                "hookEventName": "PreToolUse",
                "permissionDecision": "allow" if decision.allow else "deny",
                "permissionDecisionReason": decision.reason,
            }
            if decision.allow and chosen is not None and tool_use_id is not None:
                channel.chosen[tool_use_id] = chosen
                if channel.context is not None and channel.context.exact_budget is not None:
                    # D-059: in an exact batch the call runs with the authorized input, whatever
                    # the model wrote. Outside it the model's input is never rewritten.
                    output["updatedInput"] = dict(chosen.input)
            return {"hookSpecificOutput": output}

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
                call = channel.chosen.pop(tool_use_id, None) if tool_use_id is not None else None
                if call is None:
                    call = ToolCall(
                        name=input_data["tool_name"], input=dict(input_data["tool_input"])
                    )
                self._gate.post_tool_use(call, input_data["tool_response"], ctx, channel.collector)
            except Exception:
                channel.emit(Error(kind="post_tool_failed", message=SESSION_TOOL_FAILED))
            return {}

        return post_tool_use

    def _failure_hook(self, channel: _Channel) -> HookCallback:
        """A call the hooks allowed failed in the connector (D-060). Its entry in ``chosen`` goes,
        and an exact batch marks the authorized call ``failed``, which is never retried. The error
        text is not read or logged (D-050)."""

        async def post_tool_use_failure(
            input_data: HookInput, tool_use_id: str | None, context: HookContext
        ) -> HookJSONOutput:
            if input_data["hook_event_name"] != "PostToolUseFailure":
                return {}
            try:
                call = channel.chosen.pop(tool_use_id, None) if tool_use_id is not None else None
                if call is None:
                    call = ToolCall(
                        name=str(input_data["tool_name"]), input=dict(input_data["tool_input"])
                    )
                self._gate.tool_failed(call, channel.collector)
            except Exception:
                self._logger.warning(
                    "tool failure not recorded",
                    extra={"event": "brain", "reason": "internal_error"},
                )
            return {}

        return post_tool_use_failure

    def _decide(
        self, name: str, tool_input: Any, channel: _Channel
    ) -> tuple[ToolCall | None, Decision]:
        """The call that runs in place of the model's (None if none), and the verdict."""
        ctx = channel.context
        if ctx is None:
            return None, deny(NO_ORDER_REASON, "no_order")
        chosen: ToolCall | None = None
        try:
            call = ToolCall(name=name, input=dict(tool_input))
            chosen, decision = self._gate.decide(call, ctx)
        except Exception:
            decision = deny("internal error while checking the call", "internal_error")
        channel.emit(Status(state="acting"))
        channel.emit(
            ToolUse(name=name, allowed=decision.allow, reason=decision.reason, rule=decision.rule)
        )
        return chosen, decision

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


def _exact_instruction(calls: Sequence[ToolCall]) -> str:
    """The fixed text sent to the model for an exact batch: those calls in that order, and nothing
    else (D-055). The model only chooses the tool; the arguments that run are the authorized ones
    (D-059), so the instruction does not ask for a wrapper.

    If a tool of the batch is not loaded yet, the instruction gives the one literal ToolSearch
    query to make, with the distinct names of the batch (D-061): once, and only then. No other
    way of searching is allowed.
    """
    listed = "; ".join(
        f"{number}. {call.name} with arguments {_payload(call)}"
        for number, call in enumerate(calls, start=1)
    )
    names = ",".join(dict.fromkeys(call.name for call in calls))
    query = json.dumps({"query": f"select:{names}"}, ensure_ascii=False)
    return (
        "Call these tools, each exactly once and in this order. Pass each JSON object as the "
        "tool's arguments, as top-level fields; do not wrap it in a key or a string. "
        f"Calls: {listed}. If any of these tools is not loaded yet, make one ToolSearch call with "
        f"exactly these arguments: {query}. Make that ToolSearch call once, and only if a tool is "
        "missing; never search in any other way. Do not call Skill or any other tool, and do not "
        "write anything else."
    )


def _payload(call: ToolCall) -> str:
    return json.dumps(dict(call.input), ensure_ascii=False, sort_keys=True)


def _system_append(env: str) -> str:
    rules = SYSTEM_PROMPT_FILE.read_text(encoding="utf-8").strip()
    return f"{rules}\n\nActive profile: {env}."


async def _disconnect_quietly(client: ClientLike) -> None:
    with suppress(Exception):
        await client.disconnect()
