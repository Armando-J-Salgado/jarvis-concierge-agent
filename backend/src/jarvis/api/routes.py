"""HTTP routes (plan § 8). Everything except ``/health`` needs the token (D-046).

Orders and action operations go through the command queue and answer ``202`` with their
``command_id`` and position; the result arrives on the WebSocket. Reads answer at once.
Error bodies are fixed English sentences (D-051) and never echo the request.
"""

from collections.abc import Callable
from typing import Annotated, Any, Literal, get_args

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request

from jarvis import __version__
from jarvis.api.command_queue import Accepted, QueueFullError
from jarvis.api.security import require_token
from jarvis.api.state import Services, get_services
from jarvis.api.tickets import TICKET_TTL
from jarvis.mail.cleanup import CleanupError
from jarvis.store.repositories import ActionRecord, ActionStatus
from jarvis.todos.model import todo_to_json
from jarvis.todos.service import (
    WRITES_BLOCKED_CODE,
    WRITES_BLOCKED_REASON,
    UnknownTodoError,
    WritesBlockedError,
)

MAX_COMMAND_LENGTH = 4000
MAIL_BLOCKED_CODE = "mail_not_released"
MAIL_BLOCKED_REASON = "mail is not released for this profile"
UNDOABLE_STATUSES: frozenset[str] = frozenset({"done", "accepted", "undo_failed"})
KEPT_REASON = "the action was kept, so it can no longer be undone"
KEEP_REASONS: dict[str, str] = {
    "invalid_state": "only a done action of the chat or the mail can be kept",
    "not_undoable": "the action has no inverse, so it cannot be kept",
    "batch": "an action of a cleanup batch is kept or undone by the cleanup view",
}
ALL_STATUSES: tuple[ActionStatus, ...] = get_args(ActionStatus)

protected = APIRouter(dependencies=[Depends(require_token)])
public = APIRouter()

ServicesDep = Annotated[Services, Depends(get_services)]


class CommandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_COMMAND_LENGTH)


class TodoStatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["pending", "in_progress", "finished"]


CleanupCategory = Literal["promotions", "social", "updates", "primary"]
CleanupAction = Literal["trash", "read", "label", "none"]
MAX_EXCLUDE_IDS = 500


class CleanupStartIn(BaseModel):
    """The category a simulation starts for (plan phase 4, § 7, D-088)."""

    model_config = ConfigDict(extra="forbid")

    category: CleanupCategory


class CleanupExcludeIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[str] = Field(min_length=1, max_length=MAX_EXCLUDE_IDS)
    excluded: bool


class MailTriageIn(BaseModel):
    """``days`` is used only when no triage pass has run yet (D-083)."""

    model_config = ConfigDict(extra="forbid")

    days: int | None = Field(default=None, ge=1, le=60)


class AnswerIn(BaseModel):
    """The answer to a doubtful message (D-082): the three answers of the question."""

    model_config = ConfigDict(extra="forbid")

    answer: Literal["important", "informational", "junk"]


class AcceptedOut(BaseModel):
    command_id: str
    position: int


class TicketOut(BaseModel):
    ticket: str
    expires_in: int


class ActionOut(BaseModel):
    """An action as the client sees it. Never the call, never the inverse call (D-049, D-050)."""

    id: int
    type: str
    capability: str
    description: str
    status: str
    reason: str | None
    created_at: str
    updated_at: str
    expires_at: str | None
    undoable: bool
    # A question's text, shown as plain text only (D-082). NULL for every other action.
    sender: str | None = None
    subject: str | None = None
    snippet: str | None = None
    options: list[str] | None = None
    answer: str | None = None
    # A mail action's reason of its decision (D-091), as plain text. NULL on every other action.
    mail_reason: str | None = None


class KeepOut(BaseModel):
    id: int
    status: str


class KeptAllOut(BaseModel):
    kept: int


def _cleanup_http(exc: CleanupError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail={"code": exc.code, "reason": exc.reason})


def _cleanup_accepted(check: Callable[[], None], enqueue: Callable[[], Accepted]) -> AcceptedOut:
    """Checks the state of the run (the 409 or 404 comes before anything is queued), then queues."""
    try:
        check()
    except CleanupError as exc:
        raise _cleanup_http(exc) from exc
    return _accepted(enqueue)


def _accepted(enqueue: Callable[[], Accepted]) -> AcceptedOut:
    try:
        accepted = enqueue()
    except QueueFullError:
        raise HTTPException(status_code=429, detail="the command queue is full") from None
    return AcceptedOut(command_id=accepted.command_id, position=accepted.position)


def _action_out(record: ActionRecord) -> ActionOut:
    return ActionOut(
        id=record.id,
        type=record.action_type,
        capability=record.capability,
        description=record.description,
        status=record.status,
        reason=record.reason,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
        expires_at=record.expires_at.isoformat() if record.expires_at is not None else None,
        undoable=_is_undoable(record),
        sender=record.sender,
        subject=record.subject,
        snippet=record.snippet,
        options=list(record.options) if record.options is not None else None,
        answer=record.answer,
        mail_reason=record.mail_reason,
    )


# ---- protected ----------------------------------------------------------------


@protected.post("/command", status_code=202, response_model=AcceptedOut)
async def post_command(body: CommandIn, services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_command(body.text))


@protected.post("/actions/{action_id}/undo", status_code=202, response_model=AcceptedOut)
async def post_undo(action_id: int, services: ServicesDep) -> AcceptedOut:
    record = services.actions_repo.get(action_id)
    if record is not None and record.status == "kept":
        # A kept action is final: the user gave its change a Keep (D-091). Nothing is queued.
        raise HTTPException(
            status_code=409,
            detail={"code": "invalid_state", "reason": KEPT_REASON},
        )
    return _accepted(lambda: services.queue.enqueue_undo(action_id))


@protected.post("/actions/{action_id}/accept", status_code=202, response_model=AcceptedOut)
async def post_accept(action_id: int, services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_accept(action_id))


@protected.post("/actions/{action_id}/answer", status_code=202, response_model=AcceptedOut)
async def post_answer(action_id: int, body: AnswerIn, services: ServicesDep) -> AcceptedOut:
    """Answers a doubtful message (D-082). Refused at once, without running anything, when the
    action is missing, is not a pending question, or the profile does not release mail."""
    record = services.actions_repo.get(action_id)
    if record is None:
        raise HTTPException(status_code=404, detail="the action does not exist")
    if not services.mail.enabled:
        raise HTTPException(
            status_code=409,
            detail={"code": MAIL_BLOCKED_CODE, "reason": MAIL_BLOCKED_REASON},
        )
    if record.action_type != "question" or record.status != "pending":
        raise HTTPException(
            status_code=409,
            detail={"code": "invalid_state", "reason": "the action is not a pending question"},
        )
    answer = body.answer
    return _accepted(
        lambda: services.queue.enqueue_job(lambda: services.answers.answer(action_id, answer))
    )


@protected.post("/actions/{action_id}/reject", status_code=202, response_model=AcceptedOut)
async def post_reject(action_id: int, services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_reject(action_id))


@protected.post("/actions/{action_id}/keep", response_model=KeepOut)
async def post_keep(action_id: int, services: ServicesDep) -> KeepOut:
    """Keeps a done action (D-091): it leaves the panel and can no longer be undone. Only a done,
    undoable action outside a cleanup batch is kept; anything else answers 409. No connector runs,
    so the answer is immediate and not queued."""
    outcome = await services.actions.keep(action_id)
    if not outcome.ok:
        raise _keep_http(outcome.reason)
    return KeepOut(id=action_id, status="kept")


@protected.post("/actions/keep-all", response_model=KeptAllOut)
async def post_keep_all(services: ServicesDep) -> KeptAllOut:
    """Keeps every done, undoable action outside a cleanup batch (D-091). Answers how many."""
    return KeptAllOut(kept=await services.actions.keep_all())


@protected.post("/session/reset", status_code=202, response_model=AcceptedOut)
async def post_session_reset(services: ServicesDep) -> AcceptedOut:
    return _accepted(services.queue.enqueue_reset_session)


@protected.post("/ws/ticket", response_model=TicketOut)
async def post_ws_ticket(services: ServicesDep) -> TicketOut:
    """A one-time ticket for ``/ws?ticket=`` (D-063). The browser uses it so the token never
    reaches a URL."""
    return TicketOut(ticket=services.tickets.issue(), expires_in=int(TICKET_TTL.total_seconds()))


@protected.get("/actions", response_model=list[ActionOut])
async def get_actions(
    services: ServicesDep,
    status: Annotated[ActionStatus | None, Query()] = None,
) -> list[ActionOut]:
    await services.actions.expire_stale()
    if status is not None:
        records = services.actions_repo.list_by_status(status)
    else:
        records = [
            record for name in ALL_STATUSES for record in services.actions_repo.list_by_status(name)
        ]
        records.sort(key=lambda record: record.id)
    # The actions of an inbox cleanup batch are shown by the cleanup view, one batch at a time,
    # not one by one here (plan phase 4, § 7). A kept action has left the panel (D-091).
    return [
        _action_out(record)
        for record in records
        if record.batch_id is None and record.status != "kept"
    ]


@protected.get("/quota")
async def get_quota(services: ServicesDep) -> dict[str, Any]:
    quota = services.bus.last_quota
    if quota is None:
        return {"status": "unknown"}
    return quota.payload.model_dump()


# ---- TO-DOs (plan § 6, § 7) ---------------------------------------------------


def _require_writes(services: Services) -> None:
    """Production refuses TO-DO writes until ``todos_notion`` is released (D-028)."""
    if not services.todos.writes_allowed:
        raise HTTPException(
            status_code=403,
            detail={"code": WRITES_BLOCKED_CODE, "reason": WRITES_BLOCKED_REASON},
        )


@protected.get("/todos")
async def get_todos(services: ServicesDep) -> dict[str, Any]:
    return services.todos.panel_data()


@protected.post("/todos/refresh", status_code=202, response_model=AcceptedOut)
async def post_todos_refresh(services: ServicesDep) -> AcceptedOut:
    """The TO-DOs Refresh also schedules the mail triage when mail is allowed (plan phase 4)."""

    def enqueue() -> Accepted:
        accepted = services.queue.enqueue_job(services.todos.refresh)
        if services.mail.enabled:
            services.queue.enqueue_job(services.mail.refresh)
        return accepted

    return _accepted(enqueue)


@protected.post("/todos/sync", status_code=202, response_model=AcceptedOut)
async def post_todos_sync(services: ServicesDep) -> AcceptedOut:
    _require_writes(services)
    return _accepted(lambda: services.queue.enqueue_job(services.todos.sync))


@protected.post("/todos/{todo_id}/status")
async def post_todo_status(
    todo_id: str, body: TodoStatusIn, services: ServicesDep
) -> dict[str, Any]:
    _require_writes(services)
    try:
        todo = services.todos.set_status(todo_id, body.status)
    except UnknownTodoError:
        raise HTTPException(status_code=404, detail="the TO-DO is not in the cache") from None
    except WritesBlockedError:
        raise HTTPException(
            status_code=403,
            detail={"code": WRITES_BLOCKED_CODE, "reason": WRITES_BLOCKED_REASON},
        ) from None
    return todo_to_json(todo)


# ---- Fechas (phase 3, § 5) ----------------------------------------------------


@protected.get("/dates")
async def get_dates(services: ServicesDep) -> dict[str, Any]:
    return services.dates.panel_data()


@protected.post("/dates/refresh", status_code=202, response_model=AcceptedOut)
async def post_dates_refresh(services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_job(services.dates.refresh))


# ---- Noticias (phase 3, § 6) --------------------------------------------------


@protected.get("/news")
async def get_news(services: ServicesDep) -> dict[str, Any]:
    return services.news.panel_data()


NO_SUMMARY: dict[str, Any] = {
    "id": None,
    "created_at": None,
    "status": "none",
    "text": None,
    "sections": None,
    "fallback": None,
    "quota_before": None,
    "quota_after": None,
    "informational": [],
    "stale_sections": [],
    "reason": None,
}


@protected.get("/summary")
async def get_summary(services: ServicesDep) -> dict[str, Any]:
    """The last daily summary (plan phase 5, D-097): its text, its five sections, the stale ones
    and the quota before and after. ``status`` is ``none`` before the first one, then ``running``,
    ``done`` or ``failed``. Nothing here reads a connector."""
    latest = services.summary.latest()
    return NO_SUMMARY if latest is None else latest


@protected.post("/summary", status_code=202, response_model=AcceptedOut)
async def post_summary(services: ServicesDep) -> AcceptedOut:
    """Schedules the daily summary after the queued orders (D-048). A second one while a summary
    is queued or running is refused with 409 ``summary_running`` (D-097)."""
    if not services.summary.claim():
        raise HTTPException(
            status_code=409,
            detail={"code": "summary_running", "reason": "a daily summary is already running"},
        )

    def enqueue() -> Accepted:
        try:
            return services.queue.enqueue_job(services.summary.run_claimed)
        except Exception:
            services.summary.release()
            raise

    return _accepted(enqueue)


@protected.get("/mail")
async def get_mail(services: ServicesDep) -> dict[str, Any]:
    """The last mail triage pass (plan phase 4, D-083): counts, whether more mail waits, and the own
    labels that Gmail does not have. Counts and codes only."""
    return services.mail.panel_data()


@protected.post("/mail/triage", status_code=202, response_model=AcceptedOut)
async def post_mail_triage(services: ServicesDep, body: MailTriageIn | None = None) -> AcceptedOut:
    """Schedules one triage pass. Production refuses it until ``mail`` is released (D-028)."""
    if not services.mail.enabled:
        raise HTTPException(
            status_code=409,
            detail={"code": MAIL_BLOCKED_CODE, "reason": MAIL_BLOCKED_REASON},
        )
    days = None if body is None else body.days
    return _accepted(lambda: services.queue.enqueue_job(lambda: services.mail.refresh(days)))


@protected.get("/mail/cleanup")
async def get_mail_cleanup(services: ServicesDep) -> dict[str, Any]:
    """The inbox cleanup by category (plan phase 4, § 7): each run with its counts by action, its
    approval, its results and its batches. Counts and codes only."""
    return services.cleanup.panel_data()


@protected.get("/mail/cleanup/{category}/messages")
async def get_mail_cleanup_messages(
    category: CleanupCategory,
    services: ServicesDep,
    action: Annotated[CleanupAction | None, Query()] = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> dict[str, Any]:
    """A page of the messages of a category, with their planned action and exclusion."""
    return services.cleanup.messages(category, action=action, offset=offset, limit=limit)


@protected.post("/mail/cleanup/simulate", status_code=202, response_model=AcceptedOut)
async def post_mail_cleanup_simulate(body: CleanupStartIn, services: ServicesDep) -> AcceptedOut:
    """Starts or resumes the simulation of a category. It writes nothing in Gmail, so production
    accepts it before ``mail`` is released."""
    category = body.category
    return _cleanup_accepted(
        lambda: services.cleanup.check_simulate(category),
        lambda: services.queue.enqueue_job(lambda: services.cleanup.simulate(category)),
    )


@protected.post("/mail/cleanup/{category}/exclude")
async def post_mail_cleanup_exclude(
    category: CleanupCategory, body: CleanupExcludeIn, services: ServicesDep
) -> dict[str, int]:
    """Excludes (or includes) messages of a simulated category."""
    try:
        changed = services.cleanup.exclude(category, body.ids, body.excluded)
    except CleanupError as exc:
        raise _cleanup_http(exc) from exc
    return {"changed": changed}


@protected.post("/mail/cleanup/{category}/approve")
async def post_mail_cleanup_approve(
    category: CleanupCategory, services: ServicesDep
) -> dict[str, Any]:
    """Freezes a simulated category with the counts the user sees (D-088)."""
    try:
        services.cleanup.approve(category)
    except CleanupError as exc:
        raise _cleanup_http(exc) from exc
    return services.cleanup.panel_data()


@protected.post("/mail/cleanup/{category}/execute", status_code=202, response_model=AcceptedOut)
async def post_mail_cleanup_execute(
    category: CleanupCategory, services: ServicesDep
) -> AcceptedOut:
    """Executes an approved category, or resumes a paused execution. Production refuses it until
    ``mail`` is released (D-028), before anything runs."""
    return _cleanup_accepted(
        lambda: services.cleanup.check_execute(category),
        lambda: services.queue.enqueue_job(lambda: services.cleanup.execute(category)),
    )


@protected.post(
    "/mail/cleanup/batches/{batch_id}/undo", status_code=202, response_model=AcceptedOut
)
async def post_mail_cleanup_undo(batch_id: str, services: ServicesDep) -> AcceptedOut:
    """Undoes every action of a cleanup batch (D-086)."""
    return _cleanup_accepted(
        lambda: services.cleanup.check_undo(batch_id),
        lambda: services.queue.enqueue_job(lambda: services.cleanup.undo(batch_id)),
    )


@protected.post("/news/refresh", status_code=202, response_model=AcceptedOut)
async def post_news_refresh(services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_job(services.news.refresh))


# ---- public ------------------------------------------------------------------


@public.get("/health")
async def get_health(request: Request) -> dict[str, str]:
    services = get_services(request)
    return {
        "profile": services.settings.env,
        "brain": services.settings.brain,
        "version": __version__,
    }


def _keep_http(reason: str | None) -> HTTPException:
    """The HTTP answer of a refused Keep: 404 for a missing action, 500 for a failure, 409 else."""
    if reason == "not_found":
        return HTTPException(status_code=404, detail="the action does not exist")
    if reason == "internal_error":
        return HTTPException(status_code=500, detail="the action could not be kept")
    code = reason or "state_changed"
    return HTTPException(
        status_code=409,
        detail={"code": code, "reason": KEEP_REASONS.get(code, "the action cannot be kept now")},
    )


def _is_undoable(record: ActionRecord) -> bool:
    """Same rule as the service: ``failed`` is undoable only for a partial batch (plan § 7)."""
    if record.inverse_json is None:
        return False
    if record.status in UNDOABLE_STATUSES:
        return True
    return record.status == "failed" and record.reason == "partial"
