"""The console on :3000 may read the API on :8000; an arbitrary origin may not.

The browser enforces this, not the server: without an `Access-Control-Allow-Origin`
naming the console, every `fetch` the Command Centre makes is refused before the
page sees a byte, and the grid renders as a network error. So the header is
asserted here, where it is produced, for the origin that needs it and for one
that must not get it (ADR-0076).
"""

from __future__ import annotations

import httpx
import pytest

from main import app

CONSOLE = "http://localhost:3000"


async def _get(path: str, origin: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(path, headers={"Origin": origin})


@pytest.mark.parametrize("path", ["/health", "/api/v1/stations"])
async def test_the_console_origin_is_admitted(path: str) -> None:
    response = await _get(path, CONSOLE)
    assert response.headers.get("access-control-allow-origin") == CONSOLE


async def test_an_unlisted_origin_is_not() -> None:
    response = await _get("/api/v1/stations", "http://evil.example")
    assert "access-control-allow-origin" not in response.headers


async def test_credentials_are_never_allowed() -> None:
    """No auth exists (§3), so there are no cookies to share; allowing them would be pure risk."""
    response = await _get("/api/v1/stations", CONSOLE)
    assert "access-control-allow-credentials" not in response.headers
