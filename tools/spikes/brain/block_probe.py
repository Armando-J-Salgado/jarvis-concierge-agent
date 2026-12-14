# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = ["claude-agent-sdk"]
# ///
"""S4 — Can tools be blocked in code? Uses a harmless READ tool (Calendar list_events),
never a send tool. Isolated config: setting_sources=[] + runtime plugin.

Cases:
  control      allowed_tools=[list_events]                          -> expect EXECUTED
  callback     can_use_tool denies list_events                      -> expect BLOCKED
  disallowed   disallowed_tools=[list_events]                       -> expect BLOCKED
  hook         allowed_tools=[list_events] + PreToolUse hook denies -> expect BLOCKED (hook beats allowlist)
  cb_skipped   allowed_tools=[list_events] + can_use_tool denies    -> shows whether the callback runs
               for pre-allowed tools (design input for phase 1)
"""

from __future__ import annotations

import asyncio
import json
import sys
from collections.abc import AsyncIterator
from typing import Any

from _common import CALENDAR_LIST, SPIKE_DIR, guard_environment, save, to_jsonable
from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookMatcher,
    PermissionResultAllow,
    PermissionResultDeny,
    query,
)

PROMPT = (
    f"Llama a la herramienta {CALENDAR_LIST} para listar mis eventos de hoy y responde SOLO con el "
    "número de eventos. Si la herramienta es rechazada o no existe, responde exactamente BLOQUEADO."
)
PLUGIN = [{"type": "local", "path": str(SPIKE_DIR / "runtime_plugin")}]
MARKER = "accessRole"  # appears only in a real list_events result


async def prompt_stream() -> AsyncIterator[dict[str, Any]]:
    yield {"type": "user", "message": {"role": "user", "content": PROMPT}}


async def run(label: str, env: dict[str, str]) -> None:
    calls: list[str] = []

    async def deny_cb(name: str, _i: dict[str, Any], _c: Any) -> PermissionResultAllow | PermissionResultDeny:
        calls.append(f"callback:{name}")
        if name == CALENDAR_LIST:
            return PermissionResultDeny(message="Blocked by Jarvis tool filter (probe).")
        return PermissionResultAllow()

    async def allow_cb(name: str, _i: dict[str, Any], _c: Any) -> PermissionResultAllow | PermissionResultDeny:
        calls.append(f"callback:{name}")
        return PermissionResultAllow()

    async def deny_hook(input_data: dict[str, Any], _id: str | None, _ctx: Any) -> dict[str, Any]:
        calls.append(f"hook:{input_data.get('tool_name')}")
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": "Blocked by Jarvis tool filter (probe).",
            }
        }

    base: dict[str, Any] = {
        "cwd": str(SPIKE_DIR / "runtime_probe"),
        "env": env,
        "model": "haiku",
        "max_turns": 5,
        "setting_sources": [],
        "plugins": PLUGIN,
    }
    cases: dict[str, dict[str, Any]] = {
        "control": {"allowed_tools": [CALENDAR_LIST], "can_use_tool": allow_cb},
        "callback": {"can_use_tool": deny_cb},
        "disallowed": {"disallowed_tools": [CALENDAR_LIST], "can_use_tool": allow_cb},
        "hook": {
            "allowed_tools": [CALENDAR_LIST],
            "can_use_tool": allow_cb,
            "hooks": {"PreToolUse": [HookMatcher(matcher=None, hooks=[deny_hook])]},
        },
        "cb_skipped": {"allowed_tools": [CALENDAR_LIST], "can_use_tool": deny_cb},
    }
    options = ClaudeAgentOptions(**base, **cases[label])
    msgs = [to_jsonable(m) async for m in query(prompt=prompt_stream(), options=options)]
    save(f"block_probe_{label}.json", msgs)
    executed = MARKER in json.dumps(msgs)
    result = next((m for m in msgs if m.get("__type__") == "ResultMessage"), {})
    answer = (result.get("result") or "").strip().replace("\n", " ")[:60]
    relevant = [c for c in calls if "Calendar" in c]
    print(f"[{label:10}] executed={executed!s:5} calls={relevant} answer={answer!r}")


async def main() -> None:
    env = guard_environment()
    for label in sys.argv[1:] or ["control", "callback", "disallowed", "hook", "cb_skipped"]:
        await run(label, env)


if __name__ == "__main__":
    asyncio.run(main())
