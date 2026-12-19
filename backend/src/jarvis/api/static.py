"""The dashboard (D-058): ``GET /`` returns ``index.html`` with the session token in
``<meta name="jarvis-token">``, and ``/assets`` serves the build of ``frontend/dist``.

The token goes only into that page: the page is the same origin, and D-046 already refuses any
other Origin. Without a build the server still starts; ``GET /`` answers 503 with how to build.
Nothing here touches the protected routes, which keep requiring the token.
"""

import html
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from jarvis.api.state import get_services
from jarvis.settings import Settings

SLOT_MARKER = "__JARVIS_SLOT__"  # replaced by the token; not a secret
INDEX_FILE_NAME = "index.html"
FAVICON_FILE_NAME = "favicon.svg"
ASSETS_URL_PATH = "/assets"
ASSETS_DIR_NAME = "assets"
NOT_BUILT_MESSAGE = "Dashboard not built: run npm run build in frontend/"
NOT_VALID_MESSAGE = "Dashboard build has no token slot: run npm run build in frontend/"
NO_STORE = "no-store"


def render_index(template: str, token: str) -> str:
    """Puts the token in the meta tag, escaped for an HTML attribute."""
    return template.replace(SLOT_MARKER, html.escape(token, quote=True))


def csp(port: int) -> str:
    """A restrictive policy: no inline script, no eval; the WebSocket of this server only."""
    websocket = f"ws://127.0.0.1:{port} ws://localhost:{port}"
    directives = [
        "default-src 'self'",
        f"connect-src 'self' {websocket}",
        "img-src 'self' data:",
        "object-src 'none'",
        "base-uri 'none'",
        "frame-ancestors 'none'",
    ]
    return "; ".join(directives)


def dashboard_router(settings: Settings) -> APIRouter:
    router = APIRouter()
    dist = settings.frontend_dist
    index_file = dist / INDEX_FILE_NAME
    security_headers = {
        "Cache-Control": NO_STORE,
        "Content-Security-Policy": csp(settings.port),
        "Referrer-Policy": "no-referrer",
        "X-Content-Type-Options": "nosniff",
    }

    @router.get("/", response_model=None)
    async def get_dashboard(request: Request) -> Response:
        if not index_file.is_file():
            return PlainTextResponse(
                NOT_BUILT_MESSAGE, status_code=503, headers={"Cache-Control": NO_STORE}
            )
        template = index_file.read_text(encoding="utf-8")
        if SLOT_MARKER not in template:
            return PlainTextResponse(
                NOT_VALID_MESSAGE, status_code=503, headers={"Cache-Control": NO_STORE}
            )
        token = get_services(request).token
        return HTMLResponse(render_index(template, token), headers=security_headers)

    @router.get("/favicon.svg")
    async def get_favicon() -> FileResponse:
        favicon = dist / FAVICON_FILE_NAME
        if not favicon.is_file():
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(favicon, media_type="image/svg+xml")

    return router


def mount_assets(app: FastAPI, settings: Settings) -> None:
    """Serves ``frontend/dist/assets``. A missing build is not an error at start (see above)."""
    assets = Path(settings.frontend_dist) / ASSETS_DIR_NAME
    app.mount(
        ASSETS_URL_PATH,
        StaticFiles(directory=assets, check_dir=False),
        name="dashboard-assets",
    )
