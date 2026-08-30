"""FaultLab: the demo button, and the scenarios it can fire (§15.1)."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, status

from app.api.v1 import fixtures
from app.schemas.faultlab import (
    FaultInjectionAck,
    FaultInjectionRequest,
    FaultScenarioList,
)

router = APIRouter(prefix="/faultlab", tags=["faultlab"])

#: Used when a caller does not supply one, so that an injection is always
#: replayable (§9.2) rather than sometimes reproducible and sometimes not.
DEFAULT_INJECTION_SEED = 20260915


@router.get("/scenarios", response_model=FaultScenarioList, summary="Available scenarios")
async def list_scenarios() -> FaultScenarioList:
    return FaultScenarioList(scenarios=list(fixtures.SCENARIOS))


@router.post(
    "/inject",
    response_model=FaultInjectionAck,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Inject a fault into the live stream (the demo button)",
)
async def inject(request: FaultInjectionRequest) -> FaultInjectionAck:
    """Fire a fault at a station.

    Two refusals are worth more than the happy path here:

    - An unknown station is a 404, not a silently ignored request. The demo
      button that appears to work and does nothing is the worst possible
      failure at a judging table.
    - The sealed suites are not reachable from this route at all. §1.1 forbids
      modifying `faultlab/scenarios/test/` once sealed, and an endpoint that can
      fire them is an endpoint that can contaminate the evaluation set. The
      guard lives here rather than in the UI because a UI-only guard is one
      `curl` away from being no guard.
    """
    if request.station_id not in fixtures.STATIONS_BY_ID:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown station {request.station_id!r}",
        )

    seed = request.seed if request.seed is not None else DEFAULT_INJECTION_SEED
    starts_at = fixtures.FIXTURE_NOW
    ends_at = (
        starts_at + timedelta(minutes=request.duration_minutes)
        if request.duration_minutes is not None
        else None
    )

    return FaultInjectionAck(
        injection_id=f"INJ-{seed}-{request.station_id}",
        station_id=request.station_id,
        fault_type=request.fault_type,
        severity_band=request.severity_band,
        variable=request.variable,
        starts_at=starts_at,
        ends_at=ends_at,
        seed=seed,
    )
