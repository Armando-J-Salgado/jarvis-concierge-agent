"""Prepares the throwaway data folder of the e2e run (plan § 9, phase 2).

Writes a test configuration with fictitious ids (the sandbox shapes of the fixtures), the FakeBrain
cassettes that answer the Refresh and the sync batches and one chat order, and the store with the
bases and TO-DOs observed. Nothing here touches a connector or the real ``data/`` folder.

Usage (from ``backend/``):

    uv run python tests/seed_e2e.py <empty folder>

The folder must not exist yet or must be empty. ``tools/qa-analysis/run-e2e.ps1`` calls it and then
starts the server with the ``JARVIS_*`` variables it prints.
"""

import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from support_actions import write_cassette
from support_api import make_settings
from support_todos import (
    PROJECT_DB,
    PROJECT_DS,
    SOURCES_YAML,
    TODO_DB,
    TODO_DS,
    project_row,
    query_response,
    sources,
    todo_id,
    todo_row,
)

from jarvis.api.app import DB_FILE_NAME
from jarvis.config.schemas import NotionSources
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import ObservedResourcesRepository
from jarvis.todos.calls import projects_query, todos_query, update_call

# The real data folder of the repo (D-046): the e2e never writes there.
REPO_DATA = Path(__file__).resolve().parents[2] / "data"

EXACT_BATCH_MATCH = "exact batch"
CHAT_MATCH = "hola"
CHAT_REPLY = "Hola, te escucho."


def rows_for(today: date) -> list[dict[str, Any]]:
    """Four TO-DOs: one overdue, two today (one in progress), one tomorrow."""
    tomorrow = today + timedelta(days=1)
    yesterday = today - timedelta(days=1)
    project = project_row()["url"].rsplit("/", 1)[-1]
    return [
        todo_row(1, "Llamar al proveedor", "In progress"),
        todo_row(2, "Pagar la luz", "Pending", end=today.isoformat()),
        todo_row(3, "Revisar el contrato", "Pending", end=yesterday.isoformat()),
        todo_row(4, "Preparar el informe", "Pending", end=tomorrow.isoformat(), project=project),
    ]


def _step(call: Any, response: Any) -> dict[str, Any]:
    return {"tool": {"name": call.name, "input": dict(call.input), "response": response}}


def write_cassettes(directory: Path, today: date) -> None:
    """One exact batch turn answers the Refresh queries and the sync update of TO-DO 2."""
    cfg: NotionSources = sources()
    assert cfg.todos is not None and cfg.projects is not None
    finish = {
        "Status": "Finished",
        "date:End (actual):start": today.isoformat(),
        "date:End (actual):is_datetime": 0,
    }
    steps = [
        _step(todos_query(cfg.todos, None), query_response(rows_for(today))),
        _step(projects_query(cfg.projects, None), query_response([project_row()])),
        _step(update_call(todo_id(2), finish), {"page_id": todo_id(2)}),
    ]
    write_cassette(
        directory,
        "batch.yaml",
        {"match": EXACT_BATCH_MATCH, "profile": "staging", "steps": steps},
    )
    write_cassette(
        directory,
        "hola.yaml",
        {"match": CHAT_MATCH, "steps": [{"text": CHAT_REPLY}]},
    )


def seed(target: Path, today: date | None = None) -> Path:
    """Fills ``target`` (created if missing, never the real ``data/`` folder). Returns it."""
    resolved = target.resolve()
    if resolved == REPO_DATA.resolve() or (resolved.exists() and any(resolved.iterdir())):
        raise SystemExit("the e2e folder must be empty and must not be the real data folder")
    day = today or datetime.now().astimezone().date()
    settings = make_settings(resolved)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.config_dir / "staging" / "fuentes-notion.yaml").write_text(
        SOURCES_YAML, encoding="utf-8"
    )
    write_cassettes(settings.cassette_dir, day)
    conn = connect(settings.data_dir / DB_FILE_NAME)
    try:
        migrate(conn)
        observed = ObservedResourcesRepository(conn)
        resources = [TODO_DB, TODO_DS, PROJECT_DB, PROJECT_DS, *(todo_id(n) for n in range(1, 5))]
        for resource in resources:
            observed.add("notion", resource, "notion-fetch")
    finally:
        conn.close()
    return resolved


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: seed_e2e.py <empty folder>", file=sys.stderr)
        return 2
    seed(Path(argv[1]))
    print(f"e2e data folder ready: {Path(argv[1]).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
