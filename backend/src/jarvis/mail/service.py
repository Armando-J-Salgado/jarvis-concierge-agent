"""MailTriageService: one triage pass of the new unread mail (plan phase 4, § 5, D-079 to D-086).

A pass runs in the queue, one job at a time (D-048). It opens the mail pass (``mail/passes.py``),
reads the unread inbox in one exact batch (``search_threads`` and ``list_labels``, D-083), decides
each message with the rules and, for what they leave open, the model in batches of 25 (D-080),
and runs every write of the pass in one exact batch (D-055). Each write is recorded as an action
with its inverse (D-049). The pass closes at the end, even when it fails.

The state is saved only when the pass ends: the marker and the ids already seen are what the next
pass reads from. A failed pass saves ``failed`` and keeps the previous marker, so nothing is lost.
Nothing here logs a sender, a subject or a snippet: counts and codes only (D-050).
"""

import logging
import sqlite3
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import uuid4

from jarvis.actions.registry import ActionsRegistry, is_connector_error
from jarvis.brain.base import ExactResult
from jarvis.config.schemas import MailRules
from jarvis.events.schema import Clock, Event, PanelEvent, PanelPayload
from jarvis.mail.classify import BATCH_SIZE, BatchClassifier, classify_text
from jarvis.mail.context import write_context
from jarvis.mail.model import MailMessage
from jarvis.mail.passes import MailPass, MailPasses, PassAlreadyOpenError
from jarvis.mail.plan import Decision, PlannedWrite, decide, planned_writes
from jarvis.mail.rules import RuleVerdict, evaluate
from jarvis.mail.seen import SeenStore
from jarvis.mail.store import COUNT_KEYS, NO_COUNTS, MailState, MailStore, MessageResult
from jarvis.tools.model import Context, FilterContext, Profile, ToolCall
from jarvis.tools.names import GMAIL_LIST_LABELS, GMAIL_SEARCH_THREADS
from jarvis.tools.responses import gmail_labels, gmail_messages_read, gmail_next_page

MAIL_LOGGER = "jarvis.mail"
PANEL_NAME = "mail"
# At most this many messages per pass; the rest wait for the next Refresh (D-083).
MAX_PER_PASS = 50
PAGE_SIZE = 50

ExactRunner = Callable[[Sequence[ToolCall]], Awaitable[list[ExactResult]]]
# Runs the classification text as one mail-context request; True when the brain finished it.
ClassifyRunner = Callable[[str], Awaitable[bool]]


class _PassError(Exception):
    """A read the pass cannot use. The pass saves ``failed``; the reason is a code."""


@dataclass(frozen=True)
class _Plan:
    """What a pass does with one decided message: its writes and the own-label names missing."""

    decision: Decision
    writes: tuple[PlannedWrite, ...]
    missing: tuple[str, ...]


@dataclass
class _Executed:
    """What the write batch of a pass did: the calls that ran by kind, the own labels applied per
    message, and the messages whose write did not run (``failed``)."""

    kinds: dict[str, int] = field(default_factory=lambda: {"read": 0, "trash": 0, "label": 0})
    labels: dict[str, tuple[str, ...]] = field(default_factory=dict)
    status: dict[str, str] = field(default_factory=dict)
    # The messages Jarvis marked read in the pass (D-096: their read mark in the seen mail).
    read_ids: set[str] = field(default_factory=set)

    @property
    def failed(self) -> int:
        """The messages with a write that did not run."""
        return len(self.status)


class MailTriageService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        run_exact: ExactRunner,
        run_classify: ClassifyRunner,
        passes: MailPasses,
        registry: ActionsRegistry,
        classifier: BatchClassifier,
        publish: Callable[[Event], object],
        clock: Clock,
        profile: Profile,
        sandbox_label: str,
        rules: MailRules,
        enabled: bool,
        handled: Callable[[], frozenset[str]] | None = None,
    ) -> None:
        """``enabled`` is False when the profile does not release mail (production before D-028's
        release): then a pass reads nothing. ``sandbox_label`` scopes staging to its label.
        ``handled`` gives the ids the inbox cleanup already wrote or found gone: a pass skips them
        (plan phase 4, § 7)."""
        self._store = MailStore(conn)
        self._seen = SeenStore(conn)
        self._run_exact = run_exact
        self._run_classify = run_classify
        self._passes = passes
        self._registry = registry
        self._classifier = classifier
        self._publish = publish
        self._clock = clock
        self._profile = profile
        self._sandbox_label = sandbox_label
        self._rules = rules
        self._enabled = enabled
        self._handled = handled
        self._rule_labels = tuple(sorted({rule.label for rule in rules.labels}))
        self._chat = FilterContext(Context.CHAT, profile, None)
        self._logger = logging.getLogger(MAIL_LOGGER)

    @property
    def enabled(self) -> bool:
        return self._enabled

    @property
    def rules(self) -> MailRules:
        """The rules in use now (reglas-correo.yaml as last loaded or changed, D-087)."""
        return self._rules

    @property
    def rule_labels(self) -> tuple[str, ...]:
        """The own-label names the rules use: the labels a pass resolves (D-079)."""
        return self._rule_labels

    def set_rules(self, rules: MailRules) -> None:
        """Use ``rules`` from the next pass on. An accepted proposal reloads them (D-087)."""
        self._rules = rules
        self._rule_labels = tuple(sorted({rule.label for rule in rules.labels}))

    # ---- reads -------------------------------------------------------------

    def panel_data(self) -> dict[str, Any]:
        """The contract of ``GET /mail`` and of the ``mail`` panel: the last pass."""
        state = self._store.state()
        return {
            "updated_at": state.updated_at,
            "status": state.status,
            "counts": {key: int(state.counts.get(key, 0)) for key in COUNT_KEYS},
            "more": state.more,
            "missing_labels": list(state.missing_labels),
        }

    # ---- the pass ----------------------------------------------------------

    async def refresh(self, days: int | None = None) -> None:
        """One triage pass (D-083). Without a marker it needs ``days``; without either it saves
        ``no_baseline`` and reads nothing. Never raises: a failure is saved as ``failed``."""
        if not self._enabled:
            self._logger.info("mail triage skipped", extra={"event": "mail", "reason": "profile"})
            return
        previous = self._store.state()
        if previous.marker_epoch is None and days is None:
            self._save(replace(MailState(), updated_at=self._now(), status="no_baseline"))
            return
        clause = (
            f"after:{previous.marker_epoch}"
            if previous.marker_epoch is not None
            else f"newer_than:{days}d"
        )
        try:
            mail_pass = self._passes.open(self._rule_labels)
        except PassAlreadyOpenError:
            self._logger.warning("mail triage skipped", extra={"event": "mail", "reason": "pass"})
            return
        try:
            state = await self._pass(self._query(clause), previous, uuid4().hex, mail_pass)
        except Exception as exc:
            self._logger.error(
                "mail triage failed", extra={"event": "mail", "reason": type(exc).__name__}
            )
            state = replace(previous, updated_at=self._now(), status="failed", counts=NO_COUNTS)
        finally:
            self._passes.close()
        self._save(state)

    async def _pass(
        self, query: str, previous: MailState, pass_id: str, mail_pass: MailPass
    ) -> MailState:
        started = self._clock()
        search, labels = await self._read(query)
        if not _executed(search):
            raise _PassError("read_failed")
        read = gmail_messages_read(search.response)
        if read is None:
            raise _PassError("unreadable")
        label_ids = gmail_labels(labels.response) if _executed(labels) else {}
        # The reads of the pass fill it (D-079), as the provenance hook does too. The first reading
        # of a message is the one kept, so the photo of a trash (D-085) never changes.
        mail_pass.observe(read.messages)
        mail_pass.resolve_labels(label_ids)
        seen_before = set(previous.seen)
        handled = frozenset() if self._handled is None else self._handled()
        unseen = [
            message
            for message in read.messages
            if message.id not in seen_before and message.id not in handled
        ]
        batch = unseen[:MAX_PER_PASS]
        more = gmail_next_page(search.response) is not None or len(unseen) > MAX_PER_PASS

        verdicts = {message.id: evaluate(message, self._rules) for message in batch}
        model_classes, model_failed = await self._classify(
            [message for message in batch if verdicts[message.id].klass is None]
        )
        decisions: list[Decision] = []
        for message in batch:
            verdict: RuleVerdict = verdicts[message.id]
            decisions.append(
                decide(
                    message,
                    rule_class=verdict.klass,
                    rule_labels=verdict.labels,
                    model_class=model_classes.get(message.id),
                    model_failed=message.id in model_failed,
                )
            )
        plans = [_Plan(decision, *planned_writes(decision, label_ids)) for decision in decisions]
        executed = await self._write(plans)
        # The exact slot belongs to the actions service: the writes above were recorded already.
        self._registry.take_exact()

        rows = [
            MessageResult(
                message_id=plan.decision.message.id,
                klass=plan.decision.klass,
                source=plan.decision.source,
                labels=executed.labels.get(plan.decision.message.id, ()),
                status=executed.status.get(plan.decision.message.id, plan.decision.status),
            )
            for plan in plans
        ]
        self._store.record_results(pass_id, rows, self._now())
        self._seen.record(
            pass_id,
            [(decision.message, decision.klass) for decision in decisions],
            executed.read_ids,
            self._clock(),
        )
        self._ask(decisions)

        counts = dict(NO_COUNTS)
        counts["read"] = executed.kinds["read"]
        counts["trashed"] = executed.kinds["trash"]
        counts["labeled"] = executed.kinds["label"]
        counts["doubtful"] = sum(1 for d in decisions if d.klass == "doubtful")
        counts["important"] = sum(1 for d in decisions if d.klass == "important")
        missing = sorted({name for plan in plans for name in plan.missing})

        processed = [message.id for message in batch]
        if more and batch:
            marker = int(min(message.date.timestamp() for message in batch))
            seen = tuple(sorted(seen_before | set(processed)))
        elif more:
            marker, seen = previous.marker_epoch, previous.seen
        else:
            marker, seen = int(started.timestamp()), tuple(processed)
        self._logger.info(
            "mail triage pass",
            extra={
                "event": "mail",
                "reason": f"messages={len(batch)} more={more} failed={executed.failed}",
            },
        )
        return MailState(
            updated_at=self._now(),
            status="done",
            marker_epoch=marker,
            seen=seen,
            counts=counts,
            more=more,
            missing_labels=tuple(missing),
        )

    # ---- helpers -------------------------------------------------------------

    async def _read(self, query: str) -> tuple[ExactResult, ExactResult]:
        """The search of the pass and the list of labels, in one exact read batch (D-083)."""
        search = ToolCall(GMAIL_SEARCH_THREADS, {"query": query, "pageSize": PAGE_SIZE})
        results = await self._run_exact([search, ToolCall(GMAIL_LIST_LABELS, {})])
        return results[0], results[1]

    async def _classify(
        self, open_messages: Sequence[MailMessage]
    ) -> tuple[dict[str, str], set[str]]:
        """The model's classes of the messages the rules left open, in batches of 25 (D-080). A
        batch that fails gives no classes, and its messages are returned as failed."""
        classes: dict[str, str] = {}
        failed: set[str] = set()
        for start in range(0, len(open_messages), BATCH_SIZE):
            chunk = list(open_messages[start : start + BATCH_SIZE])
            found = await self._classify_chunk(chunk)
            if found is None:
                failed.update(message.id for message in chunk)
            else:
                classes.update(found)
        return classes, failed

    async def _classify_chunk(self, chunk: Sequence[MailMessage]) -> dict[str, str] | None:
        self._classifier.open(message.id for message in chunk)
        try:
            finished = await self._run_classify(classify_text(chunk))
            found = self._classifier.classes()
        except Exception as exc:
            self._logger.error(
                "mail classification failed", extra={"event": "mail", "reason": type(exc).__name__}
            )
            return None
        finally:
            self._classifier.close()
        return found if finished else None

    async def _write(self, plans: Sequence[_Plan]) -> _Executed:
        """Runs every write of the pass in one exact batch and records each one that ran (D-049)."""
        writes = [(plan, write) for plan in plans for write in plan.writes]
        result = _Executed()
        if not writes:
            return result
        outcomes = await self._run_exact([write.call for _, write in writes])
        for (plan, write), outcome in zip(writes, outcomes, strict=True):
            message_id = plan.decision.message.id
            if not _executed(outcome):
                result.status[message_id] = "failed"
                continue
            self._registry.record_executed(
                write.call, outcome.response, self._chat, mail=write_context(plan.decision, write)
            )
            result.kinds[write.kind] += 1
            if write.kind == "read":
                result.read_ids.add(message_id)
            if write.label is not None:
                result.labels[message_id] = (*result.labels.get(message_id, ()), write.label)
        return result

    def _ask(self, decisions: Sequence[Decision]) -> None:
        """One question per doubtful message, unless a pending question already asks about it
        (D-082). The question holds the sender, the subject and the snippet as plain text; an
        email never creates a rule here (D-087). A failure is logged by name; the pass goes on."""
        for decision in decisions:
            if decision.klass != "doubtful":
                continue
            message = decision.message
            try:
                if self._registry.pending_question_for(message.id) is not None:
                    continue
                self._registry.ask(
                    message_id=message.id,
                    sender=message.sender,
                    subject=message.subject,
                    snippet=message.snippet,
                )
            except Exception as exc:
                self._logger.error(
                    "could not ask about a doubtful message",
                    extra={"event": "mail", "reason": type(exc).__name__},
                )

    def _query(self, clause: str) -> str:
        parts = ["in:inbox", "is:unread", clause]
        if self._profile == "staging":
            parts.append(f"label:{self._sandbox_label}")
        return " ".join(parts)

    def _now(self) -> str:
        return self._clock().isoformat()

    def _save(self, state: MailState) -> None:
        self._store.save_state(state)
        self._emit()

    def _emit(self) -> None:
        event = PanelEvent(
            command_id=None,
            ts=self._clock(),
            payload=PanelPayload(panel=PANEL_NAME, data=self.panel_data()),
        )
        try:
            self._publish(event)
        except Exception as exc:
            self._logger.error(
                "could not publish the mail panel",
                extra={"event": "mail", "reason": type(exc).__name__},
            )


def summary_text(data: dict[str, Any]) -> str:
    """The one-line report of a pass (inglés). It names counts only, never a message (D-050)."""
    counts = data["counts"]
    text = (
        f"Marked {counts['read']} as read, moved {counts['trashed']} to trash, "
        f"labeled {counts['labeled']}; {counts['doubtful']} doubtful."
    )
    if data["more"]:
        text += " More unread mail is waiting for the next triage."
    return text


def _executed(result: ExactResult) -> bool:
    return result.status == "executed" and not is_connector_error(result.response)
