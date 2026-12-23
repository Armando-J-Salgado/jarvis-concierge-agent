"""ActionsRegistry: what Jarvis executed and what it proposes (D-037, D-049, D-050).

Synchronous and stateless apart from the exact-result slot, so it can sit on the hook path
(``record_executed``) and inside the tool filter (``is_jarvis_event``) without an event loop.
Nothing here writes content to logs, events or descriptions (D-050).

State machine (``ALLOWED_TRANSITIONS``): see ``actions/README.md``.
"""

import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from jarvis.actions.changes import ActionChange, change_of
from jarvis.actions.mail_context import MailContext, clip_subject, mail_verb, sender_text
from jarvis.mail.model import MailMessage
from jarvis.store.repositories import ActionRecord, ActionsRepository, ActionStatus
from jarvis.tools.catalog import CATALOG, ToolSpec
from jarvis.tools.model import Context, FilterContext, Kind, ToolCall
from jarvis.tools.names import (
    CALENDAR_DELETE_EVENT,
    EVENT_PROPOSE,
    GMAIL_PREFIX,
    PROJECT_CREATE,
    PROJECT_FINISH,
    TODO_SET_STATUS,
    TODOS_REFRESH,
)
from jarvis.tools.photos import EventPhoto, EventPhotoLookup
from jarvis.tools.responses import CALENDAR_PRIMARY, canonical_calendar_id

# Lookup of the labels a Gmail message had before a write, read in the open mail pass (D-085).
LabelsBefore = Callable[[str], tuple[str, ...] | None]
# The message a Gmail read of the open mail pass returned, for the sender and subject of a chat
# write (D-091). None when the pass did not read it.
ObservedMessage = Callable[[str], MailMessage | None]

Clock = Callable[[], datetime]
Publisher = Callable[[ActionChange], object]
# A name for the description of a chat write (F-03), or None to keep the generic phrase.
Describer = Callable[[ToolCall], str | None]

PROPOSAL_TTL = timedelta(hours=24)

ACTIONS_LOGGER = "jarvis.actions"
# The creations that still stand in the calendar. ``undo_failed`` is one of them: a failed undo
# leaves the event there, so Jarvis still owns it and the undo can be retried (D-037, D-049).
_OWNING_STATUSES: tuple[ActionStatus, ...] = ("done", "accepted", "undo_failed")
# Local tools that write nothing at once, so the chat hook does not record them. The TO-DO and
# project tools queue work (plan § 6): their change is recorded once, when the sync writes it
# (``record_done``). ``event_propose`` only registers a proposal (D-052), which the handler records.
QUEUED_LOCAL_TOOLS: frozenset[str] = frozenset(
    {TODO_SET_STATUS, TODOS_REFRESH, PROJECT_CREATE, PROJECT_FINISH, EVENT_PROPOSE}
)

# Every legal change of status. Anything else is refused without touching the store.
ALLOWED_TRANSITIONS: frozenset[tuple[ActionStatus, ActionStatus]] = frozenset(
    {
        ("done", "undone"),
        ("done", "undo_failed"),
        ("accepted", "undone"),
        ("accepted", "undo_failed"),
        ("undo_failed", "undone"),
        ("undo_failed", "undo_failed"),
        ("pending", "accepted"),
        ("pending", "rejected"),
        ("pending", "expired"),
        ("pending", "failed"),
        # A partial deletion is undoable (plan § 7): its undo is the restore of what did run.
        ("failed", "undone"),
        ("failed", "undo_failed"),
        # A question is answered or dismissed (D-082, D-087); its answer runs as an executed action.
        ("pending", "answered"),
        ("pending", "dismissed"),
        # The user keeps a done action: it leaves the panel and cannot be undone any more (D-091).
        ("done", "kept"),
    }
)

# The question's description: a fixed phrase, the mail itself is shown apart (D-050).
QUESTION_DESCRIPTION = "Doubtful email: choose what to do with it"
QUESTION_OPTIONS: tuple[str, ...] = ("important", "informational", "junk")
MAIL_CAPABILITY = "mail"

# Fixed English phrases, one per tool, without any input value (D-050, D-051).
DESCRIPTIONS: Mapping[str, str] = {
    "mcp__claude_ai_Gmail__label_message": "Added a label to a message",
    "mcp__claude_ai_Gmail__unlabel_message": "Removed a label from a message",
    "mcp__claude_ai_Gmail__label_thread": "Added a label to a thread",
    "mcp__claude_ai_Gmail__unlabel_thread": "Removed a label from a thread",
    "mcp__claude_ai_Gmail__update_message_labels": "Changed the labels of a message",
    "mcp__claude_ai_Gmail__trash_message": "Moved a message to the trash",
    "mcp__claude_ai_Gmail__untrash_message": "Restored a message from the trash",
    "mcp__claude_ai_Gmail__trash_thread": "Moved a thread to the trash",
    "mcp__claude_ai_Gmail__untrash_thread": "Restored a thread from the trash",
    "mcp__claude_ai_Gmail__create_label": "Created a mail label",
    "mcp__claude_ai_Google_Calendar__create_event": "Created a calendar event",
    "mcp__claude_ai_Google_Calendar__update_event": "Updated a calendar event",
    "mcp__claude_ai_Google_Calendar__delete_event": "Deleted a calendar event",
    "mcp__claude_ai_Notion__notion-create-pages": "Created Notion pages",
    "mcp__claude_ai_Notion__notion-update-page": "Updated a Notion page",
    "mcp__claude_ai_Notion__notion-create-database": "Created a Notion database",
    "mcp__claude_ai_Notion__notion-update-data-source": "Updated a Notion data source",
    "mcp__claude_ai_Notion__notion-move-pages": "Moved Notion pages",
    "mcp__claude_ai_Notion__notion-delete-pages": "Deleted Notion pages",
    "mcp__claude_ai_Notion__notion-delete-databases": "Deleted Notion databases",
    "mcp__claude_ai_Notion__notion-restore-pages": "Restored Notion pages",
}
_DEFAULT_DESCRIPTIONS: Mapping[Kind, str] = {
    Kind.WRITE: "Changed something in a connected service",
    Kind.DELETE: "Deleted something in a connected service",
}


@dataclass(frozen=True)
class ExactResult:
    """The call an exact order ran and the response it got (kept for accept and undo)."""

    call: ToolCall
    response: Any


def canonical_call_json(call: ToolCall) -> str:
    """Canonical JSON of name and input: the same call always gives the same text.

    Raises ``ValueError`` if the input is not JSON-serializable.
    """
    try:
        return json.dumps(
            {"name": call.name, "input": dict(call.input)},
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise ValueError("the call input is not JSON-serializable") from exc


def canonical_calls_json(calls: Sequence[ToolCall]) -> str:
    """Canonical text of a batch of calls (plan § 7). One call keeps the single-call form, so
    records written before batches existed read the same; more than one is a JSON array."""
    if not calls:
        raise ValueError("a batch needs at least one call")
    if len(calls) == 1:
        return canonical_call_json(calls[0])
    return "[" + ",".join(canonical_call_json(call) for call in calls) + "]"


def parse_calls_json(raw: str) -> list[ToolCall]:
    """Inverse of ``canonical_calls_json``. Raises ``ValueError`` on a malformed text."""
    data = json.loads(raw)
    if isinstance(data, list):
        if not data:
            raise ValueError("stored batch is empty")
        return [parse_call_json(json.dumps(item)) for item in data]
    return [parse_call_json(raw)]


def parse_call_json(raw: str) -> ToolCall:
    """Inverse of ``canonical_call_json``. Raises ``ValueError`` on a malformed text."""
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("stored call is malformed")
    name = data.get("name")
    tool_input = data.get("input")
    if not isinstance(name, str) or not isinstance(tool_input, dict):
        raise ValueError("stored call is malformed")
    return ToolCall(name=name, input=tool_input)


def is_connector_error(response: Any) -> bool:
    """True if a connector response reports a failure.

    Recognized forms: MCP ``isError``, a dict ``error``, and the Notion validation shape
    ``{"code": ..., "message": ...}``.
    """
    if not isinstance(response, Mapping):
        return False
    if response.get("isError") is True:
        return True
    error = response.get("error")
    if error is not None and error is not False:
        return True
    return isinstance(response.get("code"), str) and isinstance(response.get("message"), str)


class ActionsRegistry:
    def __init__(
        self,
        repo: ActionsRepository,
        *,
        clock: Clock,
        catalog: Mapping[str, ToolSpec] = CATALOG,
        publish: Publisher | None = None,
        describe_write: Describer | None = None,
        principal: Callable[[], str | None] | None = None,
        previous_photo: EventPhotoLookup | None = None,
        previous_labels: LabelsBefore | None = None,
        observed_message: ObservedMessage | None = None,
    ) -> None:
        """``principal`` gives the id of the user's own calendar when it is known (D-072), so that
        "primary" and that id count as the same calendar. Without it, "primary" is only itself.
        ``previous_photo`` reads the photo of an event before an edit, for its inverse (D-068).
        ``previous_labels`` reads the labels a Gmail message had in the open mail pass (D-085).
        ``observed_message`` gives the sender and subject of a chat mail write (D-091)."""
        self._repo = repo
        self._clock = clock
        self._catalog = catalog
        self._publish = publish
        self._describe_write = describe_write
        self._principal = principal
        self._previous_photo = previous_photo
        self._previous_labels = previous_labels
        self._observed_message = observed_message
        self._exact: list[ExactResult] = []
        self._logger = logging.getLogger(ACTIONS_LOGGER)

    # ---- hook: PostToolUse (called by ToolGate for every allowed call) -----

    def record_executed(
        self,
        call: ToolCall,
        response: Any,
        ctx: FilterContext,
        *,
        batch_id: str | None = None,
        mail: MailContext | None = None,
    ) -> None:
        """Register an allowed write or delete. ``batch_id`` groups the actions of an inbox
        cleanup batch (plan phase 4, § 7). ``mail`` is the context of a mail write from its decision
        (D-091); without it, a Gmail write takes the sender and subject from the open pass. Never
        raises: errors are logged without content."""
        try:
            self._record(call, response, ctx, batch_id, mail)
        except Exception as exc:
            self._logger.error(
                "could not record an executed action",
                extra={"event": "action", "reason": type(exc).__name__},
            )

    def _record(
        self,
        call: ToolCall,
        response: Any,
        ctx: FilterContext,
        batch_id: str | None,
        mail: MailContext | None,
    ) -> None:
        if call.name in QUEUED_LOCAL_TOOLS:
            return
        spec = self._catalog.get(call.name)
        if spec is None or spec.kind is Kind.READ:
            return
        if ctx.context is Context.EXACT:
            # The service owns this action; it only needs the response for the inverse.
            if not is_connector_error(response):
                self._exact.append(ExactResult(call=call, response=response))
            return
        if is_connector_error(response):
            return
        inverses = as_calls(self._inverse_at_record(spec, call, response))
        calendar_id, event_id = _event_pair(_single(inverses))
        context = mail if mail is not None else self._observed_context(call)
        record = self._repo.add(
            action_type="executed",
            capability=str(spec.capability),
            description=(context.verb if context is not None else self._description_of(call, spec)),
            call_json=canonical_call_json(call),
            inverse_json=canonical_calls_json(inverses) if inverses else None,
            status="done",
            calendar_id=calendar_id,
            event_id=event_id,
            batch_id=batch_id,
            sender=context.sender if context is not None else None,
            subject=context.subject if context is not None else None,
            mail_reason=context.reason if context is not None else None,
        )
        # A batch's actions are not announced one by one: the cleanup panel shows the batch (D-049).
        if batch_id is None:
            self._announce(record)

    def _observed_context(self, call: ToolCall) -> MailContext | None:
        """The mail context of a chat write on a message the open pass read (D-091). A chat write
        has no decision, so it has no reason. None for any other call, or when the pass did not
        read the message."""
        verb = mail_verb(call) if call.name.startswith(GMAIL_PREFIX) else None
        message_id = call.input.get("messageId")
        if verb is None or self._observed_message is None or not isinstance(message_id, str):
            return None
        try:
            message = self._observed_message(message_id)
        except Exception:
            return None
        if message is None:
            return None
        return MailContext(
            verb=verb,
            sender=sender_text(message.display_name, message.sender),
            subject=clip_subject(message.subject),
        )

    def _inverse_at_record(
        self, spec: ToolSpec, call: ToolCall, response: Any
    ) -> ToolCall | tuple[ToolCall, ...] | None:
        """The inverse of a chat write, built right after the write. An edit reads the photo the
        event had before it: the photo is saved after this hook runs (D-068). A Gmail write reads
        the labels its message had in the open mail pass (D-085)."""
        if spec.photo_inverse is not None:
            return spec.photo_inverse(call.input, self._photo_before(call.input))
        if spec.pass_inverse is not None:
            return spec.pass_inverse(call.input, self._labels_before(call.input))
        return _inverse_of(spec, call, response)

    def _labels_before(self, tool_input: Mapping[str, Any]) -> tuple[str, ...] | None:
        message_id = tool_input.get("messageId")
        if self._previous_labels is None or not isinstance(message_id, str):
            return None
        try:
            return self._previous_labels(message_id)
        except Exception:
            return None

    def _photo_before(self, tool_input: Mapping[str, Any]) -> EventPhoto | None:
        calendar = tool_input.get("calendarId")
        event_id = tool_input.get("eventId")
        if self._previous_photo is None or not isinstance(event_id, str):
            return None
        if calendar is not None and not isinstance(calendar, str):
            return None
        try:
            return self._previous_photo(calendar, event_id)
        except Exception:
            return None

    def _description_of(self, call: ToolCall, spec: ToolSpec) -> str:
        if self._describe_write is not None:
            named = self._describe_write(call)
            if named is not None:
                return named
        return DESCRIPTIONS.get(call.name, _DEFAULT_DESCRIPTIONS[spec.kind])

    def record_done(
        self,
        call: ToolCall,
        inverse: ToolCall | tuple[ToolCall, ...] | None,
        description: str | None = None,
        *,
        mail: MailContext | None = None,
    ) -> None:
        """Register a write that the TO-DO sync or a project operation made in Notion, with the
        inverse it built. ``description`` names what was done (F-03); without it the generic
        phrase of the tool is used. ``mail`` is the context of a mail write (D-091): its verb is the
        description when none is given.

        The sync knows the previous values (the cache), which the connector does not return, so
        it passes the inverse. Never raises: a failure only logs the exception name.
        """
        try:
            spec = self._catalog.get(call.name)
            if spec is None or spec.kind is Kind.READ:
                raise ValueError("only catalogued writes can be recorded as done")
            inverses = as_calls(inverse)
            calendar_id, event_id = _event_pair(_single(inverses))
            fallback = mail.verb if mail is not None else None
            record = self._repo.add(
                action_type="executed",
                capability=str(spec.capability),
                description=description
                or fallback
                or DESCRIPTIONS.get(call.name, _DEFAULT_DESCRIPTIONS[spec.kind]),
                call_json=canonical_call_json(call),
                inverse_json=canonical_calls_json(inverses) if inverses else None,
                status="done",
                calendar_id=calendar_id,
                event_id=event_id,
                sender=mail.sender if mail is not None else None,
                subject=mail.subject if mail is not None else None,
                mail_reason=mail.reason if mail is not None else None,
            )
        except Exception as exc:
            self._logger.error(
                "could not record a synced action",
                extra={"event": "action", "reason": type(exc).__name__},
            )
            return
        self._announce(record)

    def _announce(self, record: ActionRecord) -> None:
        """Publish the creation of an action. The record already exists: a failure only logs."""
        if self._publish is None:
            return
        try:
            self._publish(change_of(record, record.status, None))
        except Exception as exc:
            self._logger.error(
                "could not publish an action change",
                extra={"event": "action", "reason": type(exc).__name__},
            )

    # ---- exact-order slot (used by the service, under its lock) ------------

    def start_exact(self) -> None:
        self._exact = []

    def take_exact(self) -> list[ExactResult]:
        """The calls of the exact order that executed, in the order they ran (D-049, D-055)."""
        result = self._exact
        self._exact = []
        return result

    def inverse_for(self, call: ToolCall, response: Any) -> ToolCall | tuple[ToolCall, ...] | None:
        """The inverse of a call the service ran (accept, partial batch): a call, a batch or None.
        An edit has none here: the service asks after the write, when the photo before it is gone
        (D-068)."""
        spec = self._catalog.get(call.name)
        if spec is None or spec.photo_inverse is not None:
            return None
        if spec.pass_inverse is not None:
            return spec.pass_inverse(call.input, self._labels_before(call.input))
        return _inverse_of(spec, call, response)

    # ---- filter: ownership of events (D-037) -------------------------------

    def is_jarvis_event(self, calendar_id: str | None, event_id: str) -> bool:
        """True if a done or accepted create_event made this (calendar, event) pair (D-072).

        "primary", no calendar, and the principal's own id are the same calendar. Fails closed:
        any error reading the store answers False.
        """
        try:
            principal = self._principal() if self._principal is not None else None
            wanted = canonical_calendar_id(calendar_id, principal)
            return any(
                record.event_id == event_id
                and canonical_calendar_id(record.calendar_id, principal) == wanted
                for status in _OWNING_STATUSES
                for record in self._repo.list_by_status(status)
            )
        except Exception:
            return False

    # ---- questions and rule proposals (D-082, D-087) -------------------------

    def ask(
        self,
        *,
        message_id: str,
        sender: str,
        subject: str,
        snippet: str,
    ) -> ActionRecord:
        """A question about a doubtful message: the three answers, shown as plain text. It runs
        nothing; answering it is the mail answer service's job."""
        record = self._repo.add(
            action_type="question",
            capability=MAIL_CAPABILITY,
            description=QUESTION_DESCRIPTION,
            call_json="{}",
            inverse_json=None,
            status="pending",
            message_id=message_id,
            sender=sender,
            subject=subject,
            snippet=snippet,
            options=QUESTION_OPTIONS,
        )
        self._announce(record)
        return record

    def pending_question_for(self, message_id: str) -> ActionRecord | None:
        return self._repo.pending_question_for(message_id)

    def annotate_pending(self, action_id: int, reason: str) -> bool:
        """Keep a pending action pending and note why an attempt on it failed (plan phase 4)."""
        return self._repo.annotate_pending(action_id, reason)

    def propose_rule(self, call_json: str, description: str) -> ActionRecord:
        """A proposal of a change to reglas-correo.yaml (D-087). ``call_json`` is the change
        itself, canonical JSON; nothing runs until the user accepts it."""
        record = self._repo.add(
            action_type="proposed",
            capability=MAIL_CAPABILITY,
            description=description,
            call_json=call_json,
            inverse_json=None,
            status="pending",
        )
        self._announce(record)
        return record

    def answer(
        self, action_id: int, expected: ActionStatus, reason: str | None, answer: str
    ) -> bool:
        """Move a pending question to ``answered`` with the user's answer (compare-and-set)."""
        return self._repo.transition(action_id, expected, "answered", reason, answer=answer)

    # ---- proposals ---------------------------------------------------------

    def propose(self, call: ToolCall, description: str) -> ActionRecord:
        return self.propose_calls([call], description)

    def propose_calls(self, calls: Sequence[ToolCall], description: str) -> ActionRecord:
        """A proposal that runs a batch of calls when accepted (plan § 7: deletions in chunks)."""
        if not calls:
            raise ValueError("a proposal needs at least one call")
        writes = [self._catalog.get(call.name) for call in calls]
        catalogued = [spec for spec in writes if spec is not None and spec.kind is not Kind.READ]
        if len(catalogued) != len(calls):
            raise ValueError("only catalogued writes or deletes can be proposed")
        record = self._repo.add(
            action_type="proposed",
            capability=str(catalogued[0].capability),
            description=description,
            call_json=canonical_calls_json(calls),
            inverse_json=None,
            status="pending",
            expires_at=self._clock() + PROPOSAL_TTL,
        )
        self._announce(record)
        return record

    def is_expired(self, record: ActionRecord) -> bool:
        return record.expires_at is not None and self._clock() >= record.expires_at

    def pending_expired(self) -> list[ActionRecord]:
        return [
            record for record in self._repo.list_by_status("pending") if self.is_expired(record)
        ]

    # ---- state -------------------------------------------------------------

    def of_batch(self, batch_id: str) -> list[ActionRecord]:
        """The actions an inbox cleanup batch wrote, in the order they ran."""
        return self._repo.list_by_batch(batch_id)

    def keepable_records(self) -> list[ActionRecord]:
        """The done actions Keep can settle, in order (D-091)."""
        return [record for record in self._repo.list_by_status("done") if is_keepable(record)]

    def get(self, action_id: int) -> ActionRecord | None:
        return self._repo.get(action_id)

    def transition(
        self,
        action_id: int,
        expected: ActionStatus,
        new: ActionStatus,
        reason: str | None = None,
    ) -> bool:
        """Compare-and-set from ``expected`` to ``new``, if the state machine allows the change.

        ``reason`` is a code (a filter rule or a fixed reason) stored with the new status.
        """
        if (expected, new) not in ALLOWED_TRANSITIONS:
            return False
        return self._repo.transition(action_id, expected, new, reason)

    def set_inverse(self, action_id: int, inverse_json: str) -> bool:
        calendar_id, event_id = _event_pair_of_json(inverse_json)
        return self._repo.set_inverse(action_id, inverse_json, calendar_id, event_id)


def _inverse_of(
    spec: ToolSpec, call: ToolCall, response: Any
) -> ToolCall | tuple[ToolCall, ...] | None:
    if spec.inverse is None:
        return None
    return spec.inverse(call.input, response)


def as_calls(value: ToolCall | tuple[ToolCall, ...] | None) -> tuple[ToolCall, ...] | None:
    """An inverse as a batch: None stays None (not undoable), one call is a batch of one."""
    if value is None:
        return None
    if isinstance(value, ToolCall):
        return (value,)
    return tuple(value)


def _single(calls: tuple[ToolCall, ...] | None) -> ToolCall | None:
    """The only call of a batch, or None when there is no batch or it has several calls."""
    return calls[0] if calls is not None and len(calls) == 1 else None


def _event_pair(inverse: ToolCall | None) -> tuple[str | None, str | None]:
    """The (calendar, event) pair a create's inverse deletes, or (None, None) for any other
    inverse. A missing ``calendarId`` in the inverse means "primary" (D-072)."""
    if inverse is None or inverse.name != CALENDAR_DELETE_EVENT:
        return None, None
    calendar = inverse.input.get("calendarId", CALENDAR_PRIMARY)
    event_id = inverse.input.get("eventId")
    if not isinstance(calendar, str) or not isinstance(event_id, str):
        return None, None
    return calendar, event_id


def _event_pair_of_json(inverse_json: str) -> tuple[str | None, str | None]:
    try:
        inverse = parse_call_json(inverse_json)
    except ValueError:
        return None, None
    return _event_pair(inverse)


def is_keepable(record: ActionRecord) -> bool:
    """A done executed write with an inverse, outside a cleanup batch: what the panel offers to
    keep (D-091). A batch is kept or undone as a whole, by the cleanup view."""
    return (
        record.action_type == "executed"
        and record.inverse_json is not None
        and record.batch_id is None
    )
