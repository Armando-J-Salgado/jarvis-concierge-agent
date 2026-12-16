"""HTTP routes (plan § 8). Everything except ``/health`` needs the token (D-046).

Orders and action operations go through the command queue and answer ``202`` with their
``command_id`` and position; the result arrives on the WebSocket. Reads answer at once.
Error bodies are fixed English sentences (D-051) and never echo the request.
"""

from collections.abc import Callable
from typing import Annotated, Any, get_args

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from starlette.requests import Request

from jarvis import __version__
from jarvis.api.command_queue import Accepted, QueueFullError
from jarvis.api.security import require_token
from jarvis.api.state import Services, get_services
from jarvis.store.repositories import ActionRecord, ActionStatus

MAX_COMMAND_LENGTH = 4000
UNDOABLE_STATUSES: frozenset[str] = frozenset({"done", "accepted", "undo_failed"})
ALL_STATUSES: tuple[ActionStatus, ...] = get_args(ActionStatus)

protected = APIRouter(dependencies=[Depends(require_token)])
public = APIRouter()

ServicesDep = Annotated[Services, Depends(get_services)]


class CommandIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=MAX_COMMAND_LENGTH)


class AcceptedOut(BaseModel):
    command_id: str
    position: int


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
        # The store keeps no reason for a status; the reason travels on the WebSocket only.
        reason=None,
        created_at=record.created_at.isoformat(),
        updated_at=record.updated_at.isoformat(),
        expires_at=record.expires_at.isoformat() if record.expires_at is not None else None,
        undoable=record.status in UNDOABLE_STATUSES and record.inverse_json is not None,
    )


# ---- protected ----------------------------------------------------------------


@protected.post("/command", status_code=202, response_model=AcceptedOut)
async def post_command(body: CommandIn, services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_command(body.text))


@protected.post("/actions/{action_id}/undo", status_code=202, response_model=AcceptedOut)
async def post_undo(action_id: int, services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_undo(action_id))


@protected.post("/actions/{action_id}/accept", status_code=202, response_model=AcceptedOut)
async def post_accept(action_id: int, services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_accept(action_id))


@protected.post("/actions/{action_id}/reject", status_code=202, response_model=AcceptedOut)
async def post_reject(action_id: int, services: ServicesDep) -> AcceptedOut:
    return _accepted(lambda: services.queue.enqueue_reject(action_id))


@protected.post("/session/reset", status_code=202, response_model=AcceptedOut)
async def post_session_reset(services: ServicesDep) -> AcceptedOut:
    return _accepted(services.queue.enqueue_reset_session)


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
    return [_action_out(record) for record in records]


@protected.get("/quota")
async def get_quota(services: ServicesDep) -> dict[str, Any]:
    quota = services.bus.last_quota
    if quota is None:
        return {"status": "unknown"}
    return quota.payload.model_dump()


# ---- public ------------------------------------------------------------------


@public.get("/health")
async def get_health(request: Request) -> dict[str, str]:
    services = get_services(request)
    return {
        "profile": services.settings.env,
        "brain": services.settings.brain,
        "version": __version__,
    }
