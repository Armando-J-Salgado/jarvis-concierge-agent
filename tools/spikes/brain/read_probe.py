# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["claude-agent-sdk"]
# ///
"""S6 — Do Gmail and Notion respond (read-only), and which Notion workspace is connected?

A PreToolUse hook allows ONLY the read tools below and denies anything else.
The model is asked for counts and workspace names only (no email subjects or bodies).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from typing import Any

from _common import SPIKE_DIR, guard_environment, save, to_jsonable
from claude_agent_sdk import ClaudeAgentOptions, HookMatcher, query

READ_ONLY = {
    "ToolSearch",
    "mcp__claude_ai_Gmail__search_threads",
    "mcp__claude_ai_Notion__notion-get-self",
    "mcp__claude_ai_Notion__notion-get-teams",
}
PROMPT = (
    "Haz estas tres consultas de solo lectura y responde en 3 líneas, sin asuntos ni contenido de "
    "correos:\n"
    "1. Gmail: busca hilos no leídos en la bandeja de entrada (máximo 1 resultado). Responde "
    "'gmail: ok' si la herramienta respondió.\n"
    "2. Notion: ¿cuál es el nombre del workspace conectado y el tipo de usuario?\n"
    "3. Notion: ¿cuántos teamspaces hay y cómo se llaman?"
)
PLUGIN = [{"type": "local", "path": str(SPIKE_DIR / "runtime_plugin")}]


async def prompt_stream() -> AsyncIterator[dict[str, Any]]:
    yield {"type": "user", "message": {"role": "user", "content": PROMPT}}


async def main() -> None:
    env = guard_environment()
    seen: list[str] = []

    async def gate(input_data: dict[str, Any], _id: str | None, _ctx: Any) -> dict[str, Any]:
        name = str(input_data.get("tool_name"))
        seen.append(name)
        decision = "allow" if name in READ_ONLY else "deny"
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": decision,
                "permissionDecisionReason": f"read_probe gate: {decision}",
            }
        }

    options = ClaudeAgentOptions(
        cwd=str(SPIKE_DIR / "runtime_probe"),
        env=env,
        model="haiku",
        max_turns=8,
        setting_sources=[],
        plugins=PLUGIN,
        hooks={"PreToolUse": [HookMatcher(matcher=None, hooks=[gate])]},
    )
    msgs = [to_jsonable(m) async for m in query(prompt=prompt_stream(), options=options)]
    save("read_probe.json", msgs)
    result = next((m for m in msgs if m.get("__type__") == "ResultMessage"), {})
    print("tools requested:", seen)
    print("answer:\n", (result.get("result") or "").strip())


if __name__ == "__main__":
    asyncio.run(main())
