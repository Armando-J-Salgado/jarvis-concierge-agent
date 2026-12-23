"""The handlers of the mail local tools (plan phase 4, § 5 step 7). The brain calls them for
``mcp__jarvis__mail_read``, ``mcp__jarvis__mail_triage`` and ``mcp__jarvis__mail_classes``.

``mail_read`` answers from the state of the last pass and never reads Gmail. ``mail_triage`` only
schedules a pass: it runs after the order in progress (D-048, D-057). ``mail_classes`` takes the
classes of the classification batch (D-080). A bad argument raises; the brain turns that into an
error result for the model.
"""

from collections.abc import Awaitable, Callable
from typing import Any

from jarvis.brain.local_tools import LocalHandler
from jarvis.mail.classify import BatchClassifier
from jarvis.mail.service import MailTriageService, summary_text

MAX_DAYS = 60


def mail_handlers(
    service: MailTriageService,
    classifier: BatchClassifier,
    schedule: Callable[[Callable[[], Awaitable[object]]], None],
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
        schedule(lambda: service.refresh(days))
        return {"text": "mail triage scheduled"}

    async def mail_classes(arguments: dict[str, Any]) -> Any:
        return classifier.record(arguments)

    handlers: dict[str, LocalHandler] = {
        "mail_read": mail_read,
        "mail_triage": mail_triage,
        "mail_classes": mail_classes,
    }
    return handlers
