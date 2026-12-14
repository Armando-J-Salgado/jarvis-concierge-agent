# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["claude-agent-sdk"]
# ///
"""S1/S5/S6 (functional) — Can the brain actually call a claude.ai connector tool (read-only)
under each isolation configuration?

A can_use_tool callback allows ONLY Google Calendar list_events and denies everything else.
Only the tool names used and the final short answer are printed (no event details).
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from typing import Any

from _common import SPIKE_DIR, guard_environment, save, to_jsonable
from claude_agent_sdk import (
    ClaudeAgentOptions,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
    query,
)

PROMPT = (
    "Usa la herramienta de Google Calendar para listar mis eventos de hoy y responde SOLO con "
    "el número de eventos. Si no tienes una herramienta de Google Calendar, responde NO_TOOL."
)
USER_PLUGINS = [
    "superpowers", "Notion", "productivity", "product-management", "pdf-viewer", "marketing",
    "engineering", "claude-security", "code-review", "pr-review-toolkit", "skill-creator", "playwright",
]
DISABLE_PLUGINS = json.dumps({"enabledPlugins": {f"{p}@synced": False for p in USER_PLUGINS}})
PLUGIN = [{"type": "local", "path": str(SPIKE_DIR / "runtime_plugin")}]

CONFIGS: dict[str, dict[str, Any]] = {
    "project": {"setting_sources": ["project"]},
    "user": {"setting_sources": ["user"], "plugins": PLUGIN},
    "user_no_plugins": {"setting_sources": ["user"], "plugins": PLUGIN, "settings": DISABLE_PLUGINS},
    "none": {"setting_sources": [], "plugins": PLUGIN},
}


async def prompt_stream() -> AsyncIterator[dict[str, Any]]:
    # can_use_tool requires streaming input mode.
    yield {"type": "user", "message": {"role": "user", "content": PROMPT}}


async def run(label: str, extra: dict[str, Any], env: dict[str, str]) -> None:
    decisions: list[str] = []

    async def can_use_tool(
        name: str, _input: dict[str, Any], _ctx: ToolPermissionContext
    ) -> PermissionResultAllow | PermissionResultDeny:
        if name.endswith("Google_Calendar__list_events"):
            decisions.append(f"allow {name}")
            return PermissionResultAllow()
        decisions.append(f"deny {name}")
        return PermissionResultDeny(message="Not allowed in this probe.")

    options = ClaudeAgentOptions(
        cwd=str(SPIKE_DIR / "runtime_probe"),
        env=env,
        model="haiku",
        max_turns=4,
        can_use_tool=can_use_tool,
        **extra,
    )
    msgs = [to_jsonable(m) async for m in query(prompt=prompt_stream(), options=options)]
    save(f"connector_probe_{label}.json", msgs)
    used = [
        b.get("name")
        for m in msgs
        if m.get("__type__") == "AssistantMessage"
        for b in m.get("content", [])
        if isinstance(b, dict) and b.get("__type__") == "ToolUseBlock"
    ]
    result = next((m for m in msgs if m.get("__type__") == "ResultMessage"), {})
    answer = (result.get("result") or "").strip().replace("\n", " ")[:80]
    print(f"[{label}] tools used={used} decisions={decisions} answer={answer!r}")


async def main() -> None:
    env = guard_environment()
    labels = sys.argv[1:] or list(CONFIGS)
    for label in labels:
        await run(label, CONFIGS[label], env)


if __name__ == "__main__":
    asyncio.run(main())
