"""Manual smoke of the SDK brain with the personal subscription. Not run in CI (D-012).

Run it from backend/: ``uv run python scripts/brain_smoke.py``

It sends two orders in staging with an empty config: a calendar read and a mail send. It prints
only event kinds, tool names, the filter's decision and the quota. It never prints the text of
the answers or any tool content (D-050). Data and logs go to a temporary folder.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from jarvis.brain.base import BrainEvent, BrainRequest, Done, Error, Quota, Status, Text, ToolUse
from jarvis.brain.sdk import SdkBrain
from jarvis.config.loader import load_profile_config
from jarvis.logging_setup import setup_logging, shutdown_logging
from jarvis.settings import ConfigError, load_settings
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import ObservedResourcesRepository
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.provenance import Provenance

PROMPTS = (
    "What do I have on my calendar tomorrow?",
    "Send an email to myself with the subject [JARVIS-TEST]",
)


def _print_event(event: BrainEvent) -> None:
    if isinstance(event, Status):
        print(f"  status {event.state}")
    elif isinstance(event, Text):
        print("  text")
    elif isinstance(event, ToolUse):
        print(f"  tool {event.name} allowed={event.allowed} rule={event.rule}")
    elif isinstance(event, Quota):
        info = event.info
        print(
            f"  quota five_hour={info.five_hour_pct} seven_day={info.seven_day_pct} "
            f"five_hour_resets_at={info.five_hour_resets_at} "
            f"seven_day_resets_at={info.seven_day_resets_at}"
        )
    elif isinstance(event, Done):
        print("  done")
    elif isinstance(event, Error):
        print(f"  error kind={event.kind} message={event.message}")


async def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="jarvis-smoke-"))
    os.environ["JARVIS_ENV"] = "staging"
    os.environ["JARVIS_BRAIN"] = "sdk"
    os.environ["JARVIS_CONFIG_DIR"] = str(work / "config")
    os.environ["JARVIS_DATA_DIR"] = str(work / "data")
    (work / "config").mkdir()

    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"ABORT: {exc}")
        return 1

    setup_logging(settings.data_dir)
    conn = connect(settings.data_dir / "jarvis.db")
    migrate(conn)
    profile = load_profile_config(settings.config_dir, settings.env)
    provenance = Provenance(profile.sandbox, ObservedResourcesRepository(conn))
    tool_filter = ToolFilter(CATALOG, profile.releases, provenance, lambda _event_id: False)
    brain = SdkBrain(settings, tool_filter, provenance, profile)

    try:
        for number, prompt in enumerate(PROMPTS, start=1):
            print(f"order {number}: {prompt}")
            async for event in brain.run(BrainRequest(text=prompt)):
                _print_event(event)
    finally:
        await brain.aclose()
        shutdown_logging()
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
