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

from pathlib import Path

import httpx

from main import app, create_app


async def test_health_answers_ok() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as client:
        response = await client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_liveness_probe_is_not_part_of_the_versioned_contract() -> None:
    """`/health` is an ops probe and stays outside `/api/v1`.

    This test previously also asserted that `/api/v1/health` did not exist,
    which was true at bootstrap and is no longer. ROADMAP §15.1 lists
    `GET /api/v1/health` in the Day-2 route table, so the readiness view is
    frozen on Day 2 exactly as ADR-0008's network-consistency endpoint is —
    a route added after the freeze defeats the freeze. Its *implementation*
    (real database and model-registry checks) is still P7; it currently reports
    `ready: false` truthfully.

    The durable invariant is the one asserted here: the two are separate routes
    that answer differently. Liveness must keep saying 200/ok while the system
    is not ready, because that is how an orchestrator tells a wedged process
    from a healthy one with a sick dependency.
    """
    paths = app.openapi()["paths"]

    # Liveness is unversioned; readiness is versioned. Both exist, separately.
    assert "/health" in paths
    assert "/api/v1/health" in paths
    assert not "/health".startswith("/api/v1")


async def test_liveness_and_readiness_answer_differently(tmp_path: Path) -> None:
    """The distinction earns its keep when a dependency is down.

    Liveness says "the process can serve a request"; readiness says "and it can
    actually do its job". On a Day-2 system those answers genuinely differ, and
    a test that only checked both return 200 would not notice them collapsing
    into the same probe.

    The dependency that is down is made down here -- an empty model directory --
    and the app's own lifespan builds the runtime. This test used to borrow the
    module app's runtime from whichever earlier test had started it, so it passed
    in the full suite and failed alone.
    """
    served = create_app(
        database_url=f"sqlite+aiosqlite:///{(tmp_path / 'unready.db').as_posix()}",
        model_dir=tmp_path / "no-bundle",
    )
    transport = httpx.ASGITransport(app=served)
    async with (
        served.router.lifespan_context(served),
        httpx.AsyncClient(transport=transport, base_url="http://skyguard.test") as client,
    ):
        liveness = await client.get("/health")
        readiness = await client.get("/api/v1/health")

    assert liveness.json() == {"status": "ok"}
    assert readiness.json()["ready"] is False
    assert "dependencies" in readiness.json()
