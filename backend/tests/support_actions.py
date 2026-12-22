"""Helpers for the actions tests: FakeBrain over a real filter, a SQLite store and a clock.

A plain module (not conftest) so that tests can import these helpers directly.
Cassettes are written into ``tmp_path`` per test; nothing here touches connectors or ``data/``.
"""

import sqlite3
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import yaml

from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import ActionChange, ActionsService
from jarvis.brain.base import Brain, BrainEvent, BrainRequest
from jarvis.brain.fake import FakeBrain
from jarvis.config.schemas import Releases, Sandbox
from jarvis.mail.passes import MailPasses
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import ActionsRepository, ObservedResourcesRepository
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.photos import EventPhoto
from jarvis.tools.provenance import Provenance

STAGING_SANDBOX = Sandbox(calendar_id="sandbox-cal", gmail_label="jarvis-test")
SANDBOX_PAGE = "aaaaaaaabbbbccccddddeeeeeeeeeeee"
SENTINEL = "SENTINEL-7f3a9c"
START = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, now: datetime = START) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


def open_store(path: Path) -> sqlite3.Connection:
    conn = connect(path)
    migrate(conn)
    return conn


def write_cassette(directory: Path, name: str, data: Mapping[str, Any]) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text(yaml.safe_dump(dict(data)), encoding="utf-8")


def chat_cassette(
    directory: Path, name: str, match: str, tool: str, tool_input: Mapping[str, Any], response: Any
) -> None:
    """One turn: a single tool step with its simulated response, then a text."""
    write_cassette(
        directory,
        name,
        {
            "match": match,
            "profile": "staging",
            "steps": [
                {"tool": {"name": tool, "input": dict(tool_input), "response": response}},
                {"text": "done"},
            ],
        },
    )


def exact_cassette(directory: Path, *, profile: str = "staging", response: Any = None) -> None:
    """The fallback for exact orders: the authorized call runs with this response."""
    write_cassette(directory, "exact.yaml", {"profile": profile, "response": response})


def make_registry(
    conn: sqlite3.Connection, clock: FakeClock, *, passes: MailPasses | None = None
) -> ActionsRegistry:
    """``passes`` gives the labels a mail pass read, for the Gmail trash inverses (D-085)."""
    labels = passes.labels_before if passes is not None else None
    return ActionsRegistry(ActionsRepository(conn), clock=clock, previous_labels=labels)


def make_observed(conn: sqlite3.Connection) -> ObservedResourcesRepository:
    return ObservedResourcesRepository(conn)


def make_brain(
    cassette_dir: Path,
    registry: ActionsRegistry,
    observed: ObservedResourcesRepository,
    *,
    sandbox: Sandbox | None = STAGING_SANDBOX,
    releases: Releases | None = None,
    passes: MailPasses | None = None,
) -> FakeBrain:
    """FakeBrain with the real filter. The wiring is the one of the runtime (no circularity)."""
    provenance = Provenance(sandbox, observed, mail_passes=passes)
    tool_filter = ToolFilter(
        CATALOG,
        releases or Releases(),
        provenance,
        registry.is_jarvis_event,
        event_photo=_known_photo,
    )
    return FakeBrain(cassette_dir, tool_filter, provenance, on_executed=registry.record_executed)


def _known_photo(calendar: str | None, event_id: str) -> EventPhoto:
    """Any event has a photo with every editable field (D-068): the action tests need no more."""
    return EventPhoto(fields=dict(KNOWN_PHOTO_FIELDS))


KNOWN_PHOTO_FIELDS: dict[str, object] = {
    "summary": "Team sync",
    "startTime": "2026-12-23T10:00:00-06:00",
    "endTime": "2026-12-23T10:30:00-06:00",
    "allDay": False,
    "location": None,
    "description": "",
}


def make_service(
    registry: ActionsRegistry,
    brain: Brain | Callable[[], Brain],
    clock: FakeClock,
    changes: list[ActionChange],
) -> ActionsService:
    return ActionsService(registry, brain, changes.append, clock=clock)


class RecordingBrain:
    """Wraps a brain and records every request it receives (to prove a brain did not run)."""

    def __init__(self, inner: Brain) -> None:
        self._inner = inner
        self.requests: list[BrainRequest] = []

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.requests.append(request)
        async for event in self._inner.run(request):
            yield event

    async def reset_session(self) -> None:
        await self._inner.reset_session()

    async def aclose(self) -> None:
        await self._inner.aclose()


@dataclass
class ScriptedBrain:
    """A brain that replays fixed events (or raises), for failure paths of the service."""

    events: list[BrainEvent] = field(default_factory=list)
    raises: bool = False
    requests: list[BrainRequest] = field(default_factory=list)

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.requests.append(request)
        if self.raises:
            raise RuntimeError("the brain crashed")
        for event in self.events:
            yield event

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""
