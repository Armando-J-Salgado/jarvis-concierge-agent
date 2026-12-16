"""Helpers for the API tests: settings in ``tmp_path``, FakeBrain cassettes and a gated brain.

A plain module (not conftest) so that tests can import these helpers directly. Nothing here
touches a connector, the Agent SDK or the real ``data/`` folder.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from pathlib import Path

from support_actions import chat_cassette, exact_cassette, write_cassette

from jarvis.brain.base import BrainEvent, BrainRequest, Status, Text
from jarvis.settings import Settings
from jarvis.tools.names import CALENDAR_CREATE_EVENT

BASE_URL = "http://127.0.0.1:8765"
AUTH_HEADER = "X-Jarvis-Token"
CREATE_MATCH = "crea un evento de prueba"
CREATE_INPUT = {"calendarId": "sandbox-cal", "summary": "Prueba"}
SANDBOX_CALENDAR = "sandbox-cal"


def make_settings(tmp_path: Path, *, queue_max: int = 20) -> Settings:
    """Staging settings with a sandbox calendar and the cassettes the tests use."""
    config = tmp_path / "config"
    (config / "staging").mkdir(parents=True)
    (config / "staging" / "sandbox.yaml").write_text(
        f'calendar_id: "{SANDBOX_CALENDAR}"\n', encoding="utf-8"
    )
    cassettes = tmp_path / "cassettes"
    write_cassette(cassettes, "hola.yaml", {"match": "hola", "steps": [{"text": "Hola"}]})
    write_cassette(
        cassettes,
        "cuota.yaml",
        {
            "match": "cuota",
            "steps": [
                {
                    "quota": {
                        "five_hour_pct": 16.0,
                        "seven_day_pct": 4.0,
                        "five_hour_resets_at": 1797221400,
                        "seven_day_resets_at": 1797642000,
                    }
                }
            ],
        },
    )
    chat_cassette(
        cassettes,
        "crea.yaml",
        CREATE_MATCH,
        CALENDAR_CREATE_EVENT,
        CREATE_INPUT,
        {"id": "evt_1"},
    )
    exact_cassette(cassettes, response={"id": "evt_1"})
    return Settings(
        env="staging",
        brain="fake",
        data_dir=tmp_path / "data",
        config_dir=config,
        cassette_dir=cassettes,
        queue_max=queue_max,
    )


@dataclass
class GatedBrain:
    """Announces it started, then holds the order until the test opens ``gate``."""

    gate: asyncio.Event = field(default_factory=asyncio.Event)
    texts: list[str] = field(default_factory=list)

    async def run(self, request: BrainRequest) -> AsyncIterator[BrainEvent]:
        self.texts.append(request.text)
        yield Status(state="thinking")
        await self.gate.wait()
        yield Text(delta=request.text)

    async def reset_session(self) -> None:
        """Nothing to reset."""

    async def aclose(self) -> None:
        """Nothing to close."""
