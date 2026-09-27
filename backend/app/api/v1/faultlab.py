"""FaultLab: the demo button, and the scenarios it can fire (§15.1)."""

from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, HTTPException, status

from app.api.deps import RuntimeDep, SessionDep
from app.db.repositories.observations import station_exists
from app.faultlab.scenarios import load_scenarios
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
    # Every scenario FaultLab ships, read from the `scenarios.yaml` its suites are
    # built from rather than restated, so the button offers exactly what the
    # benchmarks saw (ADR-0066). A comment, not a docstring: a docstring here
    # would become the route's OpenAPI description and move the frozen contract.
    return FaultScenarioList(scenarios=list(load_scenarios()))


@router.post(
    "/inject",
    response_model=FaultInjectionAck,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Inject a fault into the live stream (the demo button)",
)
async def inject(
    request: FaultInjectionRequest, session: SessionDep, runtime: RuntimeDep
) -> FaultInjectionAck:
    """Fault the running stream's upcoming readings (ADR-0065).

    The refusals are worth more than the happy path here, because the demo
    button that appears to work and does nothing is the worst possible failure
    at a judging table:

    - An unknown station is a 404. "Unknown" means absent from the `stations`
      registry, not from the Day-2 fixtures.
    - No stream to inject into is a 409 — none running, one streaming another
      station, or one with no readings left. A 202 there would acknowledge a
      fault that nothing will ever send.
    - The sealed suites are not reachable from this route at all. §1.1 forbids
      modifying `faultlab/scenarios/test/` once sealed, and an endpoint that can
      fire them is an endpoint that can contaminate the evaluation set. The
      guard lives here rather than in the UI because a UI-only guard is one
      `curl` away from being no guard.
    """
    if not await station_exists(session, request.station_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"unknown station {request.station_id!r}",
        )

    network = runtime.stream
    if network is None or not network.running:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="no stream is running to inject into; enable the stream simulator",
        )
    stream = network.streaming(request.station_id)
    if stream is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"{request.station_id} is not being streamed; "
                "a fault can only be injected into a station being streamed"
            ),
        )

    seed = request.seed if request.seed is not None else DEFAULT_INJECTION_SEED
    duration = (
        timedelta(minutes=request.duration_minutes)
        if request.duration_minutes is not None
        else None
    )
    injected = stream.inject(
        fault_type=request.fault_type,
        variable=request.variable,
        severity=request.severity_band,
        duration=duration,
        seed=seed,
    )
    if injected is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"the stream for {stream.station_id} has no readings left to fault",
        )

    return FaultInjectionAck(
        # The ordinal leads, because it is the only part guaranteed to differ:
        # two injections fired between two stream steps open at the same
        # reading, and with no seed supplied they share the default too, so an
        # id built from the seed, the station and the start instant named them
        # identically. The fault type rides along to make the id readable at a
        # glance; `starts_at` and `seed` remain their own fields on the ack.
        injection_id=(
            f"INJ-{injected.ordinal:04d}-{request.station_id}-{request.fault_type.value}-{seed}"
        ),
        station_id=request.station_id,
        fault_type=request.fault_type,
        severity_band=request.severity_band,
        variable=request.variable,
        starts_at=injected.starts_at,
        ends_at=injected.ends_at,
        seed=seed,
    )
