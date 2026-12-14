# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["claude-agent-sdk"]
# ///
"""S5 (variant) — Runtime inside the repo, no setting sources, runtime skills as a local plugin.

Checks: dev agents/skills absent, runtime skill present, claude.ai connectors present.
"""

from __future__ import annotations

import asyncio
from typing import Any

from _common import SPIKE_DIR, guard_environment, save, to_jsonable
from claude_agent_sdk import ClaudeAgentOptions, query

PROMPT = "Responde solo: OK. No uses ninguna herramienta."


async def main() -> None:
    env = guard_environment()
    options = ClaudeAgentOptions(
        cwd=str(SPIKE_DIR / "runtime_probe"),
        setting_sources=[],
        plugins=[{"type": "local", "path": str(SPIKE_DIR / "runtime_plugin")}],
        env=env,
        model="haiku",
        max_turns=1,
    )
    msgs: list[Any] = [to_jsonable(m) async for m in query(prompt=PROMPT, options=options)]
    print("saved:", save("isolation_probe.json", msgs))
    init = next(m for m in msgs if m.get("subtype") == "init")
    data = init["data"]
    print("apiKeySource:", data.get("apiKeySource"))
    print("mcp_servers:", [(s.get("name"), s.get("status")) for s in data.get("mcp_servers", [])])
    print("skills:", data.get("skills"))
    print("agents:", data.get("agents"))
    print("plugins:", [p.get("name") for p in data.get("plugins", [])])
    print("memory/claude.md keys:", [k for k in data if "memory" in k.lower() or "claude" in k.lower()])


if __name__ == "__main__":
    asyncio.run(main())
