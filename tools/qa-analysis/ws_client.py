# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx", "websockets"]
# ///
"""Minimal client of the local Jarvis server, for the manual smoke (SMOKE_MANUAL.md).

Usage (from the repository root, with the server running):

    uv run tools/qa-analysis/ws_client.py "<order>" [--timeout 120] [--show-text] [--port 8765]
                                           [--data-dir data]

It opens the event WebSocket first, then sends the order with ``POST /command``, and prints one
line per event of that order (and every ``quota`` event) until the order ends with ``done`` or
``error``, or until the timeout. By default it prints no content: the length of a text, the name
and verdict of a tool, the quota percentages. ``--show-text`` also prints the text (D-050).

The session token is read from ``session.token`` in the data folder (``data/`` by default, or the
one given with ``--data-dir``, for a server that runs elsewhere, such as the e2e's temporary
folder). The server writes it at start, and the client never prints it. Exit codes: 0 the order
finished with ``done``; 1 ``error`` or timeout (or the connection dropped, or the server refused
the order); 2 no token, the server does not answer, or it refuses the session.
"""

import argparse
import asyncio
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import websockets

EXIT_DONE = 0
EXIT_FAILED = 1
EXIT_NOT_READY = 2

DEFAULT_PORT = 8765
DEFAULT_TIMEOUT = 120.0
HTTP_TIMEOUT = 10.0
AUTH_HEADER = "X-Jarvis-Token"
# This file sits in tools/qa-analysis/, so the repository root is two levels up.
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
SESSION_FILE = "session.token"
TOKEN_FILE = DATA_DIR / SESSION_FILE
CLOSED = "closed"
NO_SESSION_MESSAGE = "no session token found; start the server first (python -m jarvis)"


# ---- pure helpers (unit-tested) ------------------------------------------------


def read_token(path: Path) -> str | None:
    """The token in ``path``, or ``None`` if the file is missing, unreadable or empty."""
    try:
        token = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return token or None


def format_event(message: dict[str, Any], *, show_text: bool) -> str:
    """One line for one event. Never carries tool input or connector responses (D-050)."""
    kind = str(message.get("type"))
    payload: dict[str, Any] = message.get("payload") or {}
    if kind == "status":
        position = payload.get("position")
        suffix = f" (position {position})" if position is not None else ""
        return f"status {payload.get('state')}{suffix}"
    if kind == "text":
        delta = str(payload.get("delta", ""))
        if show_text:
            return "text: " + delta.replace("\n", "\\n")
        return f"text: {len(delta)} characters"
    if kind == "tool":
        return (
            f"tool {payload.get('name')} allowed={payload.get('allowed')} "
            f"rule={payload.get('rule')} reason={payload.get('reason')}"
        )
    if kind == "action":
        reason = payload.get("reason")
        suffix = f" reason={reason}" if reason is not None else ""
        return (
            f"action {payload.get('action_id')} {payload.get('status')} "
            f"({payload.get('action_type')}): {payload.get('description')}{suffix}"
        )
    if kind == "quota":
        return (
            f"quota: 5h {_percent(payload.get('five_hour_pct'))}  "
            f"7d {_percent(payload.get('seven_day_pct'))}"
        )
    if kind == "error":
        return f"error {payload.get('kind')}: {payload.get('message')}"
    if kind == "done":
        return "done"
    return kind


def _percent(value: Any) -> str:
    return f"{value:.1f}%" if isinstance(value, int | float) else "n/a"


# ---- network -------------------------------------------------------------------


class ServerUnavailable(Exception):
    """The server does not answer, or it refuses the session (token, host or origin)."""


class OrderRefused(Exception):
    """The server answered the order with an error status."""

    def __init__(self, status: int) -> None:
        super().__init__(status)
        self.status = status


async def _send_order(client: httpx.AsyncClient, token: str, order: str) -> str:
    response = await client.post("/command", json={"text": order}, headers={AUTH_HEADER: token})
    if response.status_code in (401, 403):
        raise ServerUnavailable
    if response.status_code != 202:
        raise OrderRefused(response.status_code)
    return str(response.json()["command_id"])


async def _read_events(ws: Any, incoming: asyncio.Queue[dict[str, Any]]) -> None:
    """Put every received event on ``incoming``; put ``CLOSED`` when the socket ends."""
    try:
        async for raw in ws:
            incoming.put_nowait(json.loads(raw))
    except websockets.ConnectionClosed:
        pass
    finally:
        incoming.put_nowait({"type": CLOSED})


async def _follow(
    incoming: asyncio.Queue[dict[str, Any]],
    command_id: str,
    *,
    show_text: bool,
    timeout: float,
) -> int:
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while True:
        remaining = deadline - loop.time()
        if remaining <= 0:
            print(f"timeout: no end of the order after {timeout:g} seconds")
            return EXIT_FAILED
        try:
            message = await asyncio.wait_for(incoming.get(), remaining)
        except TimeoutError:
            print(f"timeout: no end of the order after {timeout:g} seconds")
            return EXIT_FAILED
        kind = message.get("type")
        if kind == CLOSED:
            print("the connection closed before the order ended")
            return EXIT_FAILED
        if kind == "quota":
            print(format_event(message, show_text=show_text))
            continue
        if message.get("command_id") != command_id:
            continue
        print(format_event(message, show_text=show_text))
        if kind == "done":
            return EXIT_DONE
        if kind == "error":
            return EXIT_FAILED


async def run_order(order: str, *, token: str, port: int, timeout: float, show_text: bool) -> int:
    """Open the socket, then send the order, then follow its events. Returns the exit code."""
    base_url = f"http://127.0.0.1:{port}"
    try:
        async with websockets.connect(
            f"ws://127.0.0.1:{port}/ws?token={token}", open_timeout=HTTP_TIMEOUT
        ) as ws:
            incoming: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
            reader = asyncio.create_task(_read_events(ws, incoming))
            try:
                async with httpx.AsyncClient(base_url=base_url, timeout=HTTP_TIMEOUT) as client:
                    command_id = await _send_order(client, token, order)
                return await _follow(incoming, command_id, show_text=show_text, timeout=timeout)
            finally:
                reader.cancel()
    except ServerUnavailable:
        print("the server refused the session; restart it so it writes a new token")
        return EXIT_NOT_READY
    except OrderRefused as exc:
        print(f"the server refused the order (HTTP {exc.status})")
        return EXIT_FAILED
    except websockets.InvalidStatus:
        print("the server refused the session; restart it so it writes a new token")
        return EXIT_NOT_READY
    except (OSError, TimeoutError, httpx.HTTPError, websockets.WebSocketException):
        # Never print the exception text: it can carry the URL with the token.
        print(f"the server does not answer on http://127.0.0.1:{port}; is it running?")
        return EXIT_NOT_READY


def main(argv: Sequence[str] | None = None, *, token_file: Path = TOKEN_FILE) -> int:
    parser = argparse.ArgumentParser(description="Send one order to the local Jarvis server.")
    parser.add_argument("order", help="the order to send")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT)
    parser.add_argument("--show-text", action="store_true", help="also print the text")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=f"folder with {SESSION_FILE} (default: data/ of the repository)",
    )
    args = parser.parse_args(argv)
    if args.data_dir is not None:
        token_file = Path(args.data_dir) / SESSION_FILE

    token = read_token(token_file)
    if token is None:
        print(NO_SESSION_MESSAGE)
        return EXIT_NOT_READY
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="replace")
    return asyncio.run(
        run_order(
            args.order,
            token=token,
            port=args.port,
            timeout=args.timeout,
            show_text=args.show_text,
        )
    )


if __name__ == "__main__":
    sys.exit(main())
