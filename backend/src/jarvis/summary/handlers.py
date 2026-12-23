"""The handler of the ``summary_run`` local tool (phase 5, D-048, D-057). The brain calls it for
``mcp__jarvis__summary_run`` when the user asks for the daily summary.

It only takes the summary slot and schedules the run after the order in progress, so the order
answers at once and the summary's text reaches the subtitle when it is done. A second request
while one runs is answered, not queued (D-097).
"""

from collections.abc import Awaitable, Callable
from typing import Any

from jarvis.brain.local_tools import LocalHandler
from jarvis.summary.service import SummaryService


def summary_handlers(
    service: SummaryService,
    schedule: Callable[[Callable[[], Awaitable[object]]], None],
) -> dict[str, LocalHandler]:
    async def summary_run(_arguments: dict[str, Any]) -> Any:
        if not service.claim():
            return {"text": "a daily summary is already running"}
        try:
            schedule(service.run_claimed)
        except Exception:
            service.release()
            raise
        return {"text": "daily summary scheduled"}

    handlers: dict[str, LocalHandler] = {"summary_run": summary_run}
    return handlers
