"""Prepares the throwaway data folder of the e2e run (plan § 9, phase 2).

Writes a test configuration with fictitious ids (the sandbox shapes of the fixtures), the FakeBrain
cassettes that answer the Refresh and the sync batches, the Dates and News refreshes (plan phase 3,
§ 7) and the chat orders, and the store with the bases and TO-DOs observed. Nothing here touches a
connector or the real ``data/`` folder.

Usage (from ``backend/``):

    uv run python tests/seed_e2e.py <empty folder>

The folder must not exist yet or must be empty. ``tools/qa-analysis/run-e2e.ps1`` calls it and then
starts the server with the ``JARVIS_*`` variables it prints.
"""

import copy
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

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
from jarvis.settings import Settings
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.store.repositories import ObservedResourcesRepository
from jarvis.todos.calls import projects_query, todos_query, update_call
from jarvis.tools.names import (
    CALENDAR_CREATE_EVENT,
    CALENDAR_DELETE_EVENT,
    CALENDAR_LIST_CALENDARS,
    CALENDAR_LIST_EVENTS,
    WEB_SEARCH,
)

# The real data folder of the repo (D-046): the e2e never writes there.
REPO_DATA = Path(__file__).resolve().parents[2] / "data"

EXACT_BATCH_MATCH = "exact batch"
NEWS_BATCH_MATCH = "news batch"
CHAT_MATCH = "hola"
CHAT_REPLY = "Hola, te escucho."

# Dates and News (phase 3, § 7). The calendars and the topics are fictitious.
ZONE = "America/El_Salvador"
PRINCIPAL_ID = "principal@example.com"
HOLIDAYS_ID = "es.sv#holiday@group.v.calendar.google.com"
JARVIS_CAL_ID = "jarvis-test@group.calendar.google.com"
CREATE_ORDER = "schedule a meeting tomorrow at 10 with Meet"
CREATED_TITLE = "Reunion con Meet"
CREATED_ID = "evt_created_placeholder"
SEEDED_MEET = "https://meet.google.com/aaa-bbbb-ccc"
NEWS_TOPICS_YAML = """\
topics:
  - name: "Tennis"
    query: "tennis Grand Slam"
    max_headlines: 3
  - name: "Technology"
    sites:
      - "example.com"
"""
CALENDAR_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "calendar"
NEWS_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "news"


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


def _tool_step(name: str, tool_input: dict[str, Any], response: Any) -> dict[str, Any]:
    return {"tool": {"name": name, "input": tool_input, "response": response}}


def _timed(day: date, hour: int, minutes: int = 30) -> tuple[str, str]:
    """Start and end in the zone of the principal calendar (El Salvador, UTC-6, no DST)."""
    start = f"{day.isoformat()}T{hour:02d}:00:00-06:00"
    end = f"{day.isoformat()}T{hour:02d}:{minutes:02d}:00-06:00"
    return start, end


def _seeded_events(day: date) -> dict[str, list[dict[str, Any]]]:
    """Events of tomorrow per calendar, in the shape of list_events (fixtures/calendar)."""
    start, end = _timed(day, 10)
    next_day = (day + timedelta(days=1)).isoformat()
    timed_start, timed_end = _timed(day, 14)
    return {
        PRINCIPAL_ID: [
            {
                "id": "evt_e2e_review",
                "summary": "Revision de presupuesto",
                "status": "confirmed",
                "start": {"dateTime": start},
                "end": {"dateTime": end},
                "conferenceData": {
                    "solutionName": "Google Meet",
                    "videoEntryPoint": {"uri": SEEDED_MEET},
                },
                "conferenceUrl": SEEDED_MEET,
                "htmlLink": "https://calendar.google.com/calendar/event?eid=placeholder-review",
            },
            {
                "id": "evt_e2e_holiday",
                "summary": "Dia libre placeholder",
                "status": "confirmed",
                "start": {"date": day.isoformat()},
                "end": {"date": next_day},
            },
        ],
        HOLIDAYS_ID: [],
        JARVIS_CAL_ID: [
            {
                "id": "evt_e2e_block",
                "summary": "Bloque de prueba",
                "status": "confirmed",
                "start": {"dateTime": timed_start},
                "end": {"dateTime": timed_end},
            },
        ],
    }


def _created(day: date) -> dict[str, Any]:
    """The event the create answers: tomorrow 10:00 in El Salvador (16:00 UTC), with Meet."""
    created: dict[str, Any] = json.loads(
        (CALENDAR_FIXTURES / "create_event.json").read_text(encoding="utf-8")
    )
    created = copy.deepcopy(created)
    created["summary"] = CREATED_TITLE
    created["start"] = {"dateTime": f"{day.isoformat()}T16:00:00Z", "timeZone": ZONE}
    created["end"] = {"dateTime": f"{day.isoformat()}T16:30:00Z", "timeZone": ZONE}
    return created


def _dates_steps(day: date) -> list[dict[str, Any]]:
    """The Dates refresh runs as two exact batches (the calendars, then the events of each
    calendar). Every exact batch has the text "exact batch", so these steps live in the same
    cassette as the TO-DOs ones; ExactBudget.choose matches each step to a call by tool name."""
    calendars = {
        "calendars": [
            {"id": PRINCIPAL_ID, "summary": PRINCIPAL_ID, "timeZone": ZONE},
            {"id": HOLIDAYS_ID, "summary": "Festivos en El Salvador", "timeZone": ZONE},
            {"id": JARVIS_CAL_ID, "summary": "Jarvis Test", "timeZone": ZONE},
        ]
    }
    events = _seeded_events(day + timedelta(days=1))
    steps: list[dict[str, Any]] = [_tool_step(CALENDAR_LIST_CALENDARS, {}, calendars)]
    for calendar_id, items in events.items():
        steps.append(
            _tool_step(
                CALENDAR_LIST_EVENTS,
                {"calendarId": calendar_id},
                {"events": items},
            )
        )
    return steps


def write_chat_and_news(directory: Path, config_dir: Path, day: date) -> None:
    """The chat order that creates the Meet event, and the News refresh (its own context, the
    text "news batch", one WebSearch per topic in the order of the file)."""
    # "Tomorrow" of the order, in the zone of the principal calendar.
    tomorrow = day + timedelta(days=1)
    created = _created(tomorrow)
    start, end = _timed(tomorrow, 10)
    write_cassette(
        directory,
        "meeting.yaml",
        {
            "match": CREATE_ORDER,
            "profile": "staging",
            "steps": [
                _tool_step(
                    CALENDAR_CREATE_EVENT,
                    {
                        "calendarId": JARVIS_CAL_ID,
                        "summary": CREATED_TITLE,
                        "startTime": start,
                        "endTime": end,
                    },
                    created,
                ),
                {"text": "Creado."},
            ],
        },
    )
    write_cassette(
        directory,
        "news.yaml",
        {
            "match": NEWS_BATCH_MATCH,
            "steps": [
                _tool_step(
                    WEB_SEARCH,
                    {"query": "tennis Grand Slam"},
                    _news_fixture("web_search_tennis.json"),
                ),
                _tool_step(WEB_SEARCH, {"query": "technology latest news"}, _technology_result()),
            ],
        },
    )
    (config_dir / "staging" / "intereses-noticias.yaml").write_text(
        NEWS_TOPICS_YAML, encoding="utf-8"
    )


def _news_fixture(name: str) -> Any:
    return json.loads((NEWS_FIXTURES / name).read_text(encoding="utf-8"))


def _technology_result() -> dict[str, Any]:
    return {
        "query": "technology latest news",
        "results": [
            {
                "tool_use_id": "srvtoolu_placeholder_2",
                "content": [
                    {"title": "Placeholder tech headline", "url": "https://example.com/tech/one"},
                ],
            },
            "Placeholder generated summary. It is never shown.",
        ],
    }


def write_cassettes(directory: Path, today: date, config_dir: Path) -> None:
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
        *_dates_steps(today),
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
    write_chat_and_news(directory, config_dir, today)
    # The undo of the created event runs in its own exact request (not the "exact batch" text), so
    # it takes the fallback: the delete answers as cancelled (plan § 7, step 5).
    write_cassette(
        directory,
        "exact.yaml",
        {
            "profile": "staging",
            "responses": {CALENDAR_DELETE_EVENT: {"id": CREATED_ID, "status": "cancelled"}},
        },
    )


def seed(target: Path, today: date | None = None) -> Settings:
    """Fills ``target`` (created if missing, never the real ``data/`` folder). Returns the settings
    that point at it, for a test that starts the server on it."""
    resolved = target.resolve()
    if resolved == REPO_DATA.resolve() or (resolved.exists() and any(resolved.iterdir())):
        raise SystemExit("the e2e folder must be empty and must not be the real data folder")
    # "Tomorrow" is the day of the principal calendar's zone (D-067), not the PC's.
    day = today or datetime.now(ZoneInfo(ZONE)).date()
    settings = make_settings(resolved)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    (settings.config_dir / "staging" / "fuentes-notion.yaml").write_text(
        SOURCES_YAML, encoding="utf-8"
    )
    (settings.config_dir / "staging" / "sandbox.yaml").write_text(
        f'calendar_id: "{JARVIS_CAL_ID}"\n', encoding="utf-8"
    )
    write_cassettes(settings.cassette_dir, day, settings.config_dir)
    conn = connect(settings.data_dir / DB_FILE_NAME)
    try:
        migrate(conn)
        observed = ObservedResourcesRepository(conn)
        resources = [TODO_DB, TODO_DS, PROJECT_DB, PROJECT_DS, *(todo_id(n) for n in range(1, 5))]
        for resource in resources:
            observed.add("notion", resource, "notion-fetch")
    finally:
        conn.close()
    return settings


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: seed_e2e.py <empty folder>", file=sys.stderr)
        return 2
    seed(Path(argv[1]))
    print(f"e2e data folder ready: {Path(argv[1]).resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
