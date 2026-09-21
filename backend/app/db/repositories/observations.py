"""Raw readings: storing one, and reading back the window the engine needs.

Two jobs that look unrelated and are the same job seen from both ends. Ingest
writes a reading; the engine cannot score that reading without the record
around it. So this module owns both the insert and the window query, and the
column renaming that sits between them.

**The names change at this boundary, on purpose.** The schema calls them
`observed_at`, `temperature_c`, `pressure_hpa`, `relative_humidity_pct` —
explicit about units, because §6.5 says a schema that is vague about units is
how a pressure residual becomes meaningless. The engine calls them `time`,
`temperature`, `pressure`, `humidity`, because that is what every channel,
feature and benchmark was written against. Renaming here, once, is cheaper than
either side changing: the alternative is a migration that touches every table
or a rewrite that touches every benchmark, and both would be churn in service of
a naming preference.
"""

from __future__ import annotations

from datetime import datetime

import polars as pl
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.repositories import as_utc

#: The frame every channel, feature and benchmark in this project is written
#: against. `build_features` requires exactly these, so the window query builds
#: them even when it has no rows to fill them with — an empty frame with the
#: wrong columns fails later and further away than one with no rows at all.
ENGINE_COLUMNS = ("station_id", "time", "temperature", "pressure", "humidity")

_INSERT = text(
    "INSERT INTO observations (station_id, observed_at, temperature_c, pressure_hpa, "
    "pressure_reference, relative_humidity_pct, source) "
    "VALUES (:station_id, :observed_at, :temperature_c, :pressure_hpa, "
    ":pressure_reference, :relative_humidity_pct, :source)"
)

_WINDOW = text(
    "SELECT station_id, observed_at, temperature_c, pressure_hpa, relative_humidity_pct "
    "FROM observations "
    "WHERE station_id = :station_id AND observed_at >= :start AND observed_at <= :end "
    "ORDER BY observed_at"
)

_EARLIEST = text("SELECT min(observed_at) FROM observations WHERE station_id = :station_id")


class DuplicateObservationError(Exception):
    """One station reported twice for one instant (TM-16).

    Raised rather than swallowed, and never turned into an UPDATE. ADR-0005
    makes `observations` append-only, so the second reading is not a revision of
    the first — it is a second claim about the same moment, and which one is
    right is not something the ingest path can know.
    """


class UnknownStationError(Exception):
    """A reading for a station the registry has never heard of.

    The foreign key refuses it, and that refusal is kept rather than worked
    around. Inventing a station row from an id in a payload would let a typo
    create a station, and every network-level view would then quietly include it.
    """


async def store_observation(
    session: AsyncSession,
    *,
    station_id: str,
    observed_at: datetime,
    temperature_c: float | None,
    pressure_hpa: float | None,
    relative_humidity_pct: float | None,
    pressure_reference: str,
    source: str,
) -> int:
    """Append one reading and return its id.

    The insert runs in a **savepoint**. One bad row in a thousand-row backfill
    must not poison the transaction carrying the other 999: without the nested
    block, the first `IntegrityError` marks the whole session for rollback and
    every subsequent insert fails with an error about the session rather than
    about the row.
    """
    try:
        async with session.begin_nested():
            await session.execute(
                _INSERT,
                {
                    "station_id": station_id,
                    "observed_at": observed_at,
                    "temperature_c": temperature_c,
                    "pressure_hpa": pressure_hpa,
                    "pressure_reference": pressure_reference,
                    "relative_humidity_pct": relative_humidity_pct,
                    "source": source,
                },
            )
    except IntegrityError as error:
        # Both failures arrive as the same exception type, and the difference
        # matters to the caller: a duplicate is a client replaying itself, an
        # unknown station is a client talking about something that does not
        # exist. The constraint text is the only thing that distinguishes them.
        if _is_foreign_key_failure(error):
            raise UnknownStationError(station_id) from error
        raise DuplicateObservationError(f"{station_id} at {observed_at.isoformat()}") from error

    identifier = await session.scalar(
        text(
            "SELECT id FROM observations WHERE station_id = :station_id "
            "AND observed_at = :observed_at"
        ),
        {"station_id": station_id, "observed_at": observed_at},
    )
    return int(identifier)


def _is_foreign_key_failure(error: IntegrityError) -> bool:
    """Tell a missing station from a repeated timestamp, in either dialect.

    SQLite says `FOREIGN KEY constraint failed`; PostgreSQL names the
    constraint and says `violates foreign key constraint`. Matching on the
    phrase both share is deliberate — matching on the *table* would break the
    day another foreign key is added to this insert.
    """
    return "foreign key" in str(error.orig).lower()


async def earliest_observation(session: AsyncSession, station_id: str) -> datetime | None:
    """When this station's record begins, or None if it has none."""
    value = await session.scalar(_EARLIEST, {"station_id": station_id})
    return None if value is None else as_utc(value)


async def load_window(
    session: AsyncSession, *, station_id: str, start: datetime, end: datetime
) -> pl.DataFrame:
    """One station's readings over `[start, end]`, in the engine's own shape.

    Inclusive at both ends, because the row being scored is the one at `end` and
    excluding it would score the reading before it. Ordered ascending, because
    every shift-based feature is defined by position and a reordered frame makes
    `lag_1h` mean something different on every row without anything failing.
    """
    result = await session.execute(_WINDOW, {"station_id": station_id, "start": start, "end": end})
    rows = result.mappings().all()

    return pl.DataFrame(
        {
            "station_id": [str(row["station_id"]) for row in rows],
            "time": [as_utc(row["observed_at"]) for row in rows],
            "temperature": [_float_or_none(row["temperature_c"]) for row in rows],
            "pressure": [_float_or_none(row["pressure_hpa"]) for row in rows],
            "humidity": [_float_or_none(row["relative_humidity_pct"]) for row in rows],
        },
        schema={
            "station_id": pl.String,
            # Spelled out rather than inferred: an empty window would otherwise
            # give `time` a null dtype, and `on_regular_hourly_grid` would have
            # nothing to build a grid from.
            "time": pl.Datetime(time_unit="us", time_zone="UTC"),
            "temperature": pl.Float64,
            "pressure": pl.Float64,
            "humidity": pl.Float64,
        },
    )


def _float_or_none(value: object) -> float | None:
    """A dropped variable stays dropped. Coercing null to 0.0 here would erase
    exactly the signal MISSING and COMMUNICATION detection depends on."""
    return None if value is None else float(value)  # type: ignore[arg-type]


_STATION_EXISTS = text("SELECT 1 FROM stations WHERE id = :station_id")

_LATEST_OBSERVED = text("SELECT max(observed_at) FROM observations WHERE station_id = :station_id")

#: The reading, plus what the engine last said about it.
#:
#: The verdict is joined by `observation_id` through the **latest** row for that
#: observation, because `(observation_id, model_version)` is unique rather than
#: `observation_id` alone: a new bundle re-judging an old reading writes a second
#: verdict beside the first (ADR-0053 §4). A chart should show the current
#: answer, and an unordered join would show whichever the planner reached first.
_HISTORY = text(
    "SELECT o.observed_at, o.temperature_c, o.pressure_hpa, o.relative_humidity_pct, "
    "v.anomaly_score "
    "FROM observations o "
    "LEFT JOIN inference_verdicts v ON v.id = ("
    "  SELECT v2.id FROM inference_verdicts v2 WHERE v2.observation_id = o.id "
    "  ORDER BY v2.id DESC LIMIT 1"
    ") "
    "WHERE o.station_id = :station_id AND o.observed_at >= :start AND o.observed_at <= :end "
    "ORDER BY o.observed_at"
)


async def station_exists(session: AsyncSession, station_id: str) -> bool:
    """Whether the registry knows this handle.

    Asked of `stations` and not of `observations`: a station that has been
    seeded but has never reported is a real station with an empty chart, and
    answering 404 for it would tell the operator the handle was wrong.
    """
    return await session.scalar(_STATION_EXISTS, {"station_id": station_id}) is not None


async def latest_observed_at(session: AsyncSession, station_id: str) -> datetime | None:
    """The most recent instant this station reported, or None if it never has."""
    value = await session.scalar(_LATEST_OBSERVED, {"station_id": station_id})
    return None if value is None else as_utc(value)


_LATEST_REFERENCE = text(
    "SELECT pressure_reference FROM observations WHERE station_id = :station_id "
    "ORDER BY observed_at DESC LIMIT 1"
)


async def latest_pressure_reference(session: AsyncSession, station_id: str) -> str | None:
    """The reference of the station's latest reading, or None if it never reported.

    Per reading, never per station (ADR-0061): ingest accepts either reference,
    so the latest reading is the only thing that states what a station sends.
    """
    value = await session.scalar(_LATEST_REFERENCE, {"station_id": station_id})
    return None if value is None else str(value)


async def load_history(
    session: AsyncSession, *, station_id: str, start: datetime, end: datetime
) -> list[dict[str, object]]:
    """Every stored reading in `[start, end]`, oldest first, in schema names."""
    result = await session.execute(_HISTORY, {"station_id": station_id, "start": start, "end": end})
    return [
        {
            "observed_at": as_utc(row["observed_at"]),
            "temperature": _float_or_none(row["temperature_c"]),
            "pressure": _float_or_none(row["pressure_hpa"]),
            "humidity": _float_or_none(row["relative_humidity_pct"]),
            "anomaly_score": _float_or_none(row["anomaly_score"]),
        }
        for row in result.mappings().all()
    ]


#: Variable to column. A fixed mapping rather than an f-string: the variable
#: arrives from a query parameter, and building SQL out of it — even one FastAPI
#: has already validated against an enum — puts a user-supplied string into a
#: statement, which is a habit that survives the validation being relaxed.
_VARIABLE_COLUMNS: dict[str, str] = {
    "temperature": "temperature_c",
    "pressure": "pressure_hpa",
    "humidity": "relative_humidity_pct",
}

_NETWORK_LATEST = text("SELECT max(observed_at) FROM observations")


async def load_network_readings(
    session: AsyncSession, *, variable: str
) -> tuple[datetime | None, dict[str, float]]:
    """Every station's reading of one variable at the network's latest instant.

    "The same moment" is taken to be the most recent instant *any* station
    reported, and only readings stamped exactly that instant are returned.
    ADR-0008 is explicit that this view shows what the neighbours read at the
    same moment; widening it to a tolerance window would quietly turn it into a
    comparison of readings taken at different times, which is the thing it is
    not allowed to be.

    Stations that did not report at that instant are simply absent — the caller
    reports how many did, which is how the panel can say the network was quiet
    rather than implying it was unanimous.
    """
    column = _VARIABLE_COLUMNS[variable]

    at = await session.scalar(_NETWORK_LATEST)
    if at is None:
        return None, {}

    result = await session.execute(
        text(
            f"SELECT station_id, {column} AS value FROM observations "
            "WHERE observed_at = :at AND "
            f"{column} IS NOT NULL ORDER BY station_id"
        ),
        {"at": at},
    )
    readings = {str(row["station_id"]): float(row["value"]) for row in result.mappings().all()}
    return as_utc(at), readings
