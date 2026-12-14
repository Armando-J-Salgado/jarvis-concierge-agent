# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["claude-agent-sdk"]
# ///
"""S1, S3, S5, S7 — Does the Agent SDK use the subscription, see the claude.ai connectors,
expose quota data, and which skills/agents/plugins load from an isolated cwd?

Runs two sessions (setting_sources=["project"] and ["user", "project"]) with a no-tool prompt.
Raw messages go to tools/spikes/results/ (git-ignored). Only a summary is printed.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import Any

from _common import (
    RATE_NEEDLES,
    RUNTIME_DIR,
    find_keys,
    guard_environment,
    save,
    to_jsonable,
    tool_prefix_counts,
)
from claude_agent_sdk import ClaudeAgentOptions, query

PROMPT = "Responde solo: OK. No uses ninguna herramienta."


async def run(sources: list[str], env: dict[str, str], cwd: Path) -> dict[str, Any]:
    options = ClaudeAgentOptions(
        cwd=str(cwd),
        setting_sources=sources,  # type: ignore[arg-type]
        env=env,
        model="haiku",
        max_turns=1,
        allowed_tools=["Skill"],
    )
    messages: list[Any] = []
    async for msg in query(prompt=PROMPT, options=options):
        messages.append(to_jsonable(msg))
    return {"sources": sources, "messages": messages}


def summarize(run_data: dict[str, Any]) -> None:
    msgs = run_data["messages"]
    init = next(
        (m for m in msgs if m.get("__type__") == "SystemMessage" and m.get("subtype") == "init"),
        None,
    )
    print(f"\n=== setting_sources={run_data['sources']} ===")
    print("message types:", [m.get("__type__") for m in msgs])
    if not init:
        print("NO init message found")
        return
    data = init.get("data", {})
    tools = data.get("tools", [])
    print("model:", data.get("model"))
    print("apiKeySource:", data.get("apiKeySource"))
    print("tools by prefix:", tool_prefix_counts(tools))
    print("mcp_servers:", [(s.get("name"), s.get("status")) for s in data.get("mcp_servers", [])])
    for key in ("skills", "agents", "plugins", "slash_commands"):
        val = data.get(key)
        if isinstance(val, list):
            print(f"{key} ({len(val)}):", val[:40])
    connector_tools = sorted(t for t in tools if t.startswith("mcp__claude_ai_"))
    print("connector tools:")
    for t in connector_tools:
        print("  ", t)
    result = next((m for m in msgs if m.get("__type__") == "ResultMessage"), {})
    print("result:", {k: result.get(k) for k in ("is_error", "total_cost_usd", "num_turns")})
    print("usage:", result.get("usage"))
    hits = find_keys(msgs, RATE_NEEDLES)
    print(f"rate/usage-like keys ({len(hits)}):")
    for h in hits[:30]:
        print("  ", h)


async def main() -> None:
    env = guard_environment()
    # Optional: --cwd <dir> --only-project to test a runtime dir outside the repo.
    cwd = Path(sys.argv[sys.argv.index("--cwd") + 1]) if "--cwd" in sys.argv else RUNTIME_DIR
    variants = (["project"],) if "--only-project" in sys.argv else (["project"], ["user", "project"])
    for sources in variants:
        data = await run(sources, env, cwd)
        tag = "outside" if "--cwd" in sys.argv else "inside"
        name = f"sdk_probe_{tag}_" + "_".join(sources) + ".json"
        print("saved:", save(name, data))
        summarize(data)


if __name__ == "__main__":
    asyncio.run(main())
