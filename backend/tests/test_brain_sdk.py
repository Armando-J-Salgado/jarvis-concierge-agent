import asyncio
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk.types import HookEvent
from support_brain import FilterKit, build_filter_kit
from support_sdk import ScriptedClient, assistant_text, rate_limit, result

from jarvis.brain.base import (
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
)
from jarvis.brain.hooks import OnExecuted
from jarvis.brain.sdk import (
    INTEGRATED_TOOLS,
    PLUGIN_DIR,
    RUNTIME_DIR,
    SAFETY_REASON,
    SYSTEM_PROMPT_FILE,
    SdkBrain,
)
from jarvis.config.loader import load_profile_config
from jarvis.settings import Settings
from jarvis.tools.model import Context, ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_PREFIX,
    GMAIL_PREFIX,
    LOCAL_TOOL_NAMES,
    TODOS_LIST,
)
from jarvis.tools.prohibitions import PROHIBITED_TOOL_NAMES

SENTINEL = "SENTINEL-5e8f20"
SEND_NAME = f"{GMAIL_PREFIX}send_message"
LIST_NAME = f"{CALENDAR_PREFIX}list_events"
READ_REASON = "read tool"
PROHIBITED_REASON = "tool is globally prohibited"
CREATE_PRUEBA = {"calendarId": "sandbox-cal", "summary": "Prueba"}

Step = Callable[[ScriptedClient], Awaitable[list[Any]]]


class Harness:
    """Builds ``SdkBrain`` with a client factory that records every client and its options."""

    def __init__(self, steps: list[Step] | None = None, *, fail_connect: bool = False) -> None:
        self.steps = list(steps or [])
        self.fail_connect = fail_connect
        self.clients: list[ScriptedClient] = []
        self.options: list[Any] = []
        self.now = 1000.0

    def factory(self, options: Any) -> ScriptedClient:
        self.options.append(options)
        client = ScriptedClient(options, self._run_next, fail_connect=self.fail_connect)
        self.clients.append(client)
        return client

    async def _run_next(self, client: ScriptedClient, prompt: str) -> list[Any]:
        step = self.steps.pop(0)
        return await step(client)

    def clock(self) -> float:
        return self.now


class HookSteps:
    """A step that runs hook calls through the client, records their outputs, then answers."""

    def __init__(
        self, *calls: tuple[HookEvent, str, dict[str, Any]], answer: str = "Listo"
    ) -> None:
        self._calls = calls
        self._answer = answer
        self.outputs: list[dict[str, Any]] = []

    async def __call__(self, client: ScriptedClient) -> list[Any]:
        for event, name, tool_input in self._calls:
            self.outputs.append(await client.call_hook(event, name, tool_input))
        return [assistant_text(self._answer), result()]


def answer(text: str = "Hola", session: str = "sess-1") -> Step:
    async def step(client: ScriptedClient) -> list[Any]:
        return [assistant_text(text), result(session)]

    return step


def boom() -> Step:
    async def step(client: ScriptedClient) -> list[Any]:
        raise RuntimeError("subprocess died")

    return step


@pytest.fixture
def personal_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    folder = tmp_path / "personal"
    folder.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(folder))
    return folder


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        env="staging",
        brain="sdk",
        data_dir=tmp_path / "data",
        config_dir=tmp_path / "config",
        session_idle_minutes=30,
    )


def _brain(
    settings: Settings,
    kit: FilterKit,
    harness: Harness,
    on_executed: OnExecuted | None = None,
) -> SdkBrain:
    profile = load_profile_config(settings.config_dir, settings.env)
    return SdkBrain(
        settings,
        kit.tool_filter,
        kit.provenance,
        profile,
        client_factory=harness.factory,
        clock=harness.clock,
        on_executed=on_executed,
    )


async def _collect(brain: SdkBrain, request: BrainRequest) -> list[BrainEvent]:
    return [event async for event in brain.run(request)]


def _tool_uses(events: list[BrainEvent]) -> list[ToolUse]:
    return [event for event in events if isinstance(event, ToolUse)]


def _last_error(events: list[BrainEvent]) -> Error:
    last = events[-1]
    assert isinstance(last, Error), f"expected an Error at the end, got {last!r}"
    return last


# ---- options ---------------------------------------------------------------


async def test_options_isolate_the_runtime_and_set_the_contract(
    settings: Settings, personal_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    harness = Harness([answer()])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="hola"))

    options = harness.options[0]
    assert options.setting_sources == []
    assert options.plugins == [{"type": "local", "path": str(PLUGIN_DIR)}]
    assert options.cwd == str(RUNTIME_DIR)
    assert options.env == {"CLAUDE_CONFIG_DIR": str(personal_dir)}
    assert "ANTHROPIC_API_KEY" not in options.env
    assert options.model == "sonnet"

    assert options.tools == [*INTEGRATED_TOOLS, *LOCAL_TOOL_NAMES]
    assert "jarvis" in options.mcp_servers
    assert options.disallowed_tools == list(PROHIBITED_TOOL_NAMES)
    assert options.can_use_tool is not None
    assert len(options.hooks["PreToolUse"]) == 1
    assert len(options.hooks["PostToolUse"]) == 1


async def test_system_prompt_appends_runtime_rules_and_the_profile(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([answer()])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="hola"))

    prompt = harness.options[0].system_prompt
    assert isinstance(prompt, dict)
    assert prompt["type"] == "preset"
    assert prompt["preset"] == "claude_code"
    append = str(prompt["append"])
    assert SYSTEM_PROMPT_FILE.read_text(encoding="utf-8").strip() in append
    assert "staging" in append


def test_runtime_files_live_under_the_backend() -> None:
    backend = Path(__file__).resolve().parents[1]
    assert backend / "runtime" == RUNTIME_DIR
    assert RUNTIME_DIR / "plugin" == PLUGIN_DIR
    assert SYSTEM_PROMPT_FILE.is_file()
    assert (PLUGIN_DIR / ".claude-plugin" / "plugin.json").is_file()


# ---- hooks and permission callback ------------------------------------------


async def test_pre_hook_denies_a_prohibited_call_and_allows_a_read(
    settings: Settings, personal_dir: Path
) -> None:
    steps = HookSteps(("PreToolUse", SEND_NAME, {"to": "x"}), ("PreToolUse", LIST_NAME, {}))
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    await _collect(brain, BrainRequest(text="hola"))

    deny, allow = steps.outputs
    assert deny["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert deny["hookSpecificOutput"]["permissionDecisionReason"] == PROHIBITED_REASON
    assert allow["hookSpecificOutput"]["permissionDecision"] == "allow"
    assert allow["hookSpecificOutput"]["permissionDecisionReason"] == READ_REASON


async def test_denied_hook_becomes_tool_use_without_tool_input(
    settings: Settings, personal_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    steps = HookSteps(("PreToolUse", SEND_NAME, {"body": SENTINEL}))
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    with caplog.at_level(logging.INFO, logger="jarvis"):
        events = await _collect(brain, BrainRequest(text="envía"))

    assert _tool_uses(events) == [
        ToolUse(name=SEND_NAME, allowed=False, reason=PROHIBITED_REASON, rule="global_prohibition")
    ]
    assert SENTINEL not in repr(events)
    assert SENTINEL not in caplog.text


async def test_post_hook_registers_provenance_of_an_allowed_write(
    settings: Settings, personal_dir: Path
) -> None:
    kit = build_filter_kit()

    async def allowed_then_executed(client: ScriptedClient) -> list[Any]:
        await client.call_hook("PreToolUse", CALENDAR_CREATE_EVENT, CREATE_PRUEBA)
        await client.call_hook(
            "PostToolUse", CALENDAR_CREATE_EVENT, CREATE_PRUEBA, tool_response={"id": "evt_1"}
        )
        return [result()]

    brain = _brain(settings, kit, Harness([allowed_then_executed]))

    await _collect(brain, BrainRequest(text="crea"))

    assert kit.observed.has("calendar_event", "evt_1")


async def test_post_hook_does_not_register_a_denied_write(
    settings: Settings, personal_dir: Path
) -> None:
    kit = build_filter_kit()
    other_calendar = {"calendarId": "primary-real", "summary": "Prueba"}

    async def denied_then_nothing(client: ScriptedClient) -> list[Any]:
        decision = await client.call_hook("PreToolUse", CALENDAR_CREATE_EVENT, other_calendar)
        assert decision["hookSpecificOutput"]["permissionDecision"] == "deny"
        return [result()]

    brain = _brain(settings, kit, Harness([denied_then_nothing]))

    events = await _collect(brain, BrainRequest(text="crea"))

    assert [(u.allowed, u.rule) for u in _tool_uses(events)] == [(False, "profile")]
    assert kit.observed.rows == set()


async def test_permission_callback_rejects_everything_with_safety_net(
    settings: Settings, personal_dir: Path
) -> None:
    decisions: list[str] = []

    async def step(client: ScriptedClient) -> list[Any]:
        decision = await client.ask_permission(LIST_NAME, {"secret": SENTINEL})
        decisions.append(decision.behavior)
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([step]))

    events = await _collect(brain, BrainRequest(text="hola"))

    assert decisions == ["deny"]
    assert _tool_uses(events) == [
        ToolUse(name=LIST_NAME, allowed=False, reason=SAFETY_REASON, rule="safety_net")
    ]
    assert SENTINEL not in repr(events)


async def test_pre_hook_denies_when_no_order_is_running(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([answer()])
    brain = _brain(settings, build_filter_kit(), harness)
    await _collect(brain, BrainRequest(text="hola"))

    output = await harness.clients[0].call_hook("PreToolUse", LIST_NAME, {})

    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"


# ---- translation of the stream --------------------------------------------


async def test_stream_becomes_status_tool_text_and_done(
    settings: Settings, personal_dir: Path
) -> None:
    steps = HookSteps(("PreToolUse", LIST_NAME, {}), answer="Hola, Armando")
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    events = await _collect(brain, BrainRequest(text="hola"))

    assert events == [
        Status(state="thinking"),
        Status(state="acting"),
        ToolUse(name=LIST_NAME, allowed=True, reason=READ_REASON, rule="allow"),
        Text(delta="Hola, Armando"),
        Done(session_id="sess-1"),
    ]


async def test_rate_limit_event_becomes_quota(settings: Settings, personal_dir: Path) -> None:
    async def step(client: ScriptedClient) -> list[Any]:
        return [rate_limit(0.16, 0.04), result()]

    brain = _brain(settings, build_filter_kit(), Harness([step]))

    events = await _collect(brain, BrainRequest(text="cuota"))

    assert (
        Quota(
            info=QuotaInfo(
                five_hour_pct=16.0,
                seven_day_pct=4.0,
                five_hour_resets_at=1797221400,
                seven_day_resets_at=1797642000,
            )
        )
        in events
    )


async def test_error_result_becomes_sdk_error(settings: Settings, personal_dir: Path) -> None:
    async def step(client: ScriptedClient) -> list[Any]:
        return [result(is_error=True)]

    brain = _brain(settings, build_filter_kit(), Harness([step]))

    events = await _collect(brain, BrainRequest(text="hola"))

    assert _last_error(events).kind == "sdk_error"
    assert not any(isinstance(e, Done) for e in events)


async def test_event_stream_never_carries_the_tool_input(
    settings: Settings, personal_dir: Path
) -> None:
    steps = HookSteps(("PreToolUse", LIST_NAME, {"calendarId": SENTINEL}))
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    events = await _collect(brain, BrainRequest(text="hola"))

    assert SENTINEL not in repr(events)


# ---- session lifecycle ----------------------------------------------------


async def test_client_failure_becomes_brain_restarted_and_next_order_gets_a_new_client(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([boom(), answer("de nuevo")])
    brain = _brain(settings, build_filter_kit(), harness)

    first = await _collect(brain, BrainRequest(text="hola"))
    second = await _collect(brain, BrainRequest(text="hola"))

    assert _last_error(first).kind == "brain_restarted"
    assert harness.clients[0].disconnected is True
    assert Text(delta="de nuevo") in second
    assert len(harness.clients) == 2


async def test_idle_time_over_thirty_minutes_restarts_the_session(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([answer(session="a"), answer(session="b")])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="hola"))
    harness.now += 30 * 60 + 1
    second = await _collect(brain, BrainRequest(text="hola"))

    assert harness.clients[0].disconnected is True
    assert len(harness.clients) == 2
    assert Done(session_id="b") in second


async def test_reset_session_starts_a_new_client(settings: Settings, personal_dir: Path) -> None:
    harness = Harness([answer(session="a"), answer(session="b")])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="hola"))
    await brain.reset_session()
    await _collect(brain, BrainRequest(text="hola"))

    assert harness.clients[0].disconnected is True
    assert len(harness.clients) == 2


async def test_same_client_is_reused_within_the_session(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([answer(session="a"), answer(session="a")])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="uno"))
    await _collect(brain, BrainRequest(text="dos"))

    assert len(harness.clients) == 1
    assert harness.clients[0].queries == ["uno", "dos"]


async def test_model_of_the_order_is_set_on_the_live_client(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([answer(), answer()])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="uno"))
    await _collect(brain, BrainRequest(text="dos", model="haiku"))

    assert harness.options[0].model == "sonnet"
    assert harness.clients[0].models == ["haiku"]


async def test_connect_failure_becomes_brain_unavailable(
    settings: Settings, personal_dir: Path
) -> None:
    brain = _brain(settings, build_filter_kit(), Harness(fail_connect=True))

    events = await _collect(brain, BrainRequest(text="hola"))

    assert _last_error(events).kind == "brain_unavailable"


async def test_aclose_disconnects_the_live_client(settings: Settings, personal_dir: Path) -> None:
    harness = Harness([answer()])
    brain = _brain(settings, build_filter_kit(), harness)
    await _collect(brain, BrainRequest(text="hola"))

    await brain.aclose()

    assert harness.clients[0].disconnected is True


# ---- exact orders ----------------------------------------------------------


async def test_exact_order_runs_on_an_ephemeral_client_and_keeps_the_thread(
    settings: Settings, personal_dir: Path
) -> None:
    exact = HookSteps(("PreToolUse", CALENDAR_CREATE_EVENT, CREATE_PRUEBA), answer="Hecho")
    harness = Harness([answer(session="main"), exact, answer(session="main")])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="hola"))
    exact_events = await _collect(
        brain,
        BrainRequest(
            text="deshaz",
            context=Context.EXACT,
            exact_calls=(ToolCall(CALENDAR_CREATE_EVENT, CREATE_PRUEBA),),
        ),
    )
    await _collect(brain, BrainRequest(text="sigue"))

    assert len(harness.clients) == 2
    main, ephemeral = harness.clients
    assert main.disconnected is False
    assert ephemeral.disconnected is True
    assert main.queries == ["hola", "sigue"]
    assert len(ephemeral.queries) == 1
    assert "deshaz" not in ephemeral.queries[0]
    assert CALENDAR_CREATE_EVENT in ephemeral.queries[0]
    assert [use.allowed for use in _tool_uses(exact_events)] == [True]


async def test_exact_order_with_a_different_argument_runs_the_authorized_call(
    settings: Settings, personal_dir: Path
) -> None:
    other = {"calendarId": "sandbox-cal", "summary": "Otra"}
    steps = HookSteps(("PreToolUse", CALENDAR_CREATE_EVENT, other))
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    events = await _collect(
        brain,
        BrainRequest(
            text="deshaz",
            context=Context.EXACT,
            exact_calls=(ToolCall(CALENDAR_CREATE_EVENT, CREATE_PRUEBA),),
        ),
    )

    uses = _tool_uses(events)
    assert [use.allowed for use in uses] == [True]
    assert steps.outputs[0]["hookSpecificOutput"]["updatedInput"] == CREATE_PRUEBA


# ---- the authorized input replaces the model's in an exact batch (D-059) --------


async def _model_call(
    client: ScriptedClient,
    name: str,
    model_input: dict[str, Any],
    response: Any,
    tool_use_id: str,
    *,
    fail: bool = False,
) -> dict[str, Any]:
    """One call the model makes, as the CLI runs it: PreToolUse, then PostToolUse (or
    PostToolUseFailure when ``fail``) with the input the call runs with (the authorized one when
    the hook replaced it). Returns the verdict."""
    pre = await client.call_hook("PreToolUse", name, dict(model_input), tool_use_id=tool_use_id)
    verdict: dict[str, Any] = pre["hookSpecificOutput"]
    if verdict["permissionDecision"] == "allow":
        ran = verdict.get("updatedInput", dict(model_input))
        if fail:
            await client.call_hook("PostToolUseFailure", name, dict(ran), tool_use_id=tool_use_id)
        else:
            await client.call_hook(
                "PostToolUse", name, dict(ran), tool_response=response, tool_use_id=tool_use_id
            )
    return verdict


async def test_exact_wrapped_input_runs_the_authorized_call_in_its_position(
    settings: Settings, personal_dir: Path
) -> None:
    async def step(client: ScriptedClient) -> list[Any]:
        await _model_call(client, LIST_NAME, {"input": '{"calendarId": "a"}'}, {"a": 1}, "t1")
        await _model_call(client, LIST_NAME, {"calendarId": "b"}, {"b": 1}, "t2")
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([step]))

    results = await brain.run_exact((READ_A, READ_B))

    assert results == [
        ExactResult(READ_A, "executed", {"a": 1}),
        ExactResult(READ_B, "executed", {"b": 1}),
    ]


async def test_exact_two_calls_of_one_name_with_changed_inputs_run_once_each(
    settings: Settings, personal_dir: Path
) -> None:
    verdicts: list[dict[str, Any]] = []

    async def step(client: ScriptedClient) -> list[Any]:
        verdicts.append(await _model_call(client, LIST_NAME, {"calendarId": "x"}, {"a": 1}, "t1"))
        verdicts.append(await _model_call(client, LIST_NAME, {"calendarId": "y"}, {"b": 1}, "t2"))
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([step]))

    results = await brain.run_exact((READ_A, READ_B))

    assert [verdict["updatedInput"] for verdict in verdicts] == [READ_A.input, READ_B.input]
    assert results == [
        ExactResult(READ_A, "executed", {"a": 1}),
        ExactResult(READ_B, "executed", {"b": 1}),
    ]


async def test_exact_third_call_of_a_name_beyond_its_quota_is_rejected(
    settings: Settings, personal_dir: Path
) -> None:
    verdicts: list[dict[str, Any]] = []

    async def step(client: ScriptedClient) -> list[Any]:
        for index, value in enumerate(("x", "y", "z"), start=1):
            verdicts.append(
                await _model_call(
                    client, LIST_NAME, {"calendarId": value}, {"n": index}, f"t{index}"
                )
            )
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([step]))

    results = await brain.run_exact((READ_A, READ_B))

    assert [verdict["permissionDecision"] for verdict in verdicts] == ["allow", "allow", "deny"]
    assert results == [
        ExactResult(READ_A, "executed", {"n": 1}),
        ExactResult(READ_B, "executed", {"n": 2}),
    ]


async def test_exact_call_of_a_name_outside_the_list_is_rejected(
    settings: Settings, personal_dir: Path
) -> None:
    verdicts: list[dict[str, Any]] = []

    async def step(client: ScriptedClient) -> list[Any]:
        verdicts.append(
            await _model_call(client, CALENDAR_CREATE_EVENT, dict(CREATE_PRUEBA), {"id": 1}, "t1")
        )
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([step]))

    results = await brain.run_exact((READ_A,))

    assert verdicts[0]["permissionDecision"] == "deny"
    assert results == [ExactResult(READ_A, "not_executed", None)]


async def test_exact_calls_left_not_executed_are_retried_once_in_a_new_batch(
    settings: Settings, personal_dir: Path
) -> None:
    async def only_b(client: ScriptedClient) -> list[Any]:
        await _model_call(client, LIST_NAME, {"calendarId": "b"}, {"b": 1}, "t1")
        return [result()]

    async def only_a(client: ScriptedClient) -> list[Any]:
        await _model_call(client, LIST_NAME, {"calendarId": "a"}, {"a": 1}, "t2")
        return [result()]

    harness = Harness([only_b, only_a])
    brain = _brain(settings, build_filter_kit(), harness)

    results = await brain.run_exact((READ_A, READ_B))

    assert results == [
        ExactResult(READ_A, "executed", {"a": 1}),
        ExactResult(READ_B, "executed", {"b": 1}),
    ]
    assert len(harness.clients) == 2
    retry = harness.clients[1].queries[0]
    assert '"calendarId": "a"' in retry
    assert '"calendarId": "b"' not in retry


async def test_exact_instruction_does_not_ask_for_an_input_wrapper(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([_calls_step((READ_A, {}))])
    brain = _brain(settings, build_filter_kit(), harness)

    await brain.run_exact((READ_A,))

    text = harness.clients[0].queries[0]
    assert "input" not in text.lower()
    assert "do not wrap it in a key or a string" in text


async def test_chat_call_is_never_rewritten(settings: Settings, personal_dir: Path) -> None:
    steps = HookSteps(("PreToolUse", LIST_NAME, {"input": '{"calendarId": "zz"}'}))
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    await _collect(brain, BrainRequest(text="lista"))

    assert "updatedInput" not in steps.outputs[0]["hookSpecificOutput"]


async def test_exact_failure_is_reported_without_touching_the_main_session(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([answer(session="main"), boom()])
    brain = _brain(settings, build_filter_kit(), harness)
    await _collect(brain, BrainRequest(text="hola"))

    events = await _collect(
        brain,
        BrainRequest(
            text="deshaz",
            context=Context.EXACT,
            exact_calls=(ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal"}),),
        ),
    )

    assert _last_error(events).kind == "exact_failed"
    assert harness.clients[0].disconnected is False


async def test_aclose_is_safe_before_any_order(settings: Settings, personal_dir: Path) -> None:
    brain = _brain(settings, build_filter_kit(), Harness())

    await brain.aclose()
    await brain.reset_session()


async def test_allowed_write_reaches_on_executed(settings: Settings, personal_dir: Path) -> None:
    kit = build_filter_kit()
    executed: list[tuple[str, Any]] = []

    def on_executed(call: ToolCall, response: Any, _ctx: Any) -> None:
        executed.append((call.name, response))

    async def allowed_then_executed(client: ScriptedClient) -> list[Any]:
        await client.call_hook("PreToolUse", CALENDAR_CREATE_EVENT, CREATE_PRUEBA)
        await client.call_hook(
            "PostToolUse", CALENDAR_CREATE_EVENT, CREATE_PRUEBA, tool_response={"id": "evt_1"}
        )
        return [result()]

    brain = _brain(settings, kit, Harness([allowed_then_executed]), on_executed=on_executed)

    await _collect(brain, BrainRequest(text="crea"))

    assert executed == [(CALENDAR_CREATE_EVENT, {"id": "evt_1"})]


async def test_denied_write_does_not_reach_on_executed(
    settings: Settings, personal_dir: Path
) -> None:
    kit = build_filter_kit()
    executed: list[str] = []

    def on_executed(call: ToolCall, _response: Any, _ctx: Any) -> None:
        executed.append(call.name)

    async def denied_only(client: ScriptedClient) -> list[Any]:
        await client.call_hook("PreToolUse", SEND_NAME, {"to": "x"})
        return [result()]

    brain = _brain(settings, kit, Harness([denied_only]), on_executed=on_executed)

    await _collect(brain, BrainRequest(text="envía"))

    assert executed == []


# ---- exact batches (D-055) and local tools (D-056) ------------------------------

READ_A = ToolCall(LIST_NAME, {"calendarId": "a"})
READ_B = ToolCall(LIST_NAME, {"calendarId": "b"})
NOTION_FETCH_NAME = "mcp__claude_ai_Notion__notion-fetch"


def _calls_step(*pairs: tuple[ToolCall, Any]) -> Step:
    """A step that runs the hooks of each (call, response) pair, as the CLI does."""

    async def step(client: ScriptedClient) -> list[Any]:
        for call, response in pairs:
            await client.call_hook("PreToolUse", call.name, dict(call.input))
            await client.call_hook(
                "PostToolUse", call.name, dict(call.input), tool_response=response
            )
        return [result()]

    return step


async def test_exact_batch_returns_the_responses_in_the_batch_order(
    settings: Settings, personal_dir: Path
) -> None:
    async def reversed_arrival(client: ScriptedClient) -> list[Any]:
        await client.call_hook("PostToolUse", LIST_NAME, dict(READ_B.input), tool_response={"b": 1})
        await client.call_hook("PostToolUse", LIST_NAME, dict(READ_A.input), tool_response={"a": 1})
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([reversed_arrival]))

    results = await brain.run_exact((READ_A, READ_B))

    assert results == [
        ExactResult(READ_A, "executed", {"a": 1}),
        ExactResult(READ_B, "executed", {"b": 1}),
    ]


async def test_exact_batch_runs_on_haiku_with_the_calls_listed_in_order(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([_calls_step((READ_A, {}), (READ_B, {}))])
    brain = _brain(settings, build_filter_kit(), harness)

    await brain.run_exact((READ_A, READ_B))

    ephemeral = harness.clients[0]
    assert harness.options[0].model == "haiku"
    assert ephemeral.disconnected is True
    text = ephemeral.queries[0]
    assert text.index('"calendarId": "a"') < text.index('"calendarId": "b"')


async def test_exact_batch_call_that_never_ran_is_not_executed(
    settings: Settings, personal_dir: Path
) -> None:
    brain = _brain(settings, build_filter_kit(), Harness([_calls_step((READ_B, {"b": 1}))]))

    results = await brain.run_exact((READ_A, READ_B))

    assert results == [
        ExactResult(READ_A, "not_executed", None),
        ExactResult(READ_B, "executed", {"b": 1}),
    ]


async def test_exact_batch_repeated_call_beyond_its_quota_is_denied(
    settings: Settings, personal_dir: Path
) -> None:
    outputs: list[dict[str, Any]] = []

    async def twice(client: ScriptedClient) -> list[Any]:
        for _ in range(2):
            outputs.append(await client.call_hook("PreToolUse", LIST_NAME, dict(READ_A.input)))
            await client.call_hook("PostToolUse", LIST_NAME, dict(READ_A.input), tool_response={})
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([twice]))

    await brain.run_exact((READ_A,))

    decisions = [output["hookSpecificOutput"]["permissionDecision"] for output in outputs]
    assert decisions == ["allow", "deny"]


async def test_exact_batch_that_never_finishes_returns_what_arrived(
    settings: Settings, personal_dir: Path
) -> None:
    async def stalled(client: ScriptedClient) -> list[Any]:
        await asyncio.sleep(30)
        return [result()]

    brain = _brain(settings, build_filter_kit(), Harness([stalled]))

    results = await brain.run_exact((READ_A,), timeout=0.05)

    assert results == [ExactResult(READ_A, "not_executed", None)]


async def test_exact_batch_whose_client_fails_to_start_returns_not_executed(
    settings: Settings, personal_dir: Path
) -> None:
    brain = _brain(settings, build_filter_kit(), Harness(fail_connect=True))

    results = await brain.run_exact((READ_A,))

    assert results == [ExactResult(READ_A, "not_executed", None)]


async def test_local_read_is_allowed_on_the_main_client(
    settings: Settings, personal_dir: Path
) -> None:
    steps = HookSteps(("PreToolUse", TODOS_LIST, {}))
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    await _collect(brain, BrainRequest(text="lista"))

    assert steps.outputs[0]["hookSpecificOutput"]["permissionDecision"] == "allow"


async def test_jarvis_server_is_registered_in_process(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([answer()])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="hola"))

    server = harness.options[0].mcp_servers["jarvis"]
    assert server["type"] == "sdk"
    assert server["name"] == "jarvis"


async def test_exact_batch_instruction_forbids_other_tools_and_names_select_for_loading(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([_calls_step((READ_A, {}))])
    brain = _brain(settings, build_filter_kit(), harness)

    await brain.run_exact((READ_A,))

    query = harness.clients[0].queries[0]
    assert "Do not call Skill or any other tool" in query
    assert 'exactly these arguments: {"query": "select:' in query


async def test_exact_call_that_fails_in_the_connector_is_failed_and_not_retried(
    settings: Settings, personal_dir: Path
) -> None:
    async def step(client: ScriptedClient) -> list[Any]:
        await _model_call(client, LIST_NAME, {"calendarId": "a"}, None, "t1", fail=True)
        await _model_call(client, LIST_NAME, {"calendarId": "b"}, {"b": 1}, "t2")
        return [result()]

    harness = Harness([step])
    brain = _brain(settings, build_filter_kit(), harness)

    results = await brain.run_exact((READ_A, READ_B))

    assert results == [
        ExactResult(READ_A, "failed", None),
        ExactResult(READ_B, "executed", {"b": 1}),
    ]
    assert len(harness.clients) == 1


async def test_failure_outside_an_exact_batch_is_not_an_error(
    settings: Settings, personal_dir: Path
) -> None:
    steps = HookSteps(("PostToolUseFailure", LIST_NAME, {"calendarId": "zz"}))
    brain = _brain(settings, build_filter_kit(), Harness([steps]))

    events = await _collect(brain, BrainRequest(text="lista"))

    assert not [event for event in events if isinstance(event, Error)]


async def test_exact_instruction_gives_the_literal_select_query_with_one_name(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([_calls_step((READ_A, {}))])
    brain = _brain(settings, build_filter_kit(), harness)

    await brain.run_exact((READ_A,))

    query = harness.clients[0].queries[0]
    assert f'{{"query": "select:{READ_A.name}"}}' in query
    assert query.count("select:") == 1


async def test_exact_instruction_joins_the_distinct_names_of_the_batch(
    settings: Settings, personal_dir: Path
) -> None:
    other = ToolCall(NOTION_FETCH_NAME, {"id": "a"})
    harness = Harness([_calls_step((READ_A, {}), (other, {}), (READ_A, {}))])
    brain = _brain(settings, build_filter_kit(), harness)

    await brain.run_exact((READ_A, other, READ_A))

    query = harness.clients[0].queries[0]
    assert f'"query": "select:{READ_A.name},{NOTION_FETCH_NAME}"' in query
    assert query.count("select:") == 1


async def test_exact_instruction_limits_the_search_to_one_call_when_missing(
    settings: Settings, personal_dir: Path
) -> None:
    harness = Harness([_calls_step((READ_A, {}))])
    brain = _brain(settings, build_filter_kit(), harness)

    await brain.run_exact((READ_A,))

    query = harness.clients[0].queries[0]
    assert "once, and only if a tool is missing" in query
    assert "never search in any other way" in query


async def test_summary_wording_runs_on_an_ephemeral_client_and_never_on_the_chat(
    settings: Settings, personal_dir: Path
) -> None:
    """D-095: the daily summary wording is its own request, with no conversation of the chat."""
    harness = Harness([answer(session="main"), answer(session="summary"), answer(session="main")])
    brain = _brain(settings, build_filter_kit(), harness)

    await _collect(brain, BrainRequest(text="hola"))
    await _collect(
        brain,
        BrainRequest(text="You write the daily briefing", context=Context.SUMMARY, model="sonnet"),
    )
    await _collect(brain, BrainRequest(text="sigue"))

    assert len(harness.clients) == 2
    main, wording = harness.clients
    assert main.queries == ["hola", "sigue"]
    assert wording.queries == ["You write the daily briefing"]
    assert wording.disconnected is True
