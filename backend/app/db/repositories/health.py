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
from collections.abc import Mapping
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.health import MAX_HEALTH, HealthReport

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
