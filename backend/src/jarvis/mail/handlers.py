"""The handlers of the mail local tools (plan phase 4, § 5 step 7). The brain calls them for
``mcp__jarvis__mail_read``, ``mcp__jarvis__mail_triage`` and ``mcp__jarvis__mail_classes``.

``mail_read`` answers from the state of the last pass and never reads Gmail. ``mail_triage`` asks
the order in progress to wait for a pass (D-118): the pass runs after the first turn and then the
order answers with its result. A pass writes to Gmail, so it is never cut short (not cancellable).
``mail_classes`` takes the classes of the classification batch (D-080). A bad argument raises; the
brain turns that into an error result for the model.
"""

from typing import Any

from jarvis.brain.local_tools import LocalHandler, ReadDefer, ReadFailedError
from jarvis.mail.classify import BatchClassifier
from jarvis.mail.service import MailTriageService, summary_text

MAX_DAYS = 60


def mail_handlers(
    service: MailTriageService,
    classifier: BatchClassifier,
    defer: ReadDefer,
) -> dict[str, LocalHandler]:
    async def mail_read(_arguments: dict[str, Any]) -> Any:
        data = service.panel_data()
        return {**data, "summary": summary_text(data)}

    async def mail_triage(arguments: dict[str, Any]) -> Any:
        days = arguments.get("days")
        if days is not None and (
            not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= MAX_DAYS
        ):
            raise ValueError("days must be a whole number of days, from 1 to 60")
        if not service.enabled:
            raise ValueError("mail is not released for this profile")
        text = defer("mail_triage", lambda: _triage(service, days), cancellable=False)
        return {"text": text}

    async def mail_classes(arguments: dict[str, Any]) -> Any:
        return classifier.record(arguments)

    handlers: dict[str, LocalHandler] = {
        "mail_read": mail_read,
        "mail_triage": mail_triage,
        "mail_classes": mail_classes,
    }
    return handlers


async def _triage(service: MailTriageService, days: int | None) -> None:
    """The read of a ``mail_triage``. The service saves a failed pass instead of raising, so a
    failure is a new ``failed`` state (the timestamp moved) rather than an exception."""
    before = service.panel_data()["updated_at"]
    await service.refresh(days)
    after = service.panel_data()
    if after["status"] == "failed" and after["updated_at"] != before:
        raise ReadFailedError("mail triage failed")
