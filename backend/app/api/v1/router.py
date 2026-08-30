"""Assembles the v1 contract into one mountable router.

Include order is the route-matching order Starlette will use, and one pair here
is order-sensitive: `stations` registers the literal `/stations/network-
consistency` before its own `/stations/{id}`, so that file must not be split or
reordered without re-reading the note at its top.

`main.py` mounts this router and nothing else under `/api/v1`. Keeping the
mount point in one place is what makes the "no route outside the contract" test
meaningful — a route added anywhere else would have to be added deliberately
rather than by importing something.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import alerts, faultlab, observations, stations, system, ws

API_V1_PREFIX = "/api/v1"

api_router = APIRouter(prefix=API_V1_PREFIX)

api_router.include_router(observations.router)
api_router.include_router(stations.router)
api_router.include_router(alerts.router)
api_router.include_router(faultlab.router)
api_router.include_router(system.router)
api_router.include_router(ws.router)
