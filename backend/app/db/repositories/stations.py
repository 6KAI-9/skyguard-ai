"""The station registry: how stations are written, never which ones.

`stations` is the one table here that is **reference data rather than history**,
and it is the reason ADR-0053's append-only triggers stop where they do. A
station's elevation is not an event; correcting a typo in one does not destroy
evidence of anything. So this table may be written normally, and this module is
the only thing that writes it.

**The rows are supplied by the caller, not imported here.** The vendored network
is defined in `scripts/data_acquisition.STATIONS`, where each station's
coordinates were discovered and confirmed against Meteostat's own metadata — and
that is the right place for it, because it is the same list the parquet files in
`data/raw/` were fetched against. But `app` must not import from `scripts`: the
application package is what ships in the container, and a repository that could
only be imported when a sibling directory happened to be on `sys.path` is a
module that fails at container start rather than in a test. So the dependency
runs the other way. `scripts/seed_stations.py` knows which stations; this knows
how to write one.

That also removes the second copy of a latitude that the alternative would have
created — a restated coordinate is a second thing that can be wrong, with no way
to tell which copy the data was actually fetched for.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from sqlalchemy import Engine, text


class StationSpec(Protocol):
    """What this module needs of a station, and nothing more.

    A protocol rather than an import: it is satisfied by
    `data_acquisition.StationSpec` without either module knowing about the
    other, and it states the dependency as a shape instead of a package.
    """

    station_id: str
    meteostat_id: str
    name: str
    latitude: float
    longitude: float
    elevation_m: int
    climate_zone: str


#: Insert only what is missing. `make seed` runs on every container start, so
#: this has to be safe to run against a populated database — and it must not
#: *update*: a station whose coordinates someone corrected by hand is not
#: something a start-up script should silently revert to the spec.
_INSERT = text(
    "INSERT INTO stations (id, name, wmo_id, latitude, longitude, elevation_m, climate_zone) "
    "VALUES (:id, :name, :wmo_id, :latitude, :longitude, :elevation_m, :climate_zone)"
)

_EXISTING = text("SELECT id FROM stations")


def _row(spec: StationSpec) -> dict[str, object]:
    """One spec as the column names the schema uses.

    `meteostat_id` becomes `wmo_id` because that is what it is — the WMO index
    number Meteostat keys on — and the schema names identifiers by the authority
    that issued them rather than by the vendor we happened to fetch through.
    `elevation_m` widens from `int` to the `float` the column holds, so the
    value round-trips as written instead of through SQLite's type affinity.
    """
    return {
        "id": spec.station_id,
        "name": spec.name,
        "wmo_id": spec.meteostat_id,
        "latitude": spec.latitude,
        "longitude": spec.longitude,
        "elevation_m": float(spec.elevation_m),
        "climate_zone": spec.climate_zone,
    }


def seed_stations(engine: Engine, specs: Sequence[StationSpec]) -> int:
    """Insert every station that is not already present. Returns how many landed.

    The count is returned rather than logged because it is the only way a caller
    can tell "seeded a fresh database" from "started against an existing one",
    and those two want different messages. A second run returns 0, which is the
    assertion that makes this safe to wire into a container entrypoint.
    """
    with engine.begin() as connection:
        present = {row[0] for row in connection.execute(_EXISTING)}
        missing = [spec for spec in specs if spec.station_id not in present]

        for spec in missing:
            connection.execute(_INSERT, _row(spec))

    return len(missing)
