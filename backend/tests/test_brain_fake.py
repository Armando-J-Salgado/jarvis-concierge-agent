from pathlib import Path
from typing import Any

from support_actions import write_cassette
from support_brain import FilterKit, build_filter_kit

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
    exact_batch_request,
)
from jarvis.brain.fake import FakeBrain
from jarvis.tools.model import Context, ToolCall
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_PREFIX,
    EVENT_PROPOSE,
    GMAIL_PREFIX,
    TODOS_LIST,
)

FIXTURES = Path(__file__).parent / "fixtures" / "brain"
SENTINEL = "SENTINEL-9b2d"
CREATE_SUMMARY_PRUEBA = {"calendarId": "sandbox-cal", "summary": "Prueba"}


async def _collect(brain: FakeBrain, request: BrainRequest) -> list[BrainEvent]:
    return [event async for event in brain.run(request)]


def _brain(kit: FilterKit, cassette_dir: Path = FIXTURES) -> FakeBrain:
    return FakeBrain(cassette_dir, kit.tool_filter, kit.provenance)


def _tool_uses(events: list[BrainEvent]) -> list[ToolUse]:
    return [event for event in events if isinstance(event, ToolUse)]


async def test_simple_answer_has_status_text_and_done() -> None:
    brain = _brain(build_filter_kit())

    events = await _collect(brain, BrainRequest(text="hola"))

    assert events == [
        Status(state="thinking"),
        Text(delta="Hola. ¿En qué te ayudo?"),
        Done(session_id=None),
    ]


async def test_allowed_read_emits_allowed_tool_use() -> None:
    brain = _brain(build_filter_kit())

    events = await _collect(brain, BrainRequest(text="agenda de mañana"))

    uses = _tool_uses(events)
    assert len(uses) == 1
    assert uses[0].allowed is True
    assert uses[0].name == f"{CALENDAR_PREFIX}list_events"
    assert Text(delta="No tienes eventos mañana.") in events


async def test_allowed_sandbox_write_registers_provenance() -> None:
    kit = build_filter_kit()

    events = await _collect(_brain(kit), BrainRequest(text="crea un evento de prueba"))

    assert _tool_uses(events)[0].allowed is True
    assert kit.observed.has("calendar_event", "evt_1")


async def test_rejected_call_emits_reason_and_rule_and_skips_post() -> None:
    kit = build_filter_kit()

    events = await _collect(_brain(kit), BrainRequest(text="envía un correo"))

    uses = _tool_uses(events)
    assert len(uses) == 1
    assert uses[0].allowed is False
    assert uses[0].rule == "global_prohibition"
    assert uses[0].reason
    assert kit.observed.rows == set()


async def test_rejected_event_carries_no_tool_input() -> None:
    events = await _collect(_brain(build_filter_kit()), BrainRequest(text="envía un correo"))

    assert SENTINEL not in repr(events)


async def test_tool_outside_the_catalog_is_rejected() -> None:
    events = await _collect(_brain(build_filter_kit()), BrainRequest(text="usa bash ahora"))

    uses = _tool_uses(events)
    assert uses[0].name == "Bash"
    assert uses[0].allowed is False
    assert uses[0].rule == "catalog"


async def test_regex_match_selects_the_cassette() -> None:
    events = await _collect(_brain(build_filter_kit()), BrainRequest(text="lista de compras"))

    assert Text(delta="Lista recibida.") in events


async def test_quota_step_emits_quota_event() -> None:
    events = await _collect(_brain(build_filter_kit()), BrainRequest(text="cuota"))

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


async def test_error_step_ends_the_turn() -> None:
    events = await _collect(_brain(build_filter_kit()), BrainRequest(text="falla"))

    assert events[-1] == Error(kind="simulated", message="fallo simulado")
    assert Text(delta="esto no llega") not in events
    assert not any(isinstance(event, Done) for event in events)


async def test_text_without_cassette_is_an_error() -> None:
    events = await _collect(_brain(build_filter_kit()), BrainRequest(text="texto sin cassette"))

    assert len(events) == 2
    assert events[0] == Status(state="thinking")
    assert isinstance(events[1], Error)
    assert events[1].kind == "no_cassette"


async def test_exact_request_with_identical_call_is_allowed() -> None:
    kit = build_filter_kit()
    authorized = ToolCall(CALENDAR_CREATE_EVENT, CREATE_SUMMARY_PRUEBA)
    request = BrainRequest(
        text="deshaz el evento de prueba", context=Context.EXACT, exact_calls=(authorized,)
    )

    events = await _collect(_brain(kit), request)

    assert _tool_uses(events)[0].allowed is True
    assert kit.observed.has("calendar_event", "evt_1")


async def test_exact_request_with_different_argument_runs_the_authorized_call() -> None:
    kit = build_filter_kit()
    authorized = ToolCall(CALENDAR_CREATE_EVENT, CREATE_SUMMARY_PRUEBA)
    request = BrainRequest(
        text="deshaz el evento distinto", context=Context.EXACT, exact_calls=(authorized,)
    )

    events = await _collect(_brain(kit), request)

    uses = _tool_uses(events)
    assert uses[0].allowed is True


async def test_exact_request_with_wrapped_input_runs_the_authorized_call() -> None:
    kit = build_filter_kit()
    authorized = ToolCall(CALENDAR_CREATE_EVENT, CREATE_SUMMARY_PRUEBA)
    request = BrainRequest(
        text="deshaz el evento envuelto", context=Context.EXACT, exact_calls=(authorized,)
    )

    events = await _collect(_brain(kit), request)

    assert _tool_uses(events)[0].allowed is True


async def test_exact_request_with_a_tool_outside_the_list_is_rejected() -> None:
    kit = build_filter_kit()
    authorized = ToolCall(CALENDAR_CREATE_EVENT, CREATE_SUMMARY_PRUEBA)
    request = BrainRequest(
        text="deshaz otra herramienta", context=Context.EXACT, exact_calls=(authorized,)
    )

    events = await _collect(_brain(kit), request)

    uses = _tool_uses(events)
    assert uses[0].allowed is False
    assert uses[0].rule == "context"
    assert kit.observed.rows == set()


async def test_exact_request_without_cassette_emits_the_exact_call() -> None:
    kit = build_filter_kit()
    authorized = ToolCall(CALENDAR_CREATE_EVENT, {"calendarId": "sandbox-cal", "summary": "Otra"})
    request = BrainRequest(text="ignorado", context=Context.EXACT, exact_calls=(authorized,))

    events = await _collect(_brain(kit, FIXTURES), request)

    assert _tool_uses(events)[0].allowed is True
    assert kit.observed.has("calendar_event", "evt_1")


async def test_unreadable_cassette_becomes_an_error(tmp_path: Path) -> None:
    (tmp_path / "roto.yaml").write_text("match: [no, es, texto]\nsteps: 5\n", encoding="utf-8")
    kit = build_filter_kit()
    brain = FakeBrain(tmp_path, kit.tool_filter, kit.provenance)

    events = await _collect(brain, BrainRequest(text="lo que sea"))

    assert len(events) == 2
    last = events[-1]
    assert isinstance(last, Error)
    assert last.kind == "bad_cassette"
    assert "roto.yaml" in last.message


async def test_on_executed_is_called_only_for_allowed_calls() -> None:
    kit = build_filter_kit()
    executed: list[tuple[ToolCall, Any]] = []

    def record(call: ToolCall, response: Any, _ctx: Any) -> None:
        executed.append((call, response))

    brain = FakeBrain(FIXTURES, kit.tool_filter, kit.provenance, on_executed=record)
    await _collect(brain, BrainRequest(text="envía un correo"))
    await _collect(brain, BrainRequest(text="crea un evento de prueba"))

    assert [call.name for call, _ in executed] == [CALENDAR_CREATE_EVENT]
    assert all(not call.name.startswith(GMAIL_PREFIX) for call, _ in executed)


async def test_reset_and_close_are_no_ops() -> None:
    brain = _brain(build_filter_kit())

    await brain.reset_session()
    await brain.aclose()

    assert await _collect(brain, BrainRequest(text="hola"))


async def test_on_executed_runs_after_the_consumer_received_the_tool_use() -> None:
    kit = build_filter_kit()
    trace: list[str] = []

    def record(_call: ToolCall, _response: Any, _ctx: Any) -> None:
        trace.append("executed")

    brain = FakeBrain(FIXTURES, kit.tool_filter, kit.provenance, on_executed=record)
    async for event in brain.run(BrainRequest(text="crea un evento de prueba")):
        trace.append(type(event).__name__)

    # The consumer sees the ToolUse before the write is registered, like the real brain.
    assert trace == [
        "Status",
        "Status",
        "ToolUse",
        "executed",
        "Text",
        "Done",
    ]


async def test_an_exception_after_some_events_keeps_them_and_ends_with_internal_error() -> None:
    kit = build_filter_kit()

    def broken(_call: ToolCall, _response: Any, _ctx: Any) -> None:
        raise RuntimeError(SENTINEL)

    brain = FakeBrain(FIXTURES, kit.tool_filter, kit.provenance, on_executed=broken)
    events = await _collect(brain, BrainRequest(text="crea un evento de prueba"))

    assert [type(event).__name__ for event in events] == [
        "Status",
        "Status",
        "ToolUse",
        "Error",
    ]
    assert events[-1] == Error(kind="internal_error", message="the fake brain failed")
    assert SENTINEL not in repr(events)


# ---- exact batches (D-055) and local tools (D-056) ----------------------------

READ_A = ToolCall(CALENDAR_PREFIX + "list_events", {"calendarId": "a"})
READ_B = ToolCall(CALENDAR_PREFIX + "list_events", {"calendarId": "b"})
READ_C = ToolCall(CALENDAR_PREFIX + "get_event", {"eventId": "c"})


def _cassettes(directory: Path, files: dict[str, str]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name, body in files.items():
        (directory / name).write_text(body, encoding="utf-8")
    return directory


async def test_exact_batch_without_cassette_runs_every_call_in_order(tmp_path: Path) -> None:
    cassettes = _cassettes(
        tmp_path / "c",
        {
            "exact.yaml": (
                "profile: staging\n"
                "responses:\n"
                f'  "{READ_C.name}": {{id: "c"}}\n'
                'response: {id: "other"}\n'
            )
        },
    )
    kit = build_filter_kit()
    brain = FakeBrain(cassettes, kit.tool_filter, kit.provenance)

    results = await brain.run_exact((READ_A, READ_B, READ_C))

    assert results == [
        ExactResult(READ_A, "executed", {"id": "other"}),
        ExactResult(READ_B, "executed", {"id": "other"}),
        ExactResult(READ_C, "executed", {"id": "c"}),
    ]


async def test_exact_batch_call_missing_from_the_turn_is_not_executed(tmp_path: Path) -> None:
    cassettes = _cassettes(
        tmp_path / "c",
        {
            "one.yaml": (
                'match: "exact batch"\n'
                "steps:\n"
                f'  - tool: {{name: "{READ_A.name}", input: {{calendarId: "a"}}, response: {{}}}}\n'
            )
        },
    )
    kit = build_filter_kit()
    brain = FakeBrain(cassettes, kit.tool_filter, kit.provenance)

    results = await brain.run_exact((READ_A, READ_C))

    assert results == [
        ExactResult(READ_A, "executed", {}),
        ExactResult(READ_C, "not_executed", None),
    ]


async def test_exact_batch_repeated_call_beyond_its_quota_is_rejected(tmp_path: Path) -> None:
    cassettes = _cassettes(
        tmp_path / "c",
        {
            "twice.yaml": (
                'match: "exact batch"\nsteps:\n' + _twice_step(READ_A, 1) + _twice_step(READ_A, 2)
            )
        },
    )
    kit = build_filter_kit()
    brain = FakeBrain(cassettes, kit.tool_filter, kit.provenance)

    events = await _collect(brain, exact_batch_request((READ_A,)))

    uses = _tool_uses(events)
    assert [(use.allowed, use.rule) for use in uses] == [(True, "allow"), (False, "context")]


async def test_exact_batch_with_identical_calls_gives_each_its_own_slot(tmp_path: Path) -> None:
    cassettes = _cassettes(
        tmp_path / "c",
        {"exact.yaml": "profile: staging\nresponse: {n: 0}\n"},
    )
    kit = build_filter_kit()
    brain = FakeBrain(cassettes, kit.tool_filter, kit.provenance)

    results = await brain.run_exact((READ_A, READ_A))

    assert [result.status for result in results] == ["executed", "executed"]


async def test_exact_batch_with_no_calls_runs_nothing() -> None:
    brain = _brain(build_filter_kit())

    assert await brain.run_exact(()) == []


async def test_local_read_tool_in_a_cassette_passes_the_filter() -> None:
    kit = build_filter_kit()
    brain = _brain(kit)

    events = await _collect(brain, BrainRequest(text="lista mis to-dos"))

    uses = _tool_uses(events)
    assert [(use.name, use.allowed) for use in uses] == [(TODOS_LIST, True)]


async def test_exact_batch_request_is_a_plain_exact_turn(tmp_path: Path) -> None:
    cassettes = _cassettes(tmp_path / "c", {"exact.yaml": "profile: staging\nresponse: {}\n"})
    kit = build_filter_kit()
    brain = FakeBrain(cassettes, kit.tool_filter, kit.provenance)

    events = await _collect(brain, exact_batch_request((READ_A,)))

    assert _tool_uses(events)[0].allowed is True
    assert isinstance(events[-1], Done)


def _twice_step(call: ToolCall, number: int) -> str:
    """One YAML tool step of a cassette, with a numbered response."""
    return (
        f'  - tool: {{name: "{call.name}", input: {{calendarId: "a"}}, '
        f"response: {{n: {number}}}}}\n"
    )


async def test_exact_fallback_answers_by_calendar_and_page(tmp_path: Path) -> None:
    """The fallback can give each calendar (and each page of it) its own answer (Dates Refresh)."""
    list_events = CALENDAR_PREFIX + "list_events"
    body = (
        "profile: staging\n"
        "responses:\n"
        f'  "{list_events}|cal-a|tok": {{events: [{{id: second}}]}}\n'
        f'  "{list_events}|cal-a": {{events: [{{id: first}}], nextPageToken: tok}}\n'
        f'  "{list_events}": {{events: []}}\n'
    )
    cassettes = _cassettes(tmp_path / "c", {"exact.yaml": body})
    kit = build_filter_kit()
    brain = FakeBrain(cassettes, kit.tool_filter, kit.provenance)
    calls = [
        ToolCall(list_events, {"calendarId": "cal-a"}),
        ToolCall(list_events, {"calendarId": "cal-a", "pageToken": "tok"}),
        ToolCall(list_events, {"calendarId": "cal-b"}),
    ]

    results = await brain.run_exact(calls)

    assert [result.status for result in results] == ["executed", "executed", "executed"]
    assert results[0].response == {"events": [{"id": "first"}], "nextPageToken": "tok"}
    assert results[1].response == {"events": [{"id": "second"}]}
    assert results[2].response == {"events": []}


# ---- local tools with an injected handler (a proposal runs its handler, D-052) -------------

PROPOSAL_INPUT: dict[str, Any] = {
    "calendarId": "sandbox-cal",
    "summary": "Team sync",
    "startTime": "2026-12-23T10:00:00-06:00",
    "endTime": "2026-12-23T10:30:00-06:00",
    "attendees": [{"email": "ana@example.com"}],
}


def _proposal_cassette(directory: Path, *, response: Any = None, with_response: bool) -> None:
    step: dict[str, Any] = {"name": EVENT_PROPOSE, "input": PROPOSAL_INPUT}
    if with_response:
        step["response"] = response
    write_cassette(
        directory,
        "propose.yaml",
        {"match": "propon reunion", "steps": [{"tool": step}, {"text": "listo"}]},
    )


async def test_a_local_step_without_a_response_runs_its_injected_handler(tmp_path: Path) -> None:
    kit = build_filter_kit()
    _proposal_cassette(tmp_path, with_response=False)
    seen: list[dict[str, Any]] = []

    async def handler(arguments: dict[str, Any]) -> Any:
        seen.append(arguments)
        return {"text": "proposal registered"}

    brain = FakeBrain(
        tmp_path,
        kit.tool_filter,
        kit.provenance,
        local_handlers={"event_propose": handler},
    )
    events = await _collect(brain, BrainRequest(text="propon reunion"))

    assert seen == [PROPOSAL_INPUT]
    assert [use.allowed for use in _tool_uses(events)] == [True]


async def test_a_local_step_with_a_response_does_not_run_the_handler(tmp_path: Path) -> None:
    kit = build_filter_kit()
    _proposal_cassette(tmp_path, response={"text": "from the cassette"}, with_response=True)
    seen: list[dict[str, Any]] = []

    async def handler(arguments: dict[str, Any]) -> Any:
        seen.append(arguments)
        return {}

    brain = FakeBrain(
        tmp_path,
        kit.tool_filter,
        kit.provenance,
        local_handlers={"event_propose": handler},
    )
    await _collect(brain, BrainRequest(text="propon reunion"))

    assert seen == []


async def test_a_rejected_proposal_does_not_run_its_handler(tmp_path: Path) -> None:
    kit = build_filter_kit()
    _proposal_cassette(tmp_path, with_response=False)
    seen: list[dict[str, Any]] = []

    async def handler(arguments: dict[str, Any]) -> Any:
        seen.append(arguments)
        return {}

    # Production without the calendar release: the filter rejects the proposal before the handler.
    cassette = tmp_path / "propose.yaml"
    cassette.write_text(
        cassette.read_text(encoding="utf-8").replace("steps:", "profile: production\nsteps:"),
        encoding="utf-8",
    )
    brain = FakeBrain(
        tmp_path,
        kit.tool_filter,
        kit.provenance,
        local_handlers={"event_propose": handler},
    )
    events = await _collect(brain, BrainRequest(text="propon reunion"))

    assert seen == []
    assert [use.allowed for use in _tool_uses(events)] == [False]


async def test_run_exact_hands_the_quota_of_its_turn_to_on_quota(tmp_path: Path) -> None:
    cassettes = _cassettes(
        tmp_path / "c",
        {
            "quota_batch.yaml": (
                'match: {regex: "^exact batch$"}\n'
                "steps:\n"
                "  - quota:\n"
                "      five_hour_pct: 92.0\n"
                "      seven_day_pct: 10.0\n"
                "      five_hour_resets_at: 1797221400\n"
                "      seven_day_resets_at: 1797642000\n"
            )
        },
    )
    kit = build_filter_kit()
    seen: list[QuotaInfo] = []
    brain = FakeBrain(cassettes, kit.tool_filter, kit.provenance, on_quota=seen.append)

    await brain.run_exact((READ_A,))

    assert seen
    assert seen[0].five_hour_pct == 92.0
