"""The dashboard served by FastAPI (D-058): ``GET /`` with the token in a meta tag, the assets,
the security headers, and what the rest of the API does when ``frontend/dist`` is missing."""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from support_api import AUTH_HEADER, BASE_URL, make_settings

from jarvis.api.app import create_app
from jarvis.api.security import token_matches
from jarvis.api.static import (
    NOT_BUILT_MESSAGE,
    SLOT_MARKER,
    csp,
    render_index,
)
from jarvis.settings import Settings

INDEX_HTML = (
    "<!doctype html><html><head>"
    f'<meta name="jarvis-token" content="{SLOT_MARKER}" />'
    '<script type="module" src="/assets/app.js"></script>'
    "</head><body></body></html>"
)
APP_JS = "console.log('dashboard');"
FAVICON_SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16"></svg>'


def _write_dist(dist: Path) -> None:
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(INDEX_HTML, encoding="utf-8")
    (dist / "assets" / "app.js").write_text(APP_JS, encoding="utf-8")
    (dist / "favicon.svg").write_text(FAVICON_SVG, encoding="utf-8")


def _settings(tmp_path: Path, dist: Path) -> Settings:
    return make_settings(tmp_path).model_copy(update={"frontend_dist": dist})


@pytest.fixture
async def built(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    dist = tmp_path / "dist"
    _write_dist(dist)
    app = create_app(_settings(tmp_path, dist))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


@pytest.fixture
async def not_built(tmp_path: Path) -> AsyncIterator[tuple[FastAPI, httpx.AsyncClient]]:
    app = create_app(_settings(tmp_path, tmp_path / "missing-dist"))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url=BASE_URL) as client:
            yield app, client


def test_render_index_puts_the_token_in_the_meta_escaped() -> None:
    rendered = render_index(INDEX_HTML, 'a"<b>&')

    assert '<meta name="jarvis-token" content="a&quot;&lt;b&gt;&amp;" />' in rendered
    assert SLOT_MARKER not in rendered


def test_csp_is_restrictive_and_allows_only_the_local_websocket() -> None:
    policy = csp(8765)

    assert "default-src 'self'" in policy
    assert "connect-src 'self' ws://127.0.0.1:8765 ws://localhost:8765" in policy
    assert "unsafe-eval" not in policy
    assert "unsafe-inline" not in policy
    assert "object-src 'none'" in policy


async def test_index_carries_the_running_token_and_the_headers(
    built: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = built

    response = await client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert "unsafe-eval" not in response.headers["content-security-policy"]
    token = _meta_token(response.text)
    assert token_matches(token, app.state.services.token)
    assert SLOT_MARKER not in response.text


async def test_assets_are_served_from_the_build(built: tuple[FastAPI, httpx.AsyncClient]) -> None:
    _, client = built

    response = await client.get("/assets/app.js")

    assert response.status_code == 200
    assert response.text == APP_JS


async def test_the_favicon_is_served_from_the_build(
    built: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    _, client = built

    response = await client.get("/favicon.svg")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert response.text == FAVICON_SVG


async def test_a_missing_favicon_is_a_plain_404(
    not_built: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    _, client = not_built

    response = await client.get("/favicon.svg")

    assert response.status_code == 404


async def test_without_a_build_the_index_says_how_to_build_and_the_api_still_works(
    not_built: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    app, client = not_built
    token = app.state.services.token

    index = await client.get("/")
    health = await client.get("/health")
    quota = await client.get("/quota", headers={AUTH_HEADER: token})

    assert index.status_code == 503
    assert index.text == NOT_BUILT_MESSAGE
    assert health.status_code == 200
    assert quota.status_code == 200


async def test_a_foreign_origin_is_still_refused(
    built: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    _, client = built

    response = await client.get("/", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403


async def test_protected_routes_still_require_the_token(
    built: tuple[FastAPI, httpx.AsyncClient],
) -> None:
    _, client = built

    response = await client.get("/quota")

    assert response.status_code == 401


def _meta_token(html: str) -> str:
    marker = '<meta name="jarvis-token" content="'
    start = html.index(marker) + len(marker)
    return html[start : html.index('"', start)]
