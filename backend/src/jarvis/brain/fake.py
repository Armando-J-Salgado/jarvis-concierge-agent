"""``FakeBrain``: a brain that replays YAML cassettes, for tests and for the local dev server.

Each ``*.yaml`` file in the cassette folder is one scripted turn. ``match`` is the exact text
of the order, or ``{regex: ...}`` (searched in the text). ``steps`` is a list of exactly one of:

- ``text: "..."``: a ``Text`` event.
- ``tool: {name, input, response}``: a tool call. It goes through the same ``ToolGate`` as the
  SDK's hooks; ``post_tool_use`` runs only if it is allowed. A local tool (``mcp__jarvis__``)
  without a ``response`` runs its injected handler instead, as the SDK would (D-052: a proposal
  registers itself through its handler). Without a handler, nothing runs.
- ``quota: {five_hour_pct, seven_day_pct, five_hour_resets_at, seven_day_resets_at}``: a ``Quota``.
- ``error: {kind, message}``: an ``Error``; the turn ends there.

Optional top-level ``profile`` (``staging`` by default) sets the profile of the filter context.
``exact.yaml`` is not a turn: it is the fallback for an exact request that matches no cassette.
The authorized call then runs as a tool step, with the configured ``response``.

The fake never reads a real connector and never touches the Agent SDK.
"""

import re
from collections.abc import AsyncIterator, Callable, Sequence
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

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
from jarvis.brain.hooks import ExactCollector, OnExecuted, ToolGate, drain_exact
from jarvis.brain.local_tools import LocalHandlers
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, ExactBudget, FilterContext, ToolCall
from jarvis.tools.names import LOCAL_PREFIX
from jarvis.tools.provenance import Provenance

FALLBACK_FILE = "exact.yaml"


class _BadCassette(Exception):
    """A cassette file cannot be read or does not match the schema. The message names the file."""


class _Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _RegexMatch(_Schema):
    regex: str

    @field_validator("regex")
    @classmethod
    def _compiles(cls, value: str) -> str:
        re.compile(value)
        return value


class _ToolStep(_Schema):
    name: str
    input: dict[str, Any] = Field(default_factory=dict)
    response: Any = None


class _QuotaStep(_Schema):
    five_hour_pct: float | None = None
    seven_day_pct: float | None = None
    five_hour_resets_at: int | None = None
    seven_day_resets_at: int | None = None


class _ErrorStep(_Schema):
    kind: str
    message: str = ""


class _Step(_Schema):
    text: str | None = None
    tool: _ToolStep | None = None
    quota: _QuotaStep | None = None
    error: _ErrorStep | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        given = [
            part for part in (self.text, self.tool, self.quota, self.error) if part is not None
        ]
        if len(given) != 1:
            raise ValueError("each step needs exactly one of text, tool, quota or error")
        return self


class _Cassette(_Schema):
    match: str | _RegexMatch
    profile: Literal["staging", "production"] = "staging"
    steps: list[_Step]


class _Fallback(_Schema):
    profile: Literal["staging", "production"] = "staging"
    response: Any = None
    responses: dict[str, Any] = Field(default_factory=dict)

    def response_for(
        self, tool_name: str, calendar_id: str | None = None, page_token: str | None = None
    ) -> Any:
        """The configured answer for a call. Keys are tried from the most to the least specific:
        ``tool|calendar|page``, ``tool|calendar``, ``tool``; then the single ``response``."""
        if calendar_id is not None and page_token is not None:
            key = f"{tool_name}|{calendar_id}|{page_token}"
            if key in self.responses:
                return self.responses[key]
        if calendar_id is not None:
            key = f"{tool_name}|{calendar_id}"
            if key in self.responses:
                return self.responses[key]
        return self.responses.get(tool_name, self.response)


class _Loaded:
    def __init__(self, cassettes: Sequence[tuple[str, _Cassette]], fallback: _Fallback) -> None:
        self.cassettes = cassettes
        self.fallback = fallback


def _load(cassette_dir: Path) -> _Loaded:
    """Read every cassette, in file-name order. Any bad file fails the whole load."""
    cassettes: list[tuple[str, _Cassette]] = []
    fallback = _Fallback()
    for path in sorted(cassette_dir.glob("*.yaml")):
        raw = _read_yaml(path)
        try:
            if path.name == FALLBACK_FILE:
                fallback = _Fallback.model_validate(raw)
            else:
                cassettes.append((path.name, _Cassette.model_validate(raw)))
        except ValidationError as exc:
            raise _BadCassette(f"{path.name} does not match the cassette schema") from exc
    return _Loaded(cassettes, fallback)


def _read_yaml(path: Path) -> object:
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise _BadCassette(f"{path.name} could not be read") from exc


def _matches(match: str | _RegexMatch, text: str) -> bool:
    if isinstance(match, str):
        return text == match
    return re.search(match.regex, text) is not None


class FakeBrain:
    """Replays cassettes through the same ``ToolGate`` as the real brain."""

    def __init__(
        self,
        cassette_dir: Path,
        tool_filter: ToolFilter,
        provenance: Provenance,
        *,
        on_executed: OnExecuted | None = None,
        local_handlers: LocalHandlers | None = None,
        on_quota: Callable[[QuotaInfo], None] | None = None,
    ) -> None:
        self._dir = cassette_dir
        self._gate = ToolGate(tool_filter, provenance, on_executed=on_executed)
        self._on_quota = on_quota
        # Keyed by the full name the model sees (``mcp__jarvis__<name>``), as the filter does.
        self._local: dict[str, Any] = {
            LOCAL_PREFIX + name: handler for name, handler in (local_handlers or {}).items()
        }

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        async for event in self._turn(request, None):
            yield event

    async def run_exact(
        self,
        calls: Sequence[ToolCall],
        *,
        timeout: float = DEFAULT_EXACT_TIMEOUT,
        context: Context = Context.EXACT,
    ) -> list[ExactResult]:
        async def once(batch: Sequence[ToolCall]) -> list[ExactResult]:
            collector = ExactCollector(batch)
            request = exact_batch_request(batch, context)
            await drain_exact(self._turn(request, collector), timeout, on_quota=self._on_quota)
            return collector.results()

        return await run_missing_once_more(calls, once)

    async def reset_session(self) -> None:
        """A fake has no session to reset."""

    async def aclose(self) -> None:
        """A fake holds nothing to close."""

    # ---- private ------------------------------------------------------------

    async def _turn(
        self, request: BrainRequest, collector: ExactCollector | None
    ) -> AsyncIterator[BrainEvent]:
        # Lazy, like the real brain: each event is yielded before the next step runs, so a
        # tool's post_tool_use (and its on_executed) happens after the consumer got its ToolUse.
        try:
            async for event in self._events(request, collector):
                yield event
        except Exception:
            yield Error(kind="internal_error", message="the fake brain failed")

    async def _events(
        self, request: BrainRequest, collector: ExactCollector | None
    ) -> AsyncIterator[BrainEvent]:
        yield Status(state="thinking")
        try:
            loaded = _load(self._dir)
        except _BadCassette as exc:
            yield Error(kind="bad_cassette", message=str(exc))
            return

        cassette = _select(loaded, request.text)
        if cassette is not None:
            profile, steps = cassette.profile, cassette.steps
        elif request.exact_calls:
            profile = loaded.fallback.profile
            steps = [
                _exact_step(call, loaded.fallback.response_for(*_answer_keys(call)))
                for call in request.exact_calls
            ]
        else:
            yield Error(kind="no_cassette", message="no cassette matches this order")
            return

        budget = (
            ExactBudget(request.exact_calls, undo=request.undo) if request.exact_calls else None
        )
        ctx = FilterContext(context=request.context, profile=profile, exact_budget=budget)
        for step in steps:
            if step.text is not None:
                yield Text(delta=step.text)
            elif step.tool is not None:
                async for event in self._tool(step.tool, ctx, collector):
                    yield event
            elif step.quota is not None:
                yield Quota(info=_quota(step.quota))
            elif step.error is not None:
                yield Error(kind=step.error.kind, message=step.error.message)
                return
        yield Done(session_id=None)

    async def _tool(
        self, step: _ToolStep, ctx: FilterContext, collector: ExactCollector | None
    ) -> AsyncIterator[BrainEvent]:
        call = ToolCall(name=step.name, input=step.input)
        chosen, decision = self._gate.decide(call, ctx)
        yield Status(state="acting")
        yield ToolUse(
            name=call.name, allowed=decision.allow, reason=decision.reason, rule=decision.rule
        )
        # Runs when the consumer asks for the next event: the ToolUse has already been received.
        if decision.allow:
            response = step.response
            handler = self._local.get(chosen.name)
            if handler is not None and "response" not in step.model_fields_set:
                response = await handler(dict(chosen.input))
            self._gate.post_tool_use(chosen, response, ctx, collector)


def _select(loaded: _Loaded, text: str) -> _Cassette | None:
    for _name, cassette in loaded.cassettes:
        if _matches(cassette.match, text):
            return cassette
    return None


def _answer_keys(call: ToolCall) -> tuple[str, str | None, str | None]:
    """The tool name, calendar id and page token of a call, for the fallback lookup."""
    calendar = call.input.get("calendarId")
    page = call.input.get("pageToken")
    return (
        call.name,
        calendar if isinstance(calendar, str) else None,
        page if isinstance(page, str) else None,
    )


def _exact_step(call: ToolCall, response: Any) -> _Step:
    return _Step(tool=_ToolStep(name=call.name, input=dict(call.input), response=response))


def _quota(step: _QuotaStep) -> QuotaInfo:
    return QuotaInfo(
        five_hour_pct=step.five_hour_pct,
        seven_day_pct=step.seven_day_pct,
        five_hour_resets_at=step.five_hour_resets_at,
        seven_day_resets_at=step.seven_day_resets_at,
    )
