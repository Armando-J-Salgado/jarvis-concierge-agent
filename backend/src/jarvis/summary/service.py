"""SummaryService: the daily summary, from one order (phase 5, D-092, D-095, D-097).

A run reads, in series, the Refresh of Dates, the Refresh of the TO-DOs (which is followed by the
mail triage, D-092; a triage with no baseline reads one day back), and the Refresh of the News
only when its last reading is older than three hours. Each read publishes its own panel. A read
that fails does not stop the summary: its section keeps the cache and says why (``stale``).

Then the sections are assembled in code (``assemble.py``), the wording is asked from the model in
the ``summary`` context (``compose.py``), and the result is stored with its quota before and after
(D-097). The summary always ends: ``done`` (with or without the fallback) or ``failed``.

Nothing here logs a title, a sender, a subject or a text: counts and codes only (D-050).
"""

import logging
import sqlite3
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from jarvis.dates.service import DatesService
from jarvis.events.schema import Clock, Event, PanelEvent, PanelPayload, Step
from jarvis.mail.seen import SeenStore
from jarvis.mail.service import MailTriageService
from jarvis.news.service import NewsService
from jarvis.summary.assemble import SECTION_ORDER, assemble, informational_section, mark_stale
from jarvis.summary.compose import Writer, compose
from jarvis.summary.store import SummaryStore
from jarvis.todos.service import NOT_CONFIGURED, TodosService

SUMMARY_LOGGER = "jarvis.summary"
PANEL_NAME = "summary"
NEWS_MAX_AGE = timedelta(hours=3)
# A triage with no baseline reads this many days back (D-092, D-083).
FIRST_TRIAGE_DAYS = 1
MAIL_WINDOW = timedelta(hours=24)
FAILED_TEXT = "Jarvis could not finish the daily summary. Try again in a moment."
FAILED_REASON = "error"

Reply = Callable[[str], None]
Progress = Callable[[Step], None]
Quota = Callable[[], dict[str, Any] | None]
PendingQuestions = Callable[[], int]


class SummaryService:
    def __init__(
        self,
        conn: sqlite3.Connection,
        *,
        dates: DatesService,
        todos: TodosService,
        mail: MailTriageService,
        news: NewsService,
        seen: SeenStore,
        write: Writer,
        reply: Reply,
        publish: Callable[[Event], object],
        clock: Clock,
        quota: Quota,
        pending_questions: PendingQuestions,
        progress: Progress,
    ) -> None:
        """``write`` asks the model for the wording (``compose.brain_writer``); ``reply`` says the
        final text as Jarvis's answer of the job, so the subtitle shows it (D-048). ``progress``
        names each part before it starts (D-121); the service does not know the queue."""
        self._store = SummaryStore(conn)
        self._dates = dates
        self._todos = todos
        self._mail = mail
        self._news = news
        self._seen = seen
        self._write = write
        self._reply = reply
        self._publish = publish
        self._clock = clock
        self._quota = quota
        self._pending_questions = pending_questions
        self._progress = progress
        self._busy = False
        self._logger = logging.getLogger(SUMMARY_LOGGER)

    # ---- one run at a time (D-097) ----------------------------------------

    def claim(self) -> bool:
        """Takes the summary slot. False when a summary is already queued or running."""
        if self._busy:
            return False
        self._busy = True
        return True

    def release(self) -> None:
        """Gives the slot back when the job could not be queued."""
        self._busy = False

    async def run_claimed(self) -> None:
        """The queued job: runs the summary and frees the slot, even when the run fails."""
        try:
            await self.run()
        finally:
            self.release()

    # ---- the stored summary -------------------------------------------------

    def latest(self) -> dict[str, Any] | None:
        return self._store.latest()

    def recover_interrupted(self) -> int:
        """A summary a dead process left running is failed now (D-097)."""
        count = self._store.recover_interrupted()
        if count:
            self._logger.warning(
                "summary interrupted", extra={"event": "summary", "reason": "restart"}
            )
        return count

    # ---- the run ---------------------------------------------------------------

    async def run(self) -> None:
        now = self._clock()
        summary_id = self._store.start(now.isoformat(), self._quota())
        self._emit_panel()
        stale: dict[str, str] = {}
        try:
            await self._read_dates(stale)
            await self._read_todos_and_mail(stale)
            await self._read_news(stale)
            sections = assemble(
                today=now.astimezone(self._dates.zone()).date(),
                dates=self._dates.panel_data(),
                important=self._seen.important_since(now - MAIL_WINDOW),
                todos=self._todos.panel_data()["today"],
                counts=self._mail.panel_data()["counts"],
                questions=self._pending_questions(),
                news=self._news.panel_data(),
            )
            marked = mark_stale(sections, stale)
            self._progress("writing")
            briefing = await compose(marked, self._write)
            self._store.finish(
                summary_id,
                text=briefing.text,
                sections={name: marked[name] for name in SECTION_ORDER},
                stale=[
                    {"section": name, "reason": stale[name]}
                    for name in SECTION_ORDER
                    if name in stale
                ],
                fallback=briefing.fallback,
                informational=informational_section(
                    self._seen.informational_since(now - MAIL_WINDOW)
                ),
                quota_after=self._quota(),
            )
            self._logger.info(
                "daily summary done",
                extra={
                    "event": "summary",
                    "reason": f"fallback={briefing.fallback} stale={len(stale)}",
                },
            )
            self._reply(briefing.text)
        except Exception as exc:
            self._store.fail(summary_id, FAILED_REASON, self._quota())
            self._logger.error(
                "daily summary failed", extra={"event": "summary", "reason": type(exc).__name__}
            )
            self._reply(FAILED_TEXT)
        self._emit_panel()

    # ---- the reads ----------------------------------------------------------------

    async def _read_dates(self, stale: dict[str, str]) -> None:
        self._progress("calendar")
        try:
            outcome = await self._dates.refresh()
        except Exception:
            stale["dates"] = "error"
            return
        if not outcome.ok:
            stale["dates"] = outcome.reason

    async def _read_todos_and_mail(self, stale: dict[str, str]) -> None:
        self._progress("todos")
        try:
            outcome = await self._todos.refresh()
        except Exception:
            stale["todos"] = "error"
        else:
            if not outcome.ok and outcome.reason != NOT_CONFIGURED:
                stale["todos"] = outcome.reason
        if self._mail.enabled:
            self._progress("mail")
            await self._triage(stale)

    async def _triage(self, stale: dict[str, str]) -> None:
        try:
            await self._mail.refresh()
            if self._mail.panel_data()["status"] == "no_baseline":
                await self._mail.refresh(days=FIRST_TRIAGE_DAYS)
        except Exception:
            stale["mail"] = "error"
            return
        if self._mail.panel_data()["status"] == "failed":
            stale["mail"] = "failed"

    async def _read_news(self, stale: dict[str, str]) -> None:
        now = self._clock()
        if _is_fresh(self._news.panel_data().get("updated_at"), now):
            return
        self._progress("news")
        try:
            await self._news.refresh()
        except Exception:
            stale["news"] = "error"

    # ---- publishing -----------------------------------------------------------------

    def _emit_panel(self) -> None:
        """The ``summary`` panel carries the same body as ``GET /summary`` (D-097)."""
        body = self._store.latest() or {}
        event = PanelEvent(
            command_id=None,
            ts=self._clock(),
            payload=PanelPayload(panel=PANEL_NAME, data=body),
        )
        try:
            self._publish(event)
        except Exception as exc:
            self._logger.error(
                "could not publish the summary panel",
                extra={"event": "summary", "reason": type(exc).__name__},
            )


def _is_fresh(updated_at: str | None, now: datetime) -> bool:
    """True when the last news reading is less than three hours old (D-092)."""
    if updated_at is None:
        return False
    try:
        read_at = datetime.fromisoformat(updated_at)
    except ValueError:
        return False
    return now - read_at <= NEWS_MAX_AGE
