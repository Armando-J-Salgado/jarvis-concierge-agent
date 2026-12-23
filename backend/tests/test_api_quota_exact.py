"""The quota of an exact batch reaches the bus (D-010): the bar and the cleanup's 90 % pause read
``bus.last_quota``, and a long batch must keep it current, as a chat order does."""

from pathlib import Path
from typing import cast

from support_actions import write_cassette
from support_api import make_settings

from jarvis.api.app import _build
from jarvis.brain.base import ExactBatchBrain
from jarvis.config.loader import load_profile_config
from jarvis.events.schema import utc_now
from jarvis.store.db import connect
from jarvis.store.migrations import migrate
from jarvis.tools.model import ToolCall
from jarvis.tools.names import GMAIL_LIST_LABELS


async def test_an_exact_batch_publishes_its_quota_as_the_bus_last_quota(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    write_cassette(
        settings.cassette_dir,
        "exact_quota.yaml",
        {
            "match": {"regex": "^exact batch$"},
            "steps": [
                {
                    "quota": {
                        "five_hour_pct": 92.0,
                        "seven_day_pct": 10.0,
                        "five_hour_resets_at": 1797221400,
                        "seven_day_resets_at": 1797642000,
                    }
                }
            ],
        },
    )
    conn = connect(tmp_path / "jarvis.sqlite3")
    migrate(conn)
    profile = load_profile_config(settings.config_dir / settings.env, settings.env)
    services, brain = _build(settings, conn, profile, None, utc_now, "token")
    assert services.bus.last_quota is None

    await cast(ExactBatchBrain, brain).run_exact((ToolCall(GMAIL_LIST_LABELS, {}),))

    last = services.bus.last_quota
    assert last is not None
    assert last.payload.five_hour_pct == 92.0
