"""Local API security (D-046): Host and Origin checks, and one random token per start.

- ``Host`` is checked by Starlette's ``TrustedHostMiddleware`` (``127.0.0.1``, ``localhost``),
  added in ``app.py``. It covers HTTP and the WebSocket.
- ``Origin``: when the header is present it must be one of ``allowed_origins``. HTTP answers 403.
  The WebSocket handshake is refused with a close before ``accept`` (code 1008). A request without
  ``Origin`` (a non-browser client) passes, as long as the token is right.
- Token: ``secrets.token_urlsafe(32)`` on every start, written atomically to
  ``<data_dir>/session.token``. HTTP sends it in ``X-Jarvis-Token``, the WebSocket in ``?token=``.
  A missing or wrong token is 401 on HTTP; on the WebSocket it is a close with code 1008 before
  ``accept``, so the handshake is refused. The token never reaches a log or a response body.
"""

import hmac
import logging
import os
import re
import secrets
from pathlib import Path

from fastapi import HTTPException, Request
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from jarvis.api.state import get_services

AUTH_HEADER = "X-Jarvis-Token"
SESSION_FILE_NAME = "session.token"
TOKEN_BYTES = 32
LOCAL_HOSTS = ("127.0.0.1", "localhost")
DEV_SERVER_PORT = 5173
WS_POLICY_VIOLATION = 1008
# A token or a ticket in a query string, as the WebSocket URL carries it (``/ws?token=...``).
TOKEN_IN_QUERY = re.compile(r"((?:token|ticket)=)[^\s&\"'#]+")


def allowed_origins(port: int) -> tuple[str, ...]:
    """The browser origins that may call the API: the server itself and the Vite dev server."""
    return (
        f"http://127.0.0.1:{port}",
        f"http://localhost:{port}",
        f"http://localhost:{DEV_SERVER_PORT}",
    )


def generate_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def token_path(data_dir: Path) -> Path:
    return data_dir / SESSION_FILE_NAME


def write_token_file(path: Path, token: str) -> None:
    """Write through a temporary file and rename it, so a reader never sees half a token."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(token, encoding="utf-8")
    os.replace(temporary, path)


def token_matches(provided: str | None, expected: str) -> bool:
    """Constant-time comparison. A missing token never matches."""
    if provided is None:
        return False
    return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))


class RedactTokenFilter(logging.Filter):
    """Blanks the token in a log line. uvicorn writes the WebSocket URL, and the token is in it.

    Attached to the handler that receives uvicorn's logs (see ``__main__.py``).
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = TOKEN_IN_QUERY.sub(r"\1***", record.getMessage())
        record.args = ()
        return True


class OriginGuard:
    """Pure ASGI middleware: refuses a browser origin that is not allowed (D-046)."""

    def __init__(self, app: ASGIApp, *, allowed: frozenset[str]) -> None:
        self.app = app
        self._allowed = allowed

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        origin = Headers(scope=scope).get("origin")
        if origin is None or origin in self._allowed:
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": WS_POLICY_VIOLATION})
            return
        response = JSONResponse({"detail": "origin not allowed"}, status_code=403)
        await response(scope, receive, send)


async def require_token(request: Request) -> None:
    """FastAPI dependency for the HTTP routes that need the token."""
    services = get_services(request)
    if not token_matches(request.headers.get(AUTH_HEADER), services.token):
        raise HTTPException(status_code=401, detail="missing or invalid token")
