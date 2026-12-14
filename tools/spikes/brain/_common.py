"""Shared helpers for the brain spike (phase 0). Throwaway code: not production."""

from __future__ import annotations

import dataclasses
import json
import os
import sys
from pathlib import Path
from typing import Any

SPIKE_DIR = Path(__file__).resolve().parent
REPO_ROOT = SPIKE_DIR.parents[2]
RUNTIME_DIR = SPIKE_DIR / "runtime_probe"
RESULTS_DIR = REPO_ROOT / "tools" / "spikes" / "results"
PERSONAL_CONFIG = Path(os.environ["USERPROFILE"]) / ".claude-personal"

CALENDAR_LIST = "mcp__claude_ai_Google_Calendar__list_events"


def guard_environment() -> dict[str, str]:
    """Abort if an API key is set (it would bill the API instead of the subscription)."""
    if os.environ.get("ANTHROPIC_API_KEY"):
        sys.exit("ABORT: ANTHROPIC_API_KEY is set; unset it so the subscription is used.")
    if not PERSONAL_CONFIG.is_dir():
        sys.exit(f"ABORT: personal config dir not found: {PERSONAL_CONFIG}")
    env = {"CLAUDE_CONFIG_DIR": str(PERSONAL_CONFIG)}
    os.environ.update(env)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    return env


def to_jsonable(obj: Any) -> Any:
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        data = {k: to_jsonable(v) for k, v in dataclasses.asdict(obj).items()}
        data["__type__"] = type(obj).__name__
        return data
    if isinstance(obj, dict):
        return {str(k): to_jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [to_jsonable(v) for v in obj]
    if isinstance(obj, (str, int, float, bool)) or obj is None:
        return obj
    return repr(obj)


def find_keys(obj: Any, needles: tuple[str, ...], path: str = "") -> list[str]:
    """Return paths of keys whose name contains any needle (case-insensitive)."""
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else str(k)
            if any(n in str(k).lower() for n in needles):
                hits.append(f"{p} = {json.dumps(v)[:200]}")
            hits.extend(find_keys(v, needles, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            hits.extend(find_keys(v, needles, f"{path}[{i}]"))
    return hits


def save(name: str, data: Any) -> Path:
    out = RESULTS_DIR / name
    out.write_text(json.dumps(to_jsonable(data), indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def tool_prefix_counts(tools: list[str]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for t in tools:
        key = "__".join(t.split("__")[:2]) if t.startswith("mcp__") else "(built-in)"
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items()))


RATE_NEEDLES = ("rate", "five_hour", "seven_day", "used_percentage", "resets_at", "usage", "limit")
