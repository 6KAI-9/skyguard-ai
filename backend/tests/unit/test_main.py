"""The container's health probe, tested as the container will call it.

`docker-compose.yml` declares a healthcheck against this route and gates the
frontend's start on it. A typo here would surface as a container that never
becomes healthy, which reads like a Docker problem and is not one.

The app is driven through `httpx.ASGITransport` rather than starlette's
`TestClient`: as of starlette's current release `TestClient` emits a deprecation
warning unless `httpx2` is installed, and `filterwarnings = ["error"]` turns that
into a collection failure. Going through the ASGI transport directly is the
supported async path and costs no extra dependency.
"""

from __future__ import annotations

import httpx

from main import app


async def test_health_answers_ok() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_health_is_not_part_of_the_versioned_contract() -> None:
    """It is an ops probe. Moving it under `/api/v1` would freeze it on Day 2."""
    paths = app.openapi()["paths"]

    assert "/health" in paths
    assert "/api/v1/health" not in paths
