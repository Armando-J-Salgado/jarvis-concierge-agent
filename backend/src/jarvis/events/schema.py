"""The event envelope the API sends over the WebSocket (version 1).

Every event is ``{"v": 1, "type", "command_id", "ts", "payload"}``. ``command_id`` is the order
the event belongs to, or ``null`` when it comes from outside an order (idle status, quota
read from the bus, proposals). ``ts`` is an aware UTC datetime and is always injected by the
caller (the clock is injectable, D-046).

Payloads never carry tool arguments, the text of an order or connector responses (D-050).
Every model forbids extra fields, so a payload cannot grow one by accident.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    model_serializer,
)

from jarvis.store.repositories import ActionStatus, ActionType

PROTOCOL_VERSION = 1

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


class _Strict(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---- payloads ----------------------------------------------------------------


# The part of the work an ``acting`` status names, in simple terms (D-121). A fixed literal: it
# never carries content (D-095).
Step = Literal["calendar", "mail", "todos", "news", "writing"]


class StatusPayload(_Strict):
    state: Literal["idle", "queued", "thinking", "acting"]
    position: int | None
    # Only with ``acting`` from a read or from the daily summary. Without it the key is left out
    # of the JSON, so the payloads of every other status stay as they were (v stays 1).
    step: Step | None = None

    @model_serializer(mode="wrap")
    def _leave_out_empty_step(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data: dict[str, Any] = handler(self)
        if data.get("step") is None:
            data.pop("step", None)
        return data


class TextPayload(_Strict):
    delta: str


class ToolPayload(_Strict):
    """The verdict for one call. The name of the tool is public; its input is never sent."""

    name: str
    allowed: bool
    reason: str
    rule: str


class ActionPayload(_Strict):
    action_id: int
    action_type: ActionType
    status: ActionStatus
    capability: str
    description: str
    reason: str | None
    # A mail action's sender, subject and reason of its decision, as plain text (D-091). NULL on
    # every other action.
    sender: str | None = None
    subject: str | None = None
    mail_reason: str | None = None


class QuotaPayload(_Strict):
    five_hour_pct: float | None
    seven_day_pct: float | None
    five_hour_resets_at: int | None
    seven_day_resets_at: int | None


class ErrorPayload(_Strict):
    kind: str
    message: str


class DonePayload(_Strict):
    session_id: str | None


class PanelPayload(_Strict):
    """A panel's data. The TO-DOs panel (plan § 6) sends ``today``, ``tomorrow``, ``updated_at``,
    ``pending_sync`` and ``stale``. The Dates panel (plan phase 3, § 5) sends ``updated_at``,
    ``timezone``, ``window``, ``calendars`` and ``events``."""

    panel: str
    data: dict[str, Any]


# ---- envelopes ---------------------------------------------------------------


class _Envelope(_Strict):
    v: Literal[1] = PROTOCOL_VERSION
    command_id: str | None
    ts: AwareDatetime


class StatusEvent(_Envelope):
    type: Literal["status"] = "status"
    payload: StatusPayload


class TextEvent(_Envelope):
    type: Literal["text"] = "text"
    payload: TextPayload


class ToolEvent(_Envelope):
    type: Literal["tool"] = "tool"
    payload: ToolPayload


class ActionEvent(_Envelope):
    type: Literal["action"] = "action"
    payload: ActionPayload


class QuotaEvent(_Envelope):
    type: Literal["quota"] = "quota"
    payload: QuotaPayload


class ErrorEvent(_Envelope):
    type: Literal["error"] = "error"
    payload: ErrorPayload


class DoneEvent(_Envelope):
    type: Literal["done"] = "done"
    payload: DonePayload


class PanelEvent(_Envelope):
    type: Literal["panel"] = "panel"
    payload: PanelPayload


Event = Annotated[
    StatusEvent
    | TextEvent
    | ToolEvent
    | ActionEvent
    | QuotaEvent
    | ErrorEvent
    | DoneEvent
    | PanelEvent,
    Field(discriminator="type"),
]
