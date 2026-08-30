"""The frozen contract's *surface*: every route §15.1 promises, and nothing extra.

This file is the executable form of ROADMAP §15.1's route table. The table below
was transcribed by hand from that section (plus ADR-0008's addition) and is the
independent source of truth — it is deliberately **not** generated from the app,
because a test that derives its expectations from the thing under test proves
only that the code equals itself.

Why a surface test at all, on Day 2: five teammates are about to build against
this contract for two weeks. The failure this guards against is not "an endpoint
returns the wrong number" — it is "an endpoint quietly changed shape, or was
never there, and nobody noticed until integration day."

**On introspection.** An earlier version of this file walked `app.routes` for
`APIRoute` objects. That silently reported *zero* routes on FastAPI 0.141, which
defers router inclusion behind an `_IncludedRouter` wrapper and leaves the inner
routes' `.path` un-prefixed. A test that can quietly see nothing and pass is
worse than no test, so the REST surface is now read from the **published OpenAPI
document** — which is the artefact that actually gets frozen and generated into
TypeScript — and the two order-sensitive facts are asserted by making real
requests instead of by reading the routing table.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest

from main import app

#: ROADMAP §15.1's table, verbatim in content, as (method, path) pairs.
#: FastAPI renders path parameters as `{name}`; §15.1 writes `{id}`, and the
#: implementation is expected to use that spelling rather than a synonym like
#: `{station_id}` — the contract is the URL template, punctuation included.
CONTRACT_REST_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/v1/observations"),
        ("GET", "/api/v1/stations"),
        ("GET", "/api/v1/stations/{id}"),
        ("GET", "/api/v1/stations/{id}/history"),
        ("GET", "/api/v1/stations/{id}/health"),
        ("GET", "/api/v1/alerts"),
        ("GET", "/api/v1/alerts/{id}"),
        ("POST", "/api/v1/alerts/{id}/feedback"),
        ("POST", "/api/v1/faultlab/inject"),
        ("GET", "/api/v1/faultlab/scenarios"),
        ("GET", "/api/v1/models/status"),
        ("GET", "/api/v1/health"),
        # ADR-0008. Frozen on Day 2 even though the panel it feeds is P8 work;
        # adding it after the freeze defeats the freeze (§15.1).
        ("GET", "/api/v1/stations/network-consistency"),
    }
)

#: WebSocket routes are invisible to OpenAPI — the 3.1 spec has no way to
#: describe them — so this one is asserted by completing a real handshake.
CONTRACT_WS_PATH = "/api/v1/ws/live"


def _published_rest_routes() -> set[tuple[str, str]]:
    """Every (method, path) the OpenAPI document publishes under /api/v1."""
    published: set[tuple[str, str]] = set()
    for path, operations in app.openapi()["paths"].items():
        if not path.startswith("/api/v1"):
            continue
        for method in operations:
            published.add((method.upper(), path))
    return published


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


async def _websocket_handshake(path: str) -> list[dict[str, Any]]:
    """Drive the ASGI app's websocket path directly and collect what it sends.

    Starlette's `TestClient` is the obvious tool and is deliberately not used:
    as `test_main.py` records, it emits a deprecation warning unless `httpx2` is
    installed, and `filterwarnings = ["error"]` turns that into a collection
    failure. Speaking ASGI directly costs no dependency and tests the real
    routing — including the `/api/v1` prefix, which is exactly the part
    introspection could not see.
    """
    scope: dict[str, Any] = {
        "type": "websocket",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "scheme": "ws",
        "server": ("skyguard.test", 80),
        "client": ("test", 1234),
        "root_path": "",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"host", b"skyguard.test")],
        "subprotocols": [],
        "state": {},
    }
    pending: list[dict[str, Any]] = [{"type": "websocket.connect"}]
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if pending:
            return pending.pop(0)
        return {"type": "websocket.disconnect", "code": 1000}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await app(scope, receive, send)
    return sent


def test_every_contracted_rest_route_exists() -> None:
    missing = CONTRACT_REST_ROUTES - _published_rest_routes()
    assert not missing, f"§15.1 routes absent from the published schema: {sorted(missing)}"


def test_no_route_outside_the_contract() -> None:
    """An endpoint nobody froze is an endpoint nobody promised to keep."""
    extra = _published_rest_routes() - CONTRACT_REST_ROUTES
    assert not extra, f"published under /api/v1 but absent from §15.1: {sorted(extra)}"


def test_the_surface_test_can_actually_see_routes() -> None:
    """Guards the guard.

    Every other assertion in this file is a set difference, and set differences
    against an empty set pass. This is the tripwire that catches the enumeration
    silently returning nothing — the exact failure that made the first version
    of this file useless.
    """
    assert len(_published_rest_routes()) == len(CONTRACT_REST_ROUTES)


async def test_live_websocket_accepts_a_connection() -> None:
    sent = await _websocket_handshake(CONTRACT_WS_PATH)

    assert sent, f"{CONTRACT_WS_PATH} sent nothing — the route is probably not mounted"
    assert sent[0]["type"] == "websocket.accept"


async def test_network_consistency_is_not_shadowed_by_the_station_detail_route() -> None:
    """`/stations/network-consistency` must not be swallowed by `/stations/{id}`.

    Asserted by making the request rather than by reading declaration order:
    what matters is which handler actually answers, and the routing internals
    that decide it are not part of any contract we control.
    """
    async with _client() as client:
        response = await client.get("/api/v1/stations/network-consistency")

    assert response.status_code == 200
    body = response.json()
    # A station-detail response would have a "station" key and no "deviations".
    assert "deviations" in body
    assert "sufficient_coverage" in body


async def test_health_probe_and_readiness_view_are_separate_routes() -> None:
    """§15.1 names them distinctly; `/health` stays outside the frozen contract.

    Liveness must answer even when the system is not ready — that is how an
    orchestrator tells a wedged process from a healthy one with a sick
    dependency. So the two are asserted to disagree, not merely to coexist.
    """
    published = _published_rest_routes()
    assert ("GET", "/api/v1/health") in published
    assert not any(path == "/health" for _, path in published)

    async with _client() as client:
        liveness = await client.get("/health")
        readiness = await client.get("/api/v1/health")

    assert liveness.status_code == 200
    assert liveness.json() == {"status": "ok"}

    assert readiness.status_code == 200
    assert readiness.json()["ready"] is False


@pytest.mark.parametrize(
    ("method", "path"),
    sorted(CONTRACT_REST_ROUTES),
)
def test_every_contracted_route_carries_a_summary(method: str, path: str) -> None:
    """Generated clients and the docs page both key off `summary`.

    An unsummarised endpoint arrives in a teammate's editor as an unlabelled
    function. Cheap to require now; impossible to retrofit across five people's
    code later.
    """
    operation = app.openapi()["paths"][path][method.lower()]

    assert operation.get("summary"), f"{method} {path} has no summary"
