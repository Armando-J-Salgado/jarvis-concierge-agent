"""Answering a doubtful message (plan phase 4, D-082, D-087).

The user answers a question in Actions with ``important``, ``informational`` or ``junk``:

1. a mail pass opens (D-079), and ``get_message`` reads the message in one exact batch
   (METADATA_ONLY: the read observes it in the pass, so the writes below are allowed in
   production);
2. a message that is gone (a connector error or an unreadable answer) dismisses the question, and
   nothing is written;
3. the write is one exact batch: ``trash_message`` for junk (its photo is the pass's reading,
   D-085), or removing ``UNREAD`` for informational when the message is unread; important writes
   nothing;
4. each write that ran is recorded as an executed action with its inverse (undo, D-049); the
   question becomes ``answered`` with the answer;
5. a proposal of a rule follows (D-087), by domain or, for a generic domain, by address. It is
   never applied here.

A failed read or write keeps the question ``pending`` with the reason noted. Answering twice is an
``invalid_state``. The pass closes whatever happens. Nothing here logs a sender or a subject.
"""

import logging
from collections.abc import Awaitable, Callable, Iterable, Sequence

from jarvis.actions.changes import ActionChange
from jarvis.actions.registry import ActionsRegistry, is_connector_error
from jarvis.actions.service import ActionOutcome
from jarvis.brain.base import ExactResult
from jarvis.mail.model import UNREAD, MailMessage
from jarvis.mail.passes import MailPasses, PassAlreadyOpenError
from jarvis.mail.rule_proposals import RuleProposals
from jarvis.store.repositories import ActionRecord, ActionStatus
from jarvis.tools.model import ToolCall
from jarvis.tools.names import GMAIL_GET_MESSAGE, GMAIL_TRASH_MESSAGE, GMAIL_UPDATE_MESSAGE_LABELS
from jarvis.tools.responses import gmail_message_metadata

ANSWERS: tuple[str, ...] = ("important", "informational", "junk")
# The rule list each answer proposes (D-087).
ANSWER_LISTS: dict[str, str] = {
    "important": "always_important",
    "informational": "informational_only",
    "junk": "junk",
}
# Domains where many people share one domain: the proposal names the exact address (D-087).
GENERIC_DOMAINS: frozenset[str] = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "msn.com",
        "yahoo.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "aol.com",
        "gmx.com",
        "proton.me",
        "protonmail.com",
        "zoho.com",
    }
)
MESSAGE_GONE = "message_gone"
READ_FAILED = "read_failed"
WRITE_FAILED = "write_failed"
BUSY_REASON = "pass_busy"
INVALID_ANSWER = "invalid_answer"
MAIL_LOGGER = "jarvis.mail"

ExactRunner = Callable[[Sequence[ToolCall]], Awaitable[list[ExactResult]]]
Publish = Callable[[ActionChange], object]


class QuestionAnswers:
    def __init__(
        self,
        registry: ActionsRegistry,
        *,
        passes: MailPasses,
        run_exact: ExactRunner,
        rule_labels: Callable[[], Iterable[str]],
        proposals: RuleProposals,
        publish: Publish,
    ) -> None:
        self._registry = registry
        self._passes = passes
        self._run_exact = run_exact
        self._rule_labels = rule_labels
        self._proposals = proposals
        self._publish = publish
        self._logger = logging.getLogger(MAIL_LOGGER)

    async def answer(self, action_id: int, answer: str) -> ActionOutcome:
        """Answer one pending question. Never raises: a failure is a reason on the outcome."""
        record = self._registry.get(action_id)
        if record is None:
            return ActionOutcome(ok=False, status=None, reason="not_found")
        if record.action_type != "question" or record.status != "pending":
            return ActionOutcome(ok=False, status=record.status, reason="invalid_state")
        if answer not in ANSWERS or record.message_id is None:
            return ActionOutcome(ok=False, status=record.status, reason=INVALID_ANSWER)
        try:
            self._passes.open(tuple(self._rule_labels()))
        except PassAlreadyOpenError:
            return self._stay(action_id, BUSY_REASON)
        try:
            return await self._run(action_id, record.message_id, answer)
        except Exception as exc:
            self._logger.error(
                "mail answer failed", extra={"event": "mail", "reason": type(exc).__name__}
            )
            return self._stay(action_id, WRITE_FAILED)
        finally:
            self._passes.close()

    async def _run(self, action_id: int, message_id: str, answer: str) -> ActionOutcome:
        read = (
            await self._run_exact(
                [
                    ToolCall(
                        GMAIL_GET_MESSAGE,
                        {"messageId": message_id, "messageFormat": "METADATA_ONLY"},
                    )
                ]
            )
        )[0]
        if read.status != "executed":
            return self._stay(action_id, READ_FAILED)
        message = (
            None if is_connector_error(read.response) else gmail_message_metadata(read.response)
        )
        if message is None:
            return self._dismiss(action_id)

        calls = _writes_of(answer, message)
        if calls:
            results = await self._run_exact(calls)
            self._registry.take_exact()
            all_ran = len(results) == len(calls)
            for call, result in zip(calls, results, strict=False):
                if result.status == "executed" and not is_connector_error(result.response):
                    inverse = self._registry.inverse_for(call, result.response)
                    self._registry.record_done(call, inverse)
                else:
                    all_ran = False
            if not all_ran:
                return self._stay(action_id, WRITE_FAILED)
        return self._answered(action_id, answer)

    def _answered(self, action_id: int, answer: str) -> ActionOutcome:
        record = self._registry.get(action_id)
        if record is None or not self._registry.answer(action_id, "pending", None, answer):
            return ActionOutcome(ok=False, status=None, reason="state_changed")
        self._notify(record, "answered", None)
        self._propose(record.sender, answer)
        return ActionOutcome(ok=True, status="answered", reason=None)

    def _dismiss(self, action_id: int) -> ActionOutcome:
        if not self._registry.transition(action_id, "pending", "dismissed", MESSAGE_GONE):
            return ActionOutcome(ok=False, status=None, reason="state_changed")
        record = self._registry.get(action_id)
        if record is not None:
            self._notify(record, "dismissed", MESSAGE_GONE)
        return ActionOutcome(ok=False, status="dismissed", reason=MESSAGE_GONE)

    def _stay(self, action_id: int, reason: str) -> ActionOutcome:
        """The question stays pending; the reason of the failed attempt is noted."""
        self._registry.annotate_pending(action_id, reason)
        record = self._registry.get(action_id)
        if record is not None:
            self._notify(record, "pending", reason)
        return ActionOutcome(ok=False, status="pending", reason=reason)

    def _propose(self, sender: str | None, answer: str) -> None:
        """The rule the answer suggests (D-087). A rule that exists already, or one the schema
        refuses, proposes nothing."""
        if not sender or "@" not in sender:
            return
        domain = sender.rsplit("@", 1)[1]
        target = sender if domain in GENERIC_DOMAINS else f"@{domain}"
        try:
            self._proposals.propose(ANSWER_LISTS[answer], {"sender": target})
        except ValueError:
            self._logger.warning(
                "no rule proposed for an answer", extra={"event": "mail", "reason": "invalid_rule"}
            )

    def _notify(self, record: ActionRecord, status: ActionStatus, reason: str | None) -> None:
        change = ActionChange(
            action_id=record.id,
            action_type=record.action_type,
            status=status,
            capability=record.capability,
            description=record.description,
            reason=reason,
        )
        try:
            self._publish(change)
        except Exception as exc:
            self._logger.error(
                "could not publish a question change",
                extra={"event": "mail", "reason": type(exc).__name__},
            )


def _writes_of(answer: str, message: MailMessage) -> list[ToolCall]:
    """The exact writes of one answer. Only what the answer needs, nothing else (D-079)."""
    if answer == "junk":
        return [ToolCall(GMAIL_TRASH_MESSAGE, {"messageId": message.id})]
    if answer == "informational" and message.unread:
        return [
            ToolCall(
                GMAIL_UPDATE_MESSAGE_LABELS,
                {"messageId": message.id, "removeLabelIds": [UNREAD]},
            )
        ]
    return []
