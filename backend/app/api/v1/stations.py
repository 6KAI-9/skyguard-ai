"""Station routes, including ADR-0008's network-consistency view.

**Declaration order matters in this file.** `/network-consistency` is registered
before `/{id}`, because Starlette matches in declaration order and would
otherwise hand the literal path to the detail handler as a station id. That
failure is invisible in the OpenAPI document - both paths appear - so a test
asserts the behaviour by making a real request rather than trusting this comment
to survive a refactor.

The handlers serve fixtures. They exist so the contract is executable on Day 2
(§15.1); the engine replaces their bodies at P6-P7 without the signatures
moving.
"""

from __future__ import annotations

import statistics
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.api.v1 import fixtures
from app.schemas.common import Variable
from app.schemas.inference import ObservedValues
from app.schemas.stations import (
    DEFAULT_MINIMUM_REPORTING_STATIONS,
    DriftEstimate,
    HealthPoint,
    HistoryPoint,
    NetworkConsistency,
    StationDetail,
    StationDeviation,
    StationHealth,
    StationHistory,
    StationList,
    VariableHealth,
)

router = APIRouter(prefix="/stations", tags=["stations"])

#: Path parameters are declared with `alias="id"` so the URL template stays
#: exactly `{id}` as §15.1 writes it, while the Python parameter keeps a name
#: that does not shadow the `id` builtin.
StationId = Annotated[str, Path(alias="id", description="Station handle, e.g. AWS-042")]

#: Scales the MAD into a consistent estimator of the standard deviation for
#: normally distributed data. Without it the z-scores sit on an arbitrary scale
#: that cannot be compared against anything else in the system.
_MAD_TO_SIGMA = 1.4826


@router.get("", response_model=StationList, summary="List stations with status, health and trust")
async def list_stations() -> StationList:
    return StationList(stations=list(fixtures.STATIONS))


@router.get(
    "/network-consistency",
    response_model=NetworkConsistency,
    summary="Network context view: same-timestamp cross-station deviation (ADR-0008)",
)
async def network_consistency(
    variable: Annotated[Variable, Query()] = Variable.TEMPERATURE,
    minimum_stations: Annotated[int, Query(ge=1)] = DEFAULT_MINIMUM_REPORTING_STATIONS,
    reporting: Annotated[
        int | None,
        Query(
            ge=0,
            description="Test and demo hook: pretend only this many stations reported, "
            "so the insufficient-coverage path can be exercised on demand.",
        ),
    ] = None,
) -> NetworkConsistency:
    """What the neighbours read at the same moment. **Not** spatial interpolation.

    ADR-0008 is explicit that this is a presentation-layer view: it does not
    infer a value anywhere, it is not a sixth evidence channel, and it never
    feeds the fusion. The UI must not let it read as evidence for a verdict.

    Below `minimum_stations`, every `robust_z` is withheld rather than computed.
    A z-score from two stations is a confident-looking number with nothing
    behind it, and ADR-0008 requires the panel to say so.
    """
    readings = dict(fixtures.NETWORK_TEMPERATURES)
    if reporting is not None:
        readings = dict(list(readings.items())[:reporting])

    count = len(readings)

    if count < minimum_stations:
        return NetworkConsistency(
            timestamp=fixtures.FIXTURE_NOW,
            variable=variable,
            reporting_stations=count,
            minimum_stations=minimum_stations,
            sufficient_coverage=False,
            deviations=[
                StationDeviation(station_id=sid, value=value, robust_z=None, reported=True)
                for sid, value in readings.items()
            ],
            note="insufficient network coverage",
        )

    values = list(readings.values())
    median = statistics.median(values)
    # Median absolute deviation - the robust scale ADR-0008's z-score is in.
    mad = statistics.median([abs(v - median) for v in values])
    scale = mad * _MAD_TO_SIGMA

    return NetworkConsistency(
        timestamp=fixtures.FIXTURE_NOW,
        variable=variable,
        reporting_stations=count,
        minimum_stations=minimum_stations,
        sufficient_coverage=True,
        network_median=median,
        network_mad=mad,
        deviations=[
            StationDeviation(
                station_id=sid,
                value=value,
                # A network where every station reads alike has zero scale. The
                # honest answer then is "no station stands out", not a division
                # by zero dressed up as infinity.
                robust_z=((value - median) / scale) if scale > 0 else 0.0,
                reported=True,
            )
            for sid, value in readings.items()
        ],
    )


def _require_station(station_id: str) -> None:
    if station_id not in fixtures.STATIONS_BY_ID:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"unknown station {station_id!r}"
        )


@router.get("/{id}", response_model=StationDetail, summary="Station detail + digital-twin profile")
async def get_station(station_id: StationId) -> StationDetail:
    _require_station(station_id)
    return fixtures.station_detail(fixtures.STATIONS_BY_ID[station_id])


@router.get(
    "/{id}/history",
    response_model=StationHistory,
    summary="Time-window query, downsampled, observed vs expected",
)
async def get_station_history(
    station_id: StationId,
    hours: Annotated[int, Query(ge=1, le=24 * 30)] = 24,
    interval_seconds: Annotated[int, Query(ge=60)] = 3600,
) -> StationHistory:
    """Observed against expected over a window.

    The fixture walks backwards from `FIXTURE_NOW` in fixed steps so the series
    is identical on every call - a chart that renders differently on refresh is
    indistinguishable from a chart with a bug.
    """
    _require_station(station_id)

    end = fixtures.FIXTURE_NOW
    start = end - timedelta(hours=hours)
    step = timedelta(seconds=interval_seconds)
    points: list[HistoryPoint] = []

    cursor = start
    index = 0
    while cursor <= end:
        # A plain deterministic wobble, not a weather model. The engine supplies
        # real expectations from P3; this only has to be stable.
        expected_t = 28.0 + 4.0 * ((index % 24) / 24.0)
        points.append(
            HistoryPoint(
                timestamp=cursor,
                observed=ObservedValues(
                    temperature=expected_t + 0.3, pressure=1006.2, humidity=72.1
                ),
                expected=ObservedValues(temperature=expected_t, pressure=1006.0, humidity=71.0),
                anomaly_score=0.04,
            )
        )
        cursor += step
        index += 1

    return StationHistory(
        station_id=station_id,
        start=start,
        end=end,
        interval_seconds=interval_seconds,
        downsampled_from=len(points),
        points=points,
    )


@router.get(
    "/{id}/health",
    response_model=StationHealth,
    summary="Health series, drift estimate + CI, degradation risk",
)
async def get_station_health(station_id: StationId) -> StationHealth:
    """Per-variable health (§12.3), never a single station number.

    The drift estimate carries `time_to_threshold_hours`, which §20.1 forbids
    presenting as a predicted failure date. It is time to threshold under linear
    continuation, and the confidence interval is what keeps that honest.
    """
    _require_station(station_id)
    station = fixtures.STATIONS_BY_ID[station_id]

    def _at(offset_days: int) -> datetime:
        return fixtures.FIXTURE_NOW - timedelta(days=offset_days)

    return StationHealth(
        station_id=station_id,
        current={
            Variable.TEMPERATURE: VariableHealth(
                health=max(0, station.health - 30),
                drift=DriftEstimate(
                    slope_per_day=0.021,
                    confidence_interval=(0.009, 0.033),
                    time_to_threshold_hours=1680.0,
                ),
                degradation_risk=0.62,
            ),
            Variable.PRESSURE: VariableHealth(health=station.health, degradation_risk=0.08),
            Variable.HUMIDITY: VariableHealth(health=station.health, degradation_risk=0.11),
        },
        series=[
            HealthPoint(
                timestamp=_at(days),
                health_by_variable={
                    Variable.TEMPERATURE: max(0, station.health - 30 + days),
                    Variable.PRESSURE: station.health,
                    Variable.HUMIDITY: station.health,
                },
            )
            for days in range(6, -1, -1)
        ],
        maintenance_recommendation=(
            "Inspect the temperature sensor at the next scheduled visit."
            if station.health < 70
            else None
        ),
    )
