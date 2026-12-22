"""Capture probe for WebSearch inside the Claude Agent SDK (phase 3, throwaway).

Runs one fixed, harmless WebSearch query with Haiku (two variants: with and without
`allowed_domains`, or only the first one with --single). Only WebSearch is allowed: a
PreToolUse gate denies every other tool. Saves, under tools/spikes/results/ (not committed):

- websearch_raw.json: what the PostToolUse hook received (tool_input, tool_response), verbatim.
- websearch_stream_raw.json: the raw message stream (server blocks, if the hook does not fire).
- websearch_shape.json: type skeleton of both (keys and types, never content values).

Prints only file paths, the tool_response type, top-level keys and counts. It never prints
titles, URLs, web text or the model answer. The web content is untrusted data.

Run from backend/ (uses the SDK version of the backend):
    uv run python ../tools/spikes/brain/websearch_probe.py [--single]
Exit code 0 when WebSearch was called and a result was captured; 1 otherwise.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from collections.abc import AsyncIterator
from typing import Any

from _common import RESULTS_DIR, RUNTIME_DIR, guard_environment, save, to_jsonable
from claude_agent_sdk import ClaudeAgentOptions, HookMatcher, query

TOOL = "WebSearch"
SERVER_TOOL = "web_search"
QUERY = "Carlos Alcaraz latest news"
DOMAIN = "espn.com"
VARIANTS: dict[str, str] = {
    "with_allowed_domains": (
        f"Si {TOOL} no está cargada, cárgala con ToolSearch y la consulta 'select:{TOOL}'. "
        f"Llama a la herramienta {TOOL} exactamente una vez con la consulta '{QUERY}'. "
        f"Si {TOOL} acepta el parámetro allowed_domains, usa solo el dominio {DOMAIN}. "
        "No abras páginas ni uses otras herramientas. Cuando termines responde solo LISTO."
    ),
    "no_allowed_domains": (
        f"Si {TOOL} no está cargada, cárgala con ToolSearch y la consulta 'select:{TOOL}'. "
        f"Llama a la herramienta {TOOL} exactamente una vez con la consulta '{QUERY}'. "
        "No abras páginas ni uses otras herramientas. Cuando termines responde solo LISTO."
    ),
}
URL_RE = re.compile(r"https?://", re.IGNORECASE)
TITLE_RE = re.compile(r"\btitle\b", re.IGNORECASE)
URL_WORD_RE = re.compile(r"\burl\b", re.IGNORECASE)

HookLog = list[dict[str, Any]]


def shape(obj: Any) -> Any:
    """Type skeleton: dict -> keys and shapes, list -> length and first item, str -> len."""
    obj = to_jsonable(obj)
    if isinstance(obj, dict):
        return {"type": "dict", "keys": {str(k): shape(v) for k, v in obj.items()}}
    if isinstance(obj, list):
        return {"type": "list", "len": len(obj), "first": shape(obj[0]) if obj else None}
    if isinstance(obj, str):
        return f"str(len={len(obj)})"
    if obj is None:
        return "null"
    return type(obj).__name__


def response_shape(obj: Any) -> Any:
    """Like shape(), but a top-level string is described as text (JSON-like? link markers?)."""
    if not isinstance(obj, str):
        return shape(obj)
    info: dict[str, Any] = {
        "type": "text",
        "len": len(obj),
        "url_mentions": len(URL_RE.findall(obj)),
        "has_links_marker": "Links:" in obj,
        "has_title_and_url_words": bool(TITLE_RE.search(obj) and URL_WORD_RE.search(obj)),
    }
    try:
        parsed = json.loads(obj)
    except ValueError:
        info["looks_json"] = False
        return info
    info["looks_json"] = True
    info["json_shape"] = shape(parsed)
    info["json_list_has_title_and_url"] = isinstance(parsed, list) and any(
        isinstance(item, dict) and {"title", "url"} <= item.keys() for item in parsed
    )
    return info


async def prompt_stream(text: str) -> AsyncIterator[dict[str, Any]]:
    # Streaming input, same as the other probes.
    yield {"type": "user", "message": {"role": "user", "content": text}}


async def pre_gate(input_data: dict[str, Any], _id: str | None, _ctx: Any) -> dict[str, Any]:
    # WebSearch is deferred in the CLI: the model loads it with ToolSearch first (as in D-061).
    name = str(input_data.get("tool_name"))
    tool_input = input_data.get("tool_input") or {}
    loads_websearch = name == "ToolSearch" and tool_input.get("query") == f"select:{TOOL}"
    decision = "allow" if name == TOOL or loads_websearch else "deny"
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": decision,
            "permissionDecisionReason": f"websearch_probe gate: {decision}",
        }
    }


def make_post_hook(label: str, sink: HookLog) -> Any:
    async def post_hook(input_data: dict[str, Any], _id: str | None, _ctx: Any) -> dict[str, Any]:
        sink.append(
            {
                "variant": label,
                "tool_name": input_data.get("tool_name"),
                "tool_use_id": input_data.get("tool_use_id"),
                "tool_input": input_data.get("tool_input"),
                "tool_response": input_data.get("tool_response"),
            }
        )
        return {}

    return post_hook


async def run_variant(
    label: str,
    prompt: str,
    env: dict[str, str],
    hook_log: HookLog,
    stream_log: list[dict[str, Any]],
) -> dict[str, Any]:
    options = ClaudeAgentOptions(
        cwd=str(RUNTIME_DIR),
        env=env,
        model="haiku",
        max_turns=4,
        setting_sources=[],
        allowed_tools=["ToolSearch", TOOL],
        hooks={
            "PreToolUse": [HookMatcher(matcher=None, hooks=[pre_gate])],
            "PostToolUse": [HookMatcher(matcher=TOOL, hooks=[make_post_hook(label, hook_log)])],
        },
    )
    error: str | None = None
    try:
        async for msg in query(prompt=prompt_stream(prompt), options=options):
            stream_log.append({"variant": label, "message": to_jsonable(msg)})
    except Exception as exc:  # only the class name: the message may carry web or model text
        error = type(exc).__name__
    return {"error": error}


def stream_summary(stream_log: list[dict[str, Any]], label: str) -> dict[str, Any]:
    """Tool-call flags and result flags for one variant, read from the stream (no content)."""
    called = False
    result_error = False
    for entry in stream_log:
        if entry["variant"] != label:
            continue
        msg = entry["message"]
        if msg.get("__type__") == "ResultMessage":
            result_error = bool(msg.get("is_error"))
        for block in msg.get("content") or []:
            if not isinstance(block, dict):
                continue
            kind = block.get("__type__")
            if kind in ("ToolUseBlock", "ServerToolUseBlock") and block.get("name") in (
                TOOL,
                SERVER_TOOL,
            ):
                called = True
    return {"tool_called": called, "result_is_error": result_error}


def stream_shapes(stream_log: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Shapes of the WebSearch blocks and tool results in the stream, labelled by kind."""
    out: list[dict[str, Any]] = []
    for entry in stream_log:
        msg = entry["message"]
        msg_type = msg.get("__type__")
        if msg_type == "UserMessage" and msg.get("tool_use_result") is not None:
            out.append(
                {
                    "variant": entry["variant"],
                    "kind": "UserMessage.tool_use_result",
                    "shape": shape(msg["tool_use_result"]),
                }
            )
        content = msg.get("content")
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict):
                continue
            kind = block.get("__type__")
            if kind in ("ToolUseBlock", "ServerToolUseBlock"):
                if block.get("name") not in (TOOL, SERVER_TOOL):
                    continue
                payload = block.get("input")
            elif kind in ("ToolResultBlock", "ServerToolResultBlock"):
                payload = block.get("content")
            else:
                continue
            out.append(
                {
                    "variant": entry["variant"],
                    "kind": f"{msg_type}.{kind}",
                    "shape": shape(payload),
                }
            )
    return out


def print_summary(
    runs: dict[str, dict[str, Any]], hook_log: HookLog, stream_log: list[dict[str, Any]]
) -> bool:
    for label, run in runs.items():
        flags = stream_summary(stream_log, label)
        hook_count = sum(1 for h in hook_log if h["variant"] == label)
        print(
            f"[{label}] WebSearch llamado={flags['tool_called']} hook_PostToolUse={hook_count} "
            f"resultado_error={flags['result_is_error']} excepcion={run['error']}"
        )
    print("Archivos:")
    print(f"  {RESULTS_DIR / 'websearch_raw.json'}")
    print(f"  {RESULTS_DIR / 'websearch_stream_raw.json'}")
    print(f"  {RESULTS_DIR / 'websearch_shape.json'}")
    if not hook_log:
        print("tool_response: sin captura del hook PostToolUse")
    else:
        first = hook_log[0]
        response = first["tool_response"]
        print(f"tool_response tipo: {type(response).__name__}")
        if isinstance(response, dict):
            print(f"  claves de primer nivel: {sorted(str(k) for k in response)}")
        elif isinstance(response, list):
            print(f"  elementos: {len(response)}")
        elif isinstance(response, str):
            print(f"  longitud: {len(response)}")
        tool_input = first["tool_input"]
        if isinstance(tool_input, dict):
            print(f"tool_input claves: {sorted(str(k) for k in tool_input)}")
    ok = bool(hook_log) or any(
        h["kind"].endswith(("ServerToolResultBlock", "ToolResultBlock", "tool_use_result"))
        for h in stream_shapes(stream_log)
    )
    source = "hook" if hook_log else ("stream" if ok else "ninguna")
    print(f"Hook PostToolUse disparado: {'sí' if hook_log else 'no'}")
    print(f"Forma obtenida de: {source}")
    # The stream does not always expose the WebSearch block; a hook capture proves the call.
    called_any = bool(hook_log) or any(
        stream_summary(stream_log, label)["tool_called"] for label in runs
    )
    if not called_any:
        print("FALLO: el modelo no llamó a WebSearch.")
    if not ok:
        print("FALLO: no hay resultado de WebSearch ni en el hook ni en el stream.")
    return called_any and ok and all(run["error"] is None for run in runs.values())


async def main() -> int:
    env = guard_environment()
    parser = argparse.ArgumentParser(description="Capture the WebSearch tool_response shape.")
    parser.add_argument(
        "--single", action="store_true", help="run only the variant with allowed_domains"
    )
    args = parser.parse_args()
    labels = ["with_allowed_domains"] if args.single else list(VARIANTS)
    hook_log: HookLog = []
    stream_log: list[dict[str, Any]] = []
    runs: dict[str, dict[str, Any]] = {}
    for label in labels:
        runs[label] = await run_variant(label, VARIANTS[label], env, hook_log, stream_log)

    save("websearch_raw.json", hook_log)
    save("websearch_stream_raw.json", stream_log)
    first = hook_log[0] if hook_log else None
    save(
        "websearch_shape.json",
        {
            "hook_fired": bool(hook_log),
            "tool_input": shape(first["tool_input"]) if first else None,
            "tool_response": response_shape(first["tool_response"]) if first else None,
            "stream": stream_shapes(stream_log),
            "variants": {label: stream_summary(stream_log, label) for label in runs},
        },
    )
    ok = print_summary(runs, hook_log, stream_log)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
