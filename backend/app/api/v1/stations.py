"""Station routes, including ADR-0008's network-consistency view.

**Declaration order matters in this file.** `/network-consistency` is registered
before `/{id}`, because Starlette matches in declaration order and would
otherwise hand the literal path to the detail handler as a station id. That
failure is invisible in the OpenAPI document - both paths appear - so a test
asserts the behaviour by making a real request rather than trusting this comment
to survive a refactor.

Every handler here reads the record. They were Day-2 fixtures so the contract
was executable before the engine existed (§15.1); P7.4c-2 replaced their bodies
(ADR-0058, ADR-0060, ADR-0061). A figure with no source is null or empty, never
a default.
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Query, status

from app.api.deps import RuntimeDep, SessionDep
from app.api.v1.station_views import maintenance_recommendation, twin_profile
from app.db.repositories import health as health_repository
from app.db.repositories import observations as observation_repository
from app.db.repositories.station_summaries import list_station_summaries, station_summary
from app.schemas.common import PressureReference, Variable
from app.schemas.inference import ObservedValues
from app.schemas.stations import (
    DEFAULT_MINIMUM_REPORTING_STATIONS,
    HistoryPoint,
    NetworkConsistency,
    StationDetail,
    StationDeviation,
    StationHealth,
    StationHistory,
    StationList,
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
async def list_stations(session: SessionDep) -> StationList:
    """The registry, with each figure read from what was written (ADR-0060).

    A station nothing has assessed is listed with null status, health and
    trust — never dropped, which would make a quiet network look empty, and
    never defaulted, which would make it look healthy.
    """
    return StationList(stations=await list_station_summaries(session))


@router.get(
    "/network-consistency",
    response_model=NetworkConsistency,
    summary="Network context view: same-timestamp cross-station deviation (ADR-0008)",
)
async def network_consistency(
    session: SessionDep,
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
    at, readings = await observation_repository.load_network_readings(
        session, variable=variable.value
    )
    if reporting is not None:
        readings = dict(list(readings.items())[:reporting])

    # A network that has never reported has no instant to report at. The field
    # is required by the contract, so the request instant stands in — and
    # `reporting_stations: 0` beside it is what actually carries the meaning.
    timestamp = at if at is not None else datetime.now(UTC)
    count = len(readings)

    if count < minimum_stations:
        return NetworkConsistency(
            timestamp=timestamp,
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
        timestamp=timestamp,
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


def _downsampled(rows: list[dict[str, object]], interval_seconds: int) -> list[dict[str, object]]:
    """The first reading of each interval-wide bucket.

    **Buckets are anchored at the first row in the window, not at `start`.**
    Anchoring at `start` would make the boundaries depend on `hours`, so asking
    for 24 hours and 48 hours of the same data would return two different sets
    of points for the overlapping region — the chart would change shape for a
    reason that has nothing to do with the readings.

    "First of each bucket" is picked over "last" or "mean" because it is the
    only one of the three that returns a value the station actually reported at
    the timestamp reported beside it. A bucket mean is a number nobody measured,
    at an instant nobody observed.
    """
    if not rows:
        return []

    first = rows[0]["observed_at"]
    kept: list[dict[str, object]] = []
    seen: set[int] = set()

    for row in rows:
        elapsed = (row["observed_at"] - first).total_seconds()  # type: ignore[operator]
        bucket = int(elapsed // interval_seconds)
        if bucket not in seen:
            seen.add(bucket)
            kept.append(row)

    return kept


def _unknown(station_id: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND, detail=f"unknown station {station_id!r}"
    )


@router.get("/{id}", response_model=StationDetail, summary="Station detail + digital-twin profile")
async def get_station(
    station_id: StationId, session: SessionDep, runtime: RuntimeDep
) -> StationDetail:
    """The grid row, the twin, and per-variable health (ADR-0061).

    A station that never reported has no pressure reference; one never assessed
    has an empty `health_by_variable`. Neither is filled in.
    """
    summary = await station_summary(session, station_id)
    if summary is None:
        raise _unknown(station_id)

    reference = await observation_repository.latest_pressure_reference(session, station_id)
    current = await health_repository.latest_health(session, station_id)
    return StationDetail(
        station=summary,
        pressure_reference=None if reference is None else PressureReference(reference),
        profile=twin_profile(runtime, station_id),
        health_by_variable={variable: point.health for variable, point in current.items()},
    )


@router.get(
    "/{id}/history",
    response_model=StationHistory,
    summary="Time-window query, downsampled, observed vs expected",
)
async def get_station_history(
    station_id: StationId,
    session: SessionDep,
    hours: Annotated[int, Query(ge=1, le=24 * 30)] = 24,
    interval_seconds: Annotated[int, Query(ge=60)] = 3600,
) -> StationHistory:
    """Observed against expected over a window, from the stored record.

    **The window ends at the station's own latest reading, not at `now`.** The
    demo runs on vendored historical data with no live feed (§3), so a window
    anchored to the wall clock would render an empty chart on a database full of
    readings — and would render a *different* empty chart every time it was
    asked. Anchoring to the record makes the route answer the question the
    operator is actually asking: show me this station's last `hours` of data.

    A station that has been seeded but has never reported is not an error. It
    gets an empty series anchored at the request instant, because there is no
    record to anchor to.
    """
    if not await observation_repository.station_exists(session, station_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=f"unknown station {station_id!r}"
        )

    end = await observation_repository.latest_observed_at(session, station_id)
    if end is None:
        now = datetime.now(UTC)
        return StationHistory(
            station_id=station_id,
            start=now - timedelta(hours=hours),
            end=now,
            interval_seconds=interval_seconds,
            downsampled_from=0,
            points=[],
        )

    start = end - timedelta(hours=hours)
    rows = await observation_repository.load_history(
        session, station_id=station_id, start=start, end=end
    )

    points = [
        HistoryPoint(
            timestamp=row["observed_at"],  # type: ignore[arg-type]
            observed=ObservedValues(
                temperature=row["temperature"],  # type: ignore[arg-type]
                pressure=row["pressure"],  # type: ignore[arg-type]
                humidity=row["humidity"],  # type: ignore[arg-type]
            ),
            # Left empty, deliberately, and not filled with a plausible curve.
            # The mock emitted a generated expectation here and every chart drawn
            # against it showed the system tracking its own prediction. The only
            # per-row expectation this system persists is the corrector's, and it
            # exists only for rows a correction was applied to; a dense
            # "expected" needs the temporal forecast stored alongside health,
            # which is the same gap ADR-0056 section 7 records.
            expected=ObservedValues(),
            anomaly_score=row["anomaly_score"],  # type: ignore[arg-type]
        )
        for row in _downsampled(rows, interval_seconds)
    ]

    return StationHistory(
        station_id=station_id,
        start=start,
        end=end,
        interval_seconds=interval_seconds,
        downsampled_from=len(rows),
        points=points,
    )


@router.get(
    "/{id}/health",
    response_model=StationHealth,
    summary="Health series, drift estimate + CI, degradation risk",
)
async def get_station_health(station_id: StationId, session: SessionDep) -> StationHealth:
    """Per-variable health (§12.3), never a single station number.

    The drift estimate carries `time_to_threshold_hours`, which §20.1 forbids
    presenting as a predicted failure date. It is time to threshold under linear
    continuation, and the confidence interval is what keeps that honest.

    A station never assessed answers 200 with an empty `current` and `series`
    (ADR-0061): it exists, and nothing has been said about it yet.
    """
    if not await observation_repository.station_exists(session, station_id):
        raise _unknown(station_id)

    current = await health_repository.latest_health(session, station_id)
    return StationHealth(
        station_id=station_id,
        current=current,
        series=await health_repository.health_series(session, station_id),
        maintenance_recommendation=maintenance_recommendation(current),
    )
