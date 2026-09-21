"""Writing down §12.3's health, one row per variable per scored window.

P7.3 built `sensor_health` and nothing wrote it: ingest persisted verdicts and
alerts, while `inference._health_for` computed a whole `HealthReport` per
variable and kept only the number. The station list, the detail route and the
health route all read from this table, so until it had a writer every one of
them could only have answered from a fixture.

**The engine's report is stored as it stated it, with two translations and no
reinterpretation.** Theil-Sen runs over positions on the hourly grid, so the
slope and its interval are per hour and are scaled to the column's per-day unit
here, in one place. A slope the estimator could not fit is stored as null
across all four drift columns: `theil_sen` reports that case with a `(0.0,
0.0)` interval, and copying it would record a confident zero-width interval
around nothing (§20.1).

**The integer is floored, never rounded**, on the same rule as trust
(`engine.trust._to_scale`): a stored 60 must mean health reached 60, because
§12.3's risk rule reads a boundary there.
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import as_utc
from app.engine.health import MAX_HEALTH, HealthReport
from app.schemas.common import DegradationRisk, Variable
from app.schemas.stations import DriftEstimate, HealthPoint, VariableHealth

#: The grid `assess` runs over is hourly (`eval.harness.on_regular_hourly_grid`).
_HOURS_PER_DAY = 24.0

#: Float noise must not floor an exact 60.0 computed as 59.999999999 to 59.
_FLOOR_TOLERANCE = 1e-9

_INSERT_HEALTH = text(
    "INSERT INTO sensor_health (station_id, variable, computed_at, health, "
    "drift_slope_per_day, drift_ci_low, drift_ci_high, drift_significant, "
    "degradation_risk, hours_to_threshold, penalties) "
    "VALUES (:station_id, :variable, :computed_at, :health, :drift_slope_per_day, "
    ":drift_ci_low, :drift_ci_high, :drift_significant, :degradation_risk, "
    ":hours_to_threshold, :penalties)"
)


def health_columns(report: HealthReport) -> dict[str, Any]:
    """The `sensor_health` columns one report fills, keys excluded."""
    drift = report.drift
    fitted = drift.slope is not None
    clamped = min(max(report.health, 0.0), MAX_HEALTH)

    return {
        "health": math.floor(clamped + _FLOOR_TOLERANCE),
        "drift_slope_per_day": drift.slope * _HOURS_PER_DAY if drift.slope is not None else None,
        "drift_ci_low": drift.low * _HOURS_PER_DAY if fitted else None,
        "drift_ci_high": drift.high * _HOURS_PER_DAY if fitted else None,
        "drift_significant": drift.significant if fitted else None,
        "degradation_risk": report.risk.value,
        "hours_to_threshold": report.outlook.hours_to_threshold,
        "penalties": dict(report.penalties),
    }


async def store_health(
    session: AsyncSession,
    *,
    station_id: str,
    computed_at: datetime,
    reports: Mapping[str, HealthReport],
) -> None:
    """Append one row per variable, all stamped with the window's last instant.

    The grain is `(station, variable, computed_at)` and the table is
    append-only: a second write at the same instant collides rather than
    revising a point the drift slope was fitted across.
    """
    for variable, report in reports.items():
        columns = health_columns(report)
        await session.execute(
            _INSERT_HEALTH,
            {
                "station_id": station_id,
                "variable": variable,
                "computed_at": computed_at,
                **columns,
                "penalties": json.dumps(columns["penalties"]),
            },
        )


# ---------------------------------------------------------------------------
# Reading it back (ADR-0061)
# ---------------------------------------------------------------------------

#: How far back the health route's series reaches from the station's latest
#: point. A human decision (ADR-0061): one point is written per scored batch, so
#: an unbounded series grows with the record. Anchored to the record rather than
#: the clock, for the reason ADR-0058 §2 gives history.
SERIES_WINDOW = timedelta(days=7)

_LATEST = text(
    "SELECT h.variable, h.health, h.drift_slope_per_day, h.drift_ci_low, h.drift_ci_high, "
    "h.degradation_risk, h.hours_to_threshold FROM sensor_health h "
    "WHERE h.station_id = :station_id AND h.computed_at = ("
    "  SELECT max(h2.computed_at) FROM sensor_health h2 "
    "  WHERE h2.station_id = h.station_id AND h2.variable = h.variable"
    ")"
)

_LAST_COMPUTED = text("SELECT max(computed_at) FROM sensor_health WHERE station_id = :station_id")

_SERIES = text(
    "SELECT computed_at, variable, health FROM sensor_health "
    "WHERE station_id = :station_id AND computed_at >= :since ORDER BY computed_at, variable"
)


async def latest_health(session: AsyncSession, station_id: str) -> dict[Variable, VariableHealth]:
    """The latest point per variable, as the contract states it. Empty: never assessed.

    `drift` is `None` when the slope was not fitted — the null ADR-0059 §3
    stores — never a zero slope with a zero-width interval.
    """
    return {
        Variable(row.variable): VariableHealth(
            health=int(row.health),
            drift=(
                None
                if row.drift_slope_per_day is None
                else DriftEstimate(
                    slope_per_day=row.drift_slope_per_day,
                    confidence_interval=(row.drift_ci_low, row.drift_ci_high),
                    time_to_threshold_hours=row.hours_to_threshold,
                )
            ),
            degradation_risk=DegradationRisk(row.degradation_risk),
        )
        for row in await session.execute(_LATEST, {"station_id": station_id})
    }


async def health_series(session: AsyncSession, station_id: str) -> list[HealthPoint]:
    """One point per instant over `SERIES_WINDOW` ending at the latest. Empty: never assessed."""
    last = await session.scalar(_LAST_COMPUTED, {"station_id": station_id})
    if last is None:
        return []

    since = as_utc(last) - SERIES_WINDOW
    grouped: dict[datetime, dict[Variable, int]] = defaultdict(dict)
    for row in await session.execute(_SERIES, {"station_id": station_id, "since": since}):
        grouped[as_utc(row.computed_at)][Variable(row.variable)] = int(row.health)

    return [HealthPoint(timestamp=at, health_by_variable=values) for at, values in grouped.items()]
