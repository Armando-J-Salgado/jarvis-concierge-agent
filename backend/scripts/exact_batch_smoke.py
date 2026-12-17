"""Manual smoke of the exact batch on the staging sandbox, with Haiku. Not run in CI (D-012).

Run it from backend/: ``uv run python scripts/exact_batch_smoke.py`` (add ``--dry-run`` to only
print the plan, without starting the brain or touching any connector).

The batch reads ``config/staging``: a ``notion-fetch`` of the TO-DOs base and of the Projects base,
a rows query of each data source (TO-DOs with the status filter, ``limit 100``), and the local
``mcp__jarvis__todos_list`` stub. It prints only tool names, the filter's decision for each call
(``allowed`` and ``rule``), whether each call ran, and how many rows each query returned. It never
prints input values or content (D-050). Data and logs go to a temporary folder.
"""

import asyncio
import os
import sys
import tempfile
from pathlib import Path

from jarvis.brain.base import ExactResult
from jarvis.brain.sdk import SdkBrain
from jarvis.config.loader import load_profile_config
from jarvis.config.schemas import NotionSources, Releases
from jarvis.logging_setup import setup_logging, shutdown_logging
from jarvis.settings import ConfigError, load_settings
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import ObservedResourcesRepository
from jarvis.tools.catalog import CATALOG
from jarvis.tools.filter import ToolFilter
from jarvis.tools.model import Decision, FilterContext, ToolCall
from jarvis.tools.names import NOTION_FETCH, NOTION_QUERY_DATA_SOURCES, TODOS_LIST
from jarvis.tools.provenance import Provenance
from jarvis.tools.responses import notion_query_rows

# backend/scripts/exact_batch_smoke.py -> repository root / config
CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
TIMEOUT_SECONDS = 120.0
# Rows-mode filter in the connector's own shape (not the Notion REST API shape).
STATUS_FILTER = {
    "type": "group",
    "operator": "and",
    "filters": [
        {
            "type": "property",
            "property": "Status",
            "propertyType": "status",
            "operator": "status_is_not",
            "value": {"type": "is_group", "value": "complete"},
        }
    ],
}


def build_batch(sources: NotionSources) -> list[ToolCall]:
    """The exact batch of the smoke. Raises ``ValueError`` if the sources are not configured."""
    if sources.todos is None or sources.projects is None:
        raise ValueError("fuentes-notion.yaml needs the todos and projects sections")
    todos, projects = sources.todos, sources.projects
    return [
        ToolCall(NOTION_FETCH, {"id": todos.database_id}),
        ToolCall(NOTION_FETCH, {"id": projects.database_id}),
        ToolCall(
            NOTION_QUERY_DATA_SOURCES,
            {
                "data": {
                    "mode": "rows",
                    "data_source_url": f"collection://{todos.data_source_id}",
                    "filter": STATUS_FILTER,
                    "limit": 100,
                }
            },
        ),
        ToolCall(
            NOTION_QUERY_DATA_SOURCES,
            {
                "data": {
                    "mode": "rows",
                    "data_source_url": f"collection://{projects.data_source_id}",
                    "limit": 100,
                }
            },
        ),
        ToolCall(TODOS_LIST, {}),
    ]


class RecordingFilter(ToolFilter):
    """The real filter, which also keeps each verdict (tool name, decision) for the report."""

    def __init__(
        self, releases: Releases, provenance: Provenance, verdicts: list[tuple[str, Decision]]
    ) -> None:
        super().__init__(
            catalog=CATALOG,
            releases=releases,
            provenance=provenance,
            jarvis_created_events=lambda _event_id: False,
        )
        self._verdicts = verdicts

    def decide(self, call: ToolCall, context: FilterContext) -> Decision:
        decision = super().decide(call, context)
        self._verdicts.append((call.name, decision))
        return decision


def _print_plan(calls: list[ToolCall]) -> None:
    for number, call in enumerate(calls, start=1):
        print(f"  {number}. {call.name} input_keys={sorted(call.input)}")


def _print_report(verdicts: list[tuple[str, Decision]], results: list[ExactResult]) -> None:
    print("decisions:")
    for name, decision in verdicts:
        print(f"  {name} allowed={decision.allow} rule={decision.rule}")
    print("results:")
    for result in results:
        rows = ""
        if result.call.name == NOTION_QUERY_DATA_SOURCES:
            read = notion_query_rows(result.response) if result.status == "executed" else None
            rows = f" rows={'unreadable' if read is None else len(read)}"
        print(f"  {result.call.name} {result.status}{rows}")


async def run_smoke(calls: list[ToolCall]) -> int:
    work = Path(tempfile.mkdtemp(prefix="jarvis-smoke-"))
    os.environ["JARVIS_ENV"] = "staging"
    os.environ["JARVIS_BRAIN"] = "sdk"
    os.environ["JARVIS_CONFIG_DIR"] = str(CONFIG_DIR)
    os.environ["JARVIS_DATA_DIR"] = str(work / "data")

    try:
        settings = load_settings()
    except ConfigError as exc:
        print(f"ABORT: {exc}")
        return 1

    setup_logging(settings.data_dir)
    conn = connect(settings.data_dir / "jarvis.db")
    migrate(conn)
    profile = load_profile_config(settings.config_dir / settings.env, settings.env)
    provenance = Provenance(profile.sandbox, ObservedResourcesRepository(conn))
    verdicts: list[tuple[str, Decision]] = []
    tool_filter = RecordingFilter(profile.releases, provenance, verdicts)
    brain = SdkBrain(settings, tool_filter, provenance, profile)
    try:
        results = await brain.run_exact(calls, timeout=TIMEOUT_SECONDS)
        _print_report(verdicts, results)
        observed = conn.execute("SELECT COUNT(*) FROM observed_resources").fetchone()[0]
        print(f"observed resources in the store: {observed}")
    except Exception as exc:
        print(f"ERROR: the exact batch failed ({type(exc).__name__}); no content is shown")
        return 1
    finally:
        await brain.aclose()
        shutdown_logging()
        conn.close()
    return 0


def main(argv: list[str]) -> int:
    try:
        profile = load_profile_config(CONFIG_DIR / "staging", "staging")
        calls = build_batch(profile.notion_sources)
    except (ConfigError, ValueError) as exc:
        print(f"ABORT: {exc}")
        return 1
    print(f"batch of {len(calls)} calls (Haiku, staging):")
    _print_plan(calls)
    if "--dry-run" in argv:
        return 0
    return asyncio.run(run_smoke(calls))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
