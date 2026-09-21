"""One row of the Command Centre grid per station, read from what was written.

Every figure on a `StationSummary` has a source table, and **each is null when
its source holds nothing for that station** (ADR-0060). A station can be seeded
and silent, or reporting and never scored — ingest stores readings it refuses to
score — and neither state is NORMAL, 100 or 100. The Day-2 fixture filled all
three for every station, which is exactly the quiet, plausible answer P7.4c's
note says a read route must not be able to give.

- **status, trust** — the station's latest verdict: newest instant first, then
  newest row, the tie-break history already uses (ADR-0058 §3) for a reading a
  second bundle re-judged.
- **health** — the latest `sensor_health` point per variable, then the
  **minimum** across variables (ADR-0060). §12.3 is per variable precisely so a
  dying hygrometer is not hidden by two sound instruments; a mean would hide it
  on the one screen meant to show it.
- **last_reported_at** — the latest stored reading.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import as_utc
from app.schemas.common import Severity
from app.schemas.stations import StationSummary

_SUMMARY = (
    "SELECT s.id, s.name, s.latitude, s.longitude, s.elevation_m, s.climate_zone, "
    "(SELECT max(o.observed_at) FROM observations o WHERE o.station_id = s.id) "
    "  AS last_reported_at, "
    "v.severity, v.trust_station "
    "FROM stations s "
    "LEFT JOIN inference_verdicts v ON v.id = ("
    "  SELECT v2.id FROM inference_verdicts v2 WHERE v2.station_id = s.id "
    "  ORDER BY v2.observed_at DESC, v2.id DESC LIMIT 1"
    ") "
)
_STATIONS = text(_SUMMARY + "ORDER BY s.id")
_STATION = text(_SUMMARY + "WHERE s.id = :station_id")

#: Latest point per (station, variable), then the worst of those per station.
_WORST_HEALTH = text(
    "SELECT h.station_id, min(h.health) AS health FROM sensor_health h "
    "WHERE h.computed_at = ("
    "  SELECT max(h2.computed_at) FROM sensor_health h2 "
    "  WHERE h2.station_id = h.station_id AND h2.variable = h.variable"
    ") "
    "GROUP BY h.station_id"
)


async def list_station_summaries(session: AsyncSession) -> list[StationSummary]:
    """Every registered station, in handle order, with what the record says of it."""
    health = await _worst_health(session)
    return [_summary(row, health) for row in await session.execute(_STATIONS)]


async def station_summary(session: AsyncSession, station_id: str) -> StationSummary | None:
    """One station's grid row, or `None` when the registry does not know the handle."""
    row = (await session.execute(_STATION, {"station_id": station_id})).one_or_none()
    return None if row is None else _summary(row, await _worst_health(session))


async def _worst_health(session: AsyncSession) -> dict[str, int]:
    return {row.station_id: int(row.health) for row in await session.execute(_WORST_HEALTH)}


def _summary(row: Any, health: dict[str, int]) -> StationSummary:
    return StationSummary(
        id=row.id,
        name=row.name,
        latitude=row.latitude,
        longitude=row.longitude,
        elevation_m=row.elevation_m,
        climate_zone=row.climate_zone,
        status=None if row.severity is None else Severity(row.severity),
        health=health.get(row.id),
        trust=None if row.trust_station is None else int(row.trust_station),
        last_reported_at=(None if row.last_reported_at is None else as_utc(row.last_reported_at)),
    )
