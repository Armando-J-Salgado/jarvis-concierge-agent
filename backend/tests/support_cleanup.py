"""Helpers for the inbox cleanup tests (plan phase 4, § 7): scripted Gmail answers for the exact
batches, a model stub that answers through the real ``BatchClassifier``, a brain stub that runs the
undo calls through the registry hook, and a factory for the service. Nothing here calls Gmail, the
model or the Agent SDK (D-012)."""

import re
import sqlite3
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from support_actions import FakeClock, make_registry, open_store

from jarvis.actions.registry import ActionsRegistry
from jarvis.actions.service import ActionsService
from jarvis.brain.base import BrainEvent, BrainRequest, Done, ExactResult
from jarvis.config.schemas import MailRules
from jarvis.events.schema import Event
from jarvis.mail.classify import BatchClassifier
from jarvis.mail.cleanup import CleanupService
from jarvis.mail.passes import MailPasses
from jarvis.tools.model import Context, ExactBudget, FilterContext, Profile, ToolCall
from jarvis.tools.names import GMAIL_LIST_LABELS, GMAIL_SEARCH_THREADS

GMAIL = "mcp__claude_ai_Gmail__"
ESEN_ID = "Label_41"
LABELS: dict[str, Any] = {
    "labels": [{"labelId": ESEN_ID, "name": "jarvis-test/ESEN", "labelType": "user"}]
}
RULES = MailRules.model_validate(
    {
        "always_important": [{"sender": "@uni.example.edu"}],
        "junk": [{"subject": "[PROMO-TEST]"}],
        "labels": [{"label": "jarvis-test/ESEN", "subject": "[ESEN-TEST]"}],
    }
)
PROMOTIONS = ("INBOX", "UNREAD", "CATEGORY_PROMOTIONS")
UPDATES = ("INBOX", "UNREAD", "CATEGORY_UPDATES")
SOCIAL = ("INBOX", "UNREAD", "CATEGORY_SOCIAL")


def raw(
    number: int,
    *,
    labels: Sequence[str] = PROMOTIONS,
    sender: str = "shop@example.net",
    subject: str = "Oferta",
) -> dict[str, Any]:
    """One message as ``search_threads`` returns it (the captured shape, plan § 1.3)."""
    return {
        "id": f"msg{number:04d}",
        "threadId": f"thr{number:04d}",
        "sender": sender,
        "addressDisplayNames": [],
        "toRecipients": [],
        "subject": subject,
        "snippet": f"texto {number}",
        "date": "2026-12-21T09:00:00Z",
        "internalDate": "1797800400000",
        "historyId": "1",
        "labelIds": list(labels),
    }


def page(messages: Sequence[dict[str, Any]], next_token: str | None = None) -> dict[str, Any]:
    answer: dict[str, Any] = {
        "resultCountEstimate": str(len(messages)),
        "threads": [{"id": m["threadId"], "messageCount": 1, "messages": [m]} for m in messages],
    }
    if next_token is not None:
        answer["nextPageToken"] = next_token
    return answer


@dataclass
class Gmail:
    """Scripted answers of the exact batches. ``pages`` maps a ``pageToken`` ('' for the first page)
    to a search answer. ``writes`` is every write that executed; ``fail_writes`` names the messages
    whose writes do not run; ``fail_reads`` the tokens whose search fails."""

    pages: dict[str, dict[str, Any]]
    writes: list[ToolCall] = field(default_factory=list)
    reads: list[ToolCall] = field(default_factory=list)
    batch_sizes: list[int] = field(default_factory=list)
    fail_writes: set[str] = field(default_factory=set)
    fail_reads: set[str] = field(default_factory=set)

    async def run_exact(self, calls: Sequence[ToolCall]) -> list[ExactResult]:
        writes_in_batch = [
            c for c in calls if c.name not in (GMAIL_SEARCH_THREADS, GMAIL_LIST_LABELS)
        ]
        if writes_in_batch:
            self.batch_sizes.append(len(writes_in_batch))
        results: list[ExactResult] = []
        for call in calls:
            if call.name == GMAIL_SEARCH_THREADS:
                self.reads.append(call)
                token = str(call.input.get("pageToken", ""))
                if token in self.fail_reads:
                    results.append(ExactResult(call, "failed", {"error": "unavailable"}))
                else:
                    results.append(ExactResult(call, "executed", self.pages.get(token, {})))
            elif call.name == GMAIL_LIST_LABELS:
                results.append(ExactResult(call, "executed", LABELS))
            elif str(call.input.get("messageId")) in self.fail_writes:
                results.append(ExactResult(call, "not_executed", None))
            else:
                self.writes.append(call)
                results.append(ExactResult(call, "executed", {}))
        return results

    def written_ids(self) -> list[str]:
        return [str(call.input["messageId"]) for call in self.writes]


class Model:
    """Answers each classification batch with the classes it was given. ``calls`` keeps the ids of
    every batch, so a test can check what the model was asked (and that it was not asked again)."""

    def __init__(self, classifier: BatchClassifier, classes: Mapping[str, str]) -> None:
        self._classifier = classifier
        self._classes = dict(classes)
        self.calls: list[list[str]] = []

    async def run(self, text: str) -> bool:
        ids = re.findall(r'"id": "([^"]+)"', text)
        self.calls.append(ids)
        self._classifier.record(
            {"classes": [{"id": i, "class": self._classes[i]} for i in ids if i in self._classes]}
        )
        return True


class UndoBrain:
    """Runs every call of an exact request through the registry hook, as the real brain does."""

    def __init__(self, registry: ActionsRegistry) -> None:
        self._registry = registry
        self.requests: list[BrainRequest] = []

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.requests.append(request)
        budget = ExactBudget(request.exact_calls, undo=request.undo)
        ctx = FilterContext(Context.EXACT, "staging", budget)
        for call in request.exact_calls:
            self._registry.record_executed(call, {}, ctx)
        yield Done(session_id=None)

    async def reset_session(self) -> None:
        """A stub holds no session."""

    async def aclose(self) -> None:
        """A stub holds nothing to close."""


@dataclass
class Bench:
    """Everything a cleanup test needs, wired as the application wires it."""

    service: CleanupService
    registry: ActionsRegistry
    passes: MailPasses
    gmail: Gmail
    model: Model
    undo: UndoBrain
    events: list[Event]
    clock: FakeClock
    conn: sqlite3.Connection


def make_bench(
    tmp_path: Path,
    gmail: Gmail,
    *,
    classes: Mapping[str, str] | None = None,
    quota: list[float | None] | None = None,
    writes_allowed: bool = True,
    profile: Profile = "staging",
) -> Bench:
    """The cleanup service over the scripted Gmail, the stub model and a real store and registry.
    ``quota`` is read in order (the last value repeats); None means unknown usage."""
    conn = open_store(tmp_path / "jarvis.db")
    clock = FakeClock()
    passes = MailPasses()
    registry = make_registry(conn, clock, passes=passes)
    classifier = BatchClassifier()
    model = Model(classifier, classes or {})
    undo = UndoBrain(registry)
    events: list[Event] = []
    values = list(quota) if quota is not None else [10.0]

    def next_quota() -> float | None:
        return values.pop(0) if len(values) > 1 else values[0]

    actions = ActionsService(registry, undo, _ignore, clock=clock)
    service = CleanupService(
        conn,
        run_exact=gmail.run_exact,
        run_classify=model.run,
        passes=passes,
        registry=registry,
        actions=actions,
        classifier=classifier,
        publish=events.append,
        clock=clock,
        profile=profile,
        sandbox_label="jarvis-test",
        rules=lambda: RULES,
        rule_labels=lambda: ("jarvis-test/ESEN",),
        writes_allowed=writes_allowed,
        quota=next_quota,
    )
    return Bench(service, registry, passes, gmail, model, undo, events, clock, conn)


def _ignore(_change: object) -> None:
    return None


def pending_question(bench: Bench, message_id: str) -> None:
    """A doubtful message that already has a pending question (D-082)."""
    bench.registry.ask(
        message_id=message_id,
        sender="shop@example.net",
        subject="Oferta",
        snippet="texto",
    )
