"""CleanupService: the inbox cleanup by Gmail category (plan phase 4, § 7, D-088, D-089).

A run per category (Promotions, Social, Updates, Primary) goes through four steps:

1. **Simulate** (a job): reads the unread inbox mail of the category in pages of 50 (one exact read
   batch per page), decides every message (rules, then the category for Promotions and Social, then
   the model for Updates and Primary) and saves the decision. It writes nothing in Gmail. It resumes
   from the saved page token and never asks the model again about a message it decided.
2. **Approve**: the user has seen the list and may have excluded messages. The approval freezes the
   counts; the run is ``approved``.
3. **Execute** (a job): walks the same query again, page by page, inside one mail pass (D-079). Each
   page's approved messages become exact write batches of at most 20 writes. A batch is recorded,
   and its actions carry its ``batch_id``. Quota is read before each write batch.
4. **Undo** (a job, per batch): the inverses of a batch run in exact batches (D-086).

Pauses (quota, a failed page, a restart) keep the cursor, so the same endpoint resumes the run.
Nothing here logs a sender, a subject or a snippet: counts and codes only (D-050).
"""

import logging
import sqlite3
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any
from uuid import uuid4

from jarvis.actions.registry import ActionsRegistry, is_connector_error
from jarvis.actions.service import ActionsService
from jarvis.brain.base import ExactResult
from jarvis.config.schemas import MailRules
from jarvis.events.schema import Clock, PanelEvent, PanelPayload
from jarvis.mail.classify import BATCH_SIZE, BatchClassifier, classify_text
from jarvis.mail.cleanup_plan import cleanup_decision, cleanup_plan, needs_model
from jarvis.mail.cleanup_store import (
    CATEGORIES,
    Action,
    Category,
    CleanupMessage,
    CleanupRun,
    CleanupStore,
    Phase,
)
from jarvis.mail.context import write_context
from jarvis.mail.model import MailMessage
from jarvis.mail.passes import MailPass, MailPasses, PassAlreadyOpenError
from jarvis.mail.plan import Decision, PlannedWrite
from jarvis.mail.rules import RuleVerdict, evaluate
from jarvis.tools.model import Context, FilterContext, Profile, ToolCall
from jarvis.tools.names import GMAIL_LIST_LABELS, GMAIL_SEARCH_THREADS
from jarvis.tools.responses import gmail_labels, gmail_messages_read, gmail_next_page

CLEANUP_LOGGER = "jarvis.mail"
PANEL_NAME = "mail_cleanup"
PAGE_SIZE = 50
# Most writes of one exact batch (plan § 7, D-055).
WRITE_BATCH = 20
# Above this share of the quota a run pauses before its next model or write batch (D-010).
QUOTA_PAUSE_PCT = 90.0
SUBJECT_MAX_LENGTH = 300

ExactRunner = Callable[[Sequence[ToolCall]], Awaitable[list[ExactResult]]]
# Runs the classification text as one mail-context request; True when the brain finished it.
ClassifyRunner = Callable[[str], Awaitable[bool]]
QuotaReader = Callable[[], float | None]

INVALID_STATE = "invalid_state"
NOT_FOUND = "not_found"
MAIL_NOT_RELEASED = "mail_not_released"
REASONS: Mapping[str, str] = {
    INVALID_STATE: "the cleanup run is not in a state that allows this",
    NOT_FOUND: "the cleanup run or batch does not exist",
    MAIL_NOT_RELEASED: "mail is not released for this profile",
}


class CleanupError(Exception):
    """A request the state of the run does not allow. ``code`` and ``reason`` are fixed texts."""

    def __init__(self, code: str, status: int) -> None:
        super().__init__(code)
        self.code = code
        self.status = status
        self.reason = REASONS[code]


@dataclass(frozen=True)
class _Page:
    """One page of the query: the answer (for its next token), the readable messages (observed
    in the pass), the unread inbox messages (the only ones written), and the label ids."""

    response: Any
    messages: tuple[MailMessage, ...]
    candidates: tuple[MailMessage, ...]
    label_ids: dict[str, str]


@dataclass(frozen=True)
class _Job:
    """The writes of one approved message in a page."""

    message_id: str
    writes: tuple[PlannedWrite, ...]
    missing: tuple[str, ...]
    decision: Decision


class CleanupService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        run_exact: ExactRunner,
        run_classify: ClassifyRunner,
        passes: MailPasses,
        registry: ActionsRegistry,
        actions: ActionsService,
        classifier: BatchClassifier,
        publish: Callable[[Any], object],
        clock: Clock,
        profile: Profile,
        sandbox_label: str,
        rules: Callable[[], MailRules],
        rule_labels: Callable[[], tuple[str, ...]],
        writes_allowed: bool,
        quota: QuotaReader,
    ) -> None:
        """``writes_allowed`` is False in production before ``mail`` is released (D-028): the runs
        still simulate, but nothing is executed. ``quota`` gives the usage in percent, or None when
        it is not known yet (then no pause is taken)."""
        self._store = CleanupStore(conn)
        self._run_exact = run_exact
        self._run_classify = run_classify
        self._passes = passes
        self._registry = registry
        self._actions = actions
        self._classifier = classifier
        self._publish = publish
        self._clock = clock
        self._profile = profile
        self._sandbox_label = sandbox_label
        self._rules = rules
        self._rule_labels = rule_labels
        self._writes_allowed = writes_allowed
        self._quota = quota
        self._chat = FilterContext(Context.CHAT, profile, None)
        self._logger = logging.getLogger(CLEANUP_LOGGER)

    @property
    def writes_allowed(self) -> bool:
        return self._writes_allowed

    # ---- reads -------------------------------------------------------------

    def panel_data(self) -> dict[str, Any]:
        """The contract of ``GET /mail/cleanup`` and of the ``mail_cleanup`` panel: every
        category's run, its counts by action, its approval, its results and its batches. Counts
        and codes only."""
        runs = {run.category: run for run in self._store.runs()}
        entries: list[dict[str, Any]] = []
        for category in CATEGORIES:
            run = runs.get(category)
            entries.append(
                {
                    "category": category,
                    "status": "none" if run is None else run.status,
                    "phase": None if run is None else run.phase,
                    "pause_reason": None if run is None else run.pause_reason,
                    "counts": self._store.action_counts(category),
                    "excluded": self._store.excluded_count(category),
                    "approved": None if run is None or run.approved is None else dict(run.approved),
                    "results": self._store.result_counts(category),
                    "batches": [
                        {
                            "batch_id": batch.batch_id,
                            "status": batch.status,
                            "changes": batch.changes,
                            "created_at": batch.created_at,
                        }
                        for batch in self._store.batches(category)
                    ],
                }
            )
        updated = [run.updated_at for run in runs.values()]
        return {
            "updated_at": max(updated) if updated else None,
            "writes_allowed": self._writes_allowed,
            "runs": entries,
        }

    def messages(
        self, category: Category, *, action: Action | None, offset: int, limit: int
    ) -> dict[str, Any]:
        """A page of the messages of a category (sender and subject shown as plain text only)."""
        total, rows = self._store.list_messages(category, action=action, offset=offset, limit=limit)
        items = [
            {
                "id": row.message_id,
                "sender": row.sender,
                "subject": row.subject,
                "action": row.action,
                "labels": list(row.labels),
                "excluded": row.excluded,
                "result": row.result,
            }
            for row in rows
        ]
        return {"total": total, "offset": offset, "limit": limit, "items": items}

    # ---- checks run before a job is queued ---------------------------------

    def check_simulate(self, category: Category) -> None:
        if not _can_simulate(self._store.run(category)):
            raise CleanupError(INVALID_STATE, 409)

    def check_execute(self, category: Category) -> None:
        if not self._writes_allowed:
            raise CleanupError(MAIL_NOT_RELEASED, 409)
        if not _can_execute(self._store.run(category)):
            raise CleanupError(INVALID_STATE, 409)

    def check_undo(self, batch_id: str) -> None:
        batch = self._store.batch(batch_id)
        if batch is None:
            raise CleanupError(NOT_FOUND, 404)
        if batch.status != "executed":
            raise CleanupError(INVALID_STATE, 409)

    # ---- the user's decisions ----------------------------------------------

    def exclude(self, category: Category, ids: Sequence[str], excluded: bool) -> int:
        """Excludes (or includes again) messages while the run is simulated. Returns how many."""
        run = self._store.run(category)
        if run is None or run.status != "simulated":
            raise CleanupError(INVALID_STATE, 409)
        changed = self._store.set_excluded(category, ids, excluded)
        self._emit()
        return changed

    def approve(self, category: Category) -> None:
        """Freezes the simulated run with the counts the user approved (D-088)."""
        run = self._store.run(category)
        if run is None or run.status != "simulated":
            raise CleanupError(INVALID_STATE, 409)
        approved: dict[str, int] = dict(self._store.action_counts(category))
        approved["excluded"] = self._store.excluded_count(category)
        self._put(
            replace(
                run,
                status="approved",
                phase=None,
                pause_reason=None,
                cursor="",
                approved=approved,
                updated_at=self._now(),
            )
        )

    # ---- simulate ----------------------------------------------------------

    async def simulate(self, category: Category) -> None:
        """The job of a simulation. Never raises: a failure is saved as ``failed``."""
        run = self._store.run(category)
        if not _can_simulate(run):
            self._logger.warning("mail cleanup skipped", extra={"event": "mail", "reason": "state"})
            return
        cursor = "" if run is None else run.cursor
        self._put(CleanupRun(category, "simulating", "simulate", None, cursor, None, self._now()))
        try:
            await self._simulate_pages(category, cursor)
        except Exception as exc:
            self._fail(category, "simulate", exc)

    async def _simulate_pages(self, category: Category, cursor: str) -> None:
        while True:
            page = await self._read_page(category, cursor)
            if page is None:
                self._pause(category, "simulate", "page_error", cursor)
                return
            decided = self._store.decided_ids(category)
            rules = self._rules()
            rows: list[CleanupMessage] = []
            model_pending: list[MailMessage] = []
            for message in page.candidates:
                if message.id in decided:
                    continue
                verdict = evaluate(message, rules)
                questioned = self._registry.pending_question_for(message.id) is not None
                if not questioned and needs_model(category, verdict):
                    model_pending.append(message)
                else:
                    rows.append(
                        self._row(category, message, verdict, None, False, questioned, page)
                    )
            self._store.save_messages(rows, self._now())
            for start in range(0, len(model_pending), BATCH_SIZE):
                chunk = model_pending[start : start + BATCH_SIZE]
                if self._over_quota():
                    self._pause(category, "simulate", "quota", cursor)
                    return
                found = await self._classify(chunk)
                classified = [
                    self._row(
                        category,
                        message,
                        evaluate(message, rules),
                        None if found is None else found.get(message.id),
                        found is None,
                        False,
                        page,
                    )
                    for message in chunk
                ]
                self._store.save_messages(classified, self._now())
            next_cursor = gmail_next_page(page.response)
            if next_cursor is None:
                self._put(CleanupRun(category, "simulated", None, None, "", None, self._now()))
                self._logger.info(
                    "mail cleanup simulated",
                    extra={"event": "mail", "reason": f"category={category}"},
                )
                return
            cursor = next_cursor
            self._put(
                CleanupRun(category, "simulating", "simulate", None, cursor, None, self._now())
            )

    def _row(
        self,
        category: Category,
        message: MailMessage,
        verdict: RuleVerdict,
        model_class: str | None,
        model_failed: bool,
        questioned: bool,
        page: _Page,
    ) -> CleanupMessage:
        decision = cleanup_decision(
            message,
            category,
            verdict,
            model_class=model_class,
            model_failed=model_failed,
            questioned=questioned,
        )
        plan = cleanup_plan(decision, page.label_ids)
        return CleanupMessage(
            category=category,
            message_id=message.id,
            klass=decision.klass,
            source=decision.source,
            action=plan.action,
            labels=decision.labels,
            sender=message.sender,
            subject=message.subject[:SUBJECT_MAX_LENGTH],
            excluded=False,
            result=None,
            batch_id=None,
        )

    # ---- execute -----------------------------------------------------------

    async def execute(self, category: Category) -> None:
        """The job of an execution. Nothing runs unless mail is released and the run is approved
        (or paused in its execution). Never raises: a failure is saved as ``failed``."""
        run = self._store.run(category)
        if run is None or not self._writes_allowed or not _can_execute(run):
            self._logger.warning("mail cleanup skipped", extra={"event": "mail", "reason": "state"})
            return
        try:
            mail_pass = self._passes.open(self._rule_labels())
        except PassAlreadyOpenError:
            self._logger.warning("mail cleanup skipped", extra={"event": "mail", "reason": "pass"})
            return
        try:
            self._put(
                replace(
                    run,
                    status="executing",
                    phase="execute",
                    pause_reason=None,
                    updated_at=self._now(),
                )
            )
            await self._execute_pages(category, mail_pass, run.cursor)
        except Exception as exc:
            self._fail(category, "execute", exc)
        finally:
            self._passes.close()

    async def _execute_pages(self, category: Category, mail_pass: MailPass, cursor: str) -> None:
        while True:
            page = await self._read_page(category, cursor)
            if page is None:
                self._pause(category, "execute", "page_error", cursor)
                return
            # The reads of this page fill the pass (D-079): its messages may be written now.
            mail_pass.observe(page.messages)
            mail_pass.resolve_labels(page.label_ids)
            jobs = self._jobs_of(category, page)
            for job in jobs:
                if not job.writes:
                    result = "failed" if job.missing else "done"
                    self._store.mark_result(category, job.message_id, result, None)
            for chunk in _pack([job for job in jobs if job.writes], WRITE_BATCH):
                if self._over_quota():
                    self._pause(category, "execute", "quota", cursor)
                    return
                await self._write_batch(category, chunk)
                self._emit()
            next_cursor = gmail_next_page(page.response)
            if next_cursor is None:
                self._store.close_open_as_gone(category)
                run = self._store.run(category)
                if run is not None:
                    self._put(
                        replace(
                            run,
                            status="executed",
                            phase=None,
                            pause_reason=None,
                            cursor="",
                            updated_at=self._now(),
                        )
                    )
                return
            cursor = next_cursor
            run = self._store.run(category)
            if run is not None:
                self._put(replace(run, cursor=cursor, updated_at=self._now()))

    def _jobs_of(self, category: Category, page: _Page) -> list[_Job]:
        """The writes of the approved messages of the page, planned on the live message. A message
        is written only if it is approved (not excluded, planned, no result yet)."""
        approved = {row.message_id: row for row in self._store.approved_messages(category)}
        jobs: list[_Job] = []
        for message in page.candidates:
            row = approved.get(message.id)
            if row is None:
                continue
            decision = Decision(message, row.klass, row.source, row.labels)
            plan = cleanup_plan(decision, page.label_ids)
            jobs.append(_Job(message.id, plan.writes, plan.missing, decision))
        return jobs

    async def _write_batch(self, category: Category, chunk: Sequence[_Job]) -> None:
        """Runs one exact batch of at most 20 writes. Each write that ran is recorded as an action
        under the batch's id; a message is done when all its writes ran, failed otherwise. A write
        that did not run is noted and never repeated (D-055)."""
        batch_id = uuid4().hex
        writes = [(job, write) for job in chunk for write in job.writes]
        outcomes = await self._run_exact([write.call for _, write in writes])
        ok = {job.message_id: True for job in chunk}
        changes = 0
        for index, (job, write) in enumerate(writes):
            outcome = outcomes[index] if index < len(outcomes) else None
            if outcome is not None and _executed(outcome):
                self._registry.record_executed(
                    write.call,
                    outcome.response,
                    self._chat,
                    batch_id=batch_id,
                    mail=write_context(job.decision, write),
                )
                changes += 1
            else:
                ok[job.message_id] = False
        self._registry.take_exact()
        status = "executed" if changes else "failed"
        self._store.add_batch(batch_id, category, changes=changes, status=status, now=self._now())
        for job in chunk:
            result = "done" if ok[job.message_id] else "failed"
            self._store.mark_result(category, job.message_id, result, batch_id)
        self._logger.info(
            "mail cleanup batch",
            extra={"event": "mail", "reason": f"writes={len(writes)} executed={changes}"},
        )

    # ---- undo --------------------------------------------------------------

    async def undo(self, batch_id: str) -> None:
        """Undoes every action of a batch (D-086). Never raises: the batch is marked."""
        batch = self._store.batch(batch_id)
        if batch is None or batch.status != "executed":
            self._logger.warning(
                "mail cleanup undo skipped", extra={"event": "mail", "reason": "state"}
            )
            return
        action_ids = [record.id for record in self._registry.of_batch(batch_id)]
        outcome = await self._actions.undo_batch(action_ids)
        status = "undone" if outcome.ok else "undo_failed"
        self._store.set_batch_status(batch_id, status, self._now())
        self._logger.info(
            "mail cleanup batch undo",
            extra={"event": "mail", "reason": f"status={status} changes={len(action_ids)}"},
        )
        self._emit()

    # ---- startup -----------------------------------------------------------

    def recover_interrupted(self) -> int:
        """At startup, a run that was simulating or executing is paused (NFR resiliencia)."""
        return self._store.recover_interrupted(self._now())

    # ---- helpers -----------------------------------------------------------

    async def _read_page(self, category: Category, cursor: str) -> _Page | None:
        """One page of the query, with the labels, in one exact read batch (plan § 7). None when a
        read did not run or did not parse: the run pauses and can retry the same page."""
        arguments: dict[str, Any] = {"query": self._query(category), "pageSize": PAGE_SIZE}
        if cursor:
            arguments["pageToken"] = cursor
        results = await self._run_exact(
            [
                ToolCall(GMAIL_SEARCH_THREADS, arguments),
                ToolCall(GMAIL_LIST_LABELS, {}),
            ]
        )
        search, labels = results[0], results[1]
        if not _executed(search) or not _executed(labels):
            return None
        read = gmail_messages_read(search.response)
        if read is None:
            return None
        seen: set[str] = set()
        candidates: list[MailMessage] = []
        for message in read.messages:
            if message.id in seen:
                continue
            seen.add(message.id)
            if message.unread and message.in_inbox:
                candidates.append(message)
        return _Page(
            response=search.response,
            messages=read.messages,
            candidates=tuple(candidates),
            label_ids=gmail_labels(labels.response),
        )

    async def _classify(self, chunk: Sequence[MailMessage]) -> dict[str, str] | None:
        """The model's classes of a batch of 25 (D-080). None when the batch failed."""
        self._classifier.open(message.id for message in chunk)
        try:
            finished = await self._run_classify(classify_text(chunk))
            found = self._classifier.classes()
        except Exception as exc:
            self._logger.error(
                "mail cleanup classification failed",
                extra={"event": "mail", "reason": type(exc).__name__},
            )
            return None
        finally:
            self._classifier.close()
        return found if finished else None

    def _query(self, category: Category) -> str:
        parts = ["in:inbox", "is:unread", f"category:{category}"]
        if self._profile == "staging":
            parts.append(f"label:{self._sandbox_label}")
        return " ".join(parts)

    def _over_quota(self) -> bool:
        usage = self._quota()
        return usage is not None and usage > QUOTA_PAUSE_PCT

    def _pause(self, category: Category, phase: Phase, reason: str, cursor: str) -> None:
        run = self._store.run(category)
        if run is None:
            return
        self._logger.warning(
            "mail cleanup paused", extra={"event": "mail", "reason": f"{phase}:{reason}"}
        )
        self._put(
            replace(
                run,
                status="paused",
                phase=phase,
                pause_reason=reason,
                cursor=cursor,
                updated_at=self._now(),
            )
        )

    def _fail(self, category: Category, phase: Phase, exc: Exception) -> None:
        self._logger.error(
            "mail cleanup failed", extra={"event": "mail", "reason": type(exc).__name__}
        )
        run = self._store.run(category)
        if run is None:
            return
        self._put(
            replace(run, status="failed", phase=phase, pause_reason="error", updated_at=self._now())
        )

    def _now(self) -> str:
        return self._clock().isoformat()

    def _put(self, run: CleanupRun) -> None:
        self._store.save_run(run)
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
                "could not publish the cleanup panel",
                extra={"event": "mail", "reason": type(exc).__name__},
            )


def _can_simulate(run: CleanupRun | None) -> bool:
    """A new run, or a paused or failed simulation (it resumes at its cursor)."""
    if run is None:
        return True
    return run.status in ("paused", "failed") and run.phase == "simulate"


def _can_execute(run: CleanupRun | None) -> bool:
    """An approved run, or a paused or failed execution (it resumes at its cursor)."""
    if run is None:
        return False
    if run.status == "approved":
        return True
    return run.status in ("paused", "failed") and run.phase == "execute"


def _executed(result: ExactResult) -> bool:
    return result.status == "executed" and not is_connector_error(result.response)


def _pack(jobs: Sequence[_Job], limit: int) -> list[list[_Job]]:
    """Groups the jobs, in order, so that each group has at most ``limit`` writes. A message's
    writes never go to two groups, so its result is known when its group runs."""
    groups: list[list[_Job]] = []
    size = 0
    for job in jobs:
        cost = len(job.writes)
        if not groups or size + cost > limit:
            groups.append([])
            size = 0
        groups[-1].append(job)
        size += cost
    return groups
