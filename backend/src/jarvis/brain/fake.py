"""``FakeBrain``: a brain that replays YAML cassettes, for tests and for the local dev server.

Each ``*.yaml`` file in the cassette folder is one scripted turn. ``match`` is the exact text
of the order, or ``{regex: ...}`` (searched in the text). ``steps`` is a list of exactly one of:

- ``text: "..."``: a ``Text`` event.
- ``tool: {name, input, response}``: a tool call. It goes through the same ``ToolGate`` as the
  SDK's hooks; ``post_tool_use`` runs only if it is allowed (no execution happens here).
- ``quota: {five_hour_pct, seven_day_pct, five_hour_resets_at, seven_day_resets_at}``: a ``Quota``.
- ``error: {kind, message}``: an ``Error``; the turn ends there.

Optional top-level ``profile`` (``staging`` by default) sets the profile of the filter context.
``exact.yaml`` is not a turn: it is the fallback for an exact request that matches no cassette.
The authorized call then runs as a tool step, with the configured ``response``.

The fake never reads a real connector and never touches the Agent SDK.
"""

import re
from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Any, Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from jarvis.brain.base import (
    BrainEvent,
    BrainRequest,
    Done,
    Error,
    Quota,
    QuotaInfo,
    Status,
    Text,
    ToolUse,
)
from jarvis.brain.hooks import OnExecuted, ToolGate
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Context, FilterContext, ToolCall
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
    ) -> None:
        self._dir = cassette_dir
        self._gate = ToolGate(tool_filter, provenance, on_executed=on_executed)

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        # Lazy, like the real brain: each event is yielded before the next step runs, so a
        # tool's post_tool_use (and its on_executed) happens after the consumer got its ToolUse.
        try:
            for event in self._events(request):
                yield event
        except Exception:
            yield Error(kind="internal_error", message="the fake brain failed")

    async def reset_session(self) -> None:
        """A fake has no session to reset."""

    async def aclose(self) -> None:
        """A fake holds nothing to close."""

    # ---- private ------------------------------------------------------------

    def _events(self, request: BrainRequest) -> Iterator[BrainEvent]:
        yield Status(state="thinking")
        try:
            loaded = _load(self._dir)
        except _BadCassette as exc:
            yield Error(kind="bad_cassette", message=str(exc))
            return

        cassette = _select(loaded, request.text)
        if cassette is not None:
            profile, steps = cassette.profile, cassette.steps
        elif request.context is Context.EXACT and request.exact_call is not None:
            profile = loaded.fallback.profile
            steps = [_exact_step(request.exact_call, loaded.fallback.response)]
        else:
            yield Error(kind="no_cassette", message="no cassette matches this order")
            return

        ctx = FilterContext(context=request.context, profile=profile, exact_call=request.exact_call)
        for step in steps:
            if step.text is not None:
                yield Text(delta=step.text)
            elif step.tool is not None:
                yield from self._tool(step.tool, ctx)
            elif step.quota is not None:
                yield Quota(info=_quota(step.quota))
            elif step.error is not None:
                yield Error(kind=step.error.kind, message=step.error.message)
                return
        yield Done(session_id=None)

    def _tool(self, step: _ToolStep, ctx: FilterContext) -> Iterator[BrainEvent]:
        call = ToolCall(name=step.name, input=step.input)
        decision = self._gate.pre_tool_use(call, ctx)
        yield Status(state="acting")
        yield ToolUse(
            name=call.name, allowed=decision.allow, reason=decision.reason, rule=decision.rule
        )
        # Runs when the consumer asks for the next event: the ToolUse has already been received.
        if decision.allow:
            self._gate.post_tool_use(call, step.response, ctx)


def _select(loaded: _Loaded, text: str) -> _Cassette | None:
    for _name, cassette in loaded.cassettes:
        if _matches(cassette.match, text):
            return cassette
    return None


def _exact_step(call: ToolCall, response: Any) -> _Step:
    return _Step(tool=_ToolStep(name=call.name, input=dict(call.input), response=response))


def _quota(step: _QuotaStep) -> QuotaInfo:
    return QuotaInfo(
        five_hour_pct=step.five_hour_pct,
        seven_day_pct=step.seven_day_pct,
        five_hour_resets_at=step.five_hour_resets_at,
        seven_day_resets_at=step.seven_day_resets_at,
    )
