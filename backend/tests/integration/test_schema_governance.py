"""The schema invariant ADR-0005 calls non-negotiable, tested at the storage layer.

> the raw observation table is append-only and never updated. Corrections live in
> a separate `corrections` table referencing the raw row.

This is both good data governance and the direct answer to the judge question
"can we trust your correction?" — the honest answer being "look, the original is
still there, byte for byte."

Enforcing it in application code alone would be a promise. These tests run the
real Alembic migration and then try to break the rule with raw SQL, which is
exactly what an ORM-level guard would fail to stop.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.exc import DatabaseError

from app.db.session import create_sync_engine

BACKEND = Path(__file__).resolve().parents[2]

STATION = "AWS-042"
OBSERVED_AT = datetime(2026, 8, 30, 9, 30, tzinfo=UTC)

INSERT_OBSERVATION = text(
    "INSERT INTO observations "
    "(station_id, observed_at, temperature_c, pressure_hpa, pressure_reference, "
    " relative_humidity_pct, source) "
    "VALUES (:station, :at, :t, :p, :ref, :rh, :src)"
)

#: `raw_value` and `reason_text` arrived in migration `0002` (ADR-0053) because
#: §13.3 names both. `reason_text` is NOT NULL, so omitting it here would make
#: every insert below fail on the column rather than on the rule under test —
#: which is precisely what happened to the orphan-correction test when the
#: migration first landed: it kept passing, on a NOT NULL violation, without
#: ever reaching the foreign key it exists to check.
INSERT_CORRECTION = text(
    "INSERT INTO corrections "
    "(observation_id, variable, raw_value, proposed_value, method, model_version, "
    " confidence, reason_text) "
    "VALUES (:obs, :var, :raw, :value, :method, :version, :confidence, :reason)"
)

INSERT_STATION = text(
    "INSERT INTO stations (id, name, latitude, longitude, elevation_m) "
    "VALUES (:id, :name, :lat, :lon, :elev)"
)


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    """A migrated SQLite database, built the way production is built.

    The migration is run rather than `metadata.create_all()` on purpose: a
    trigger that exists only in the models is a trigger that does not exist.
    """
    database_url = f"sqlite:///{(tmp_path / 'skyguard.db').as_posix()}"
    command.upgrade(_alembic_config(database_url), "head")
    return create_sync_engine(database_url)


def _seed_observation(engine: Engine) -> int:
    """Insert one station and one observation. Returns the observation id."""
    with engine.begin() as conn:
        conn.execute(
            INSERT_STATION,
            {"id": STATION, "name": "Test Station", "lat": 19.09, "lon": 72.87, "elev": 14.0},
        )
        conn.execute(
            INSERT_OBSERVATION,
            {
                "station": STATION,
                "at": OBSERVED_AT,
                "t": 31.8,
                "p": 1006.2,
                "ref": "MSL",
                "rh": 72.1,
                "src": "test",
            },
        )
        return int(
            conn.execute(
                text("SELECT id FROM observations WHERE station_id = :s"), {"s": STATION}
            ).scalar_one()
        )


# ---------------------------------------------------------------------------
# The migration itself
# ---------------------------------------------------------------------------


def test_migration_creates_the_three_core_tables(engine: Engine) -> None:
    with engine.connect() as conn:
        names = {
            row[0]
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))
        }

    assert {"stations", "observations", "corrections"} <= names


def test_downgrade_leaves_no_core_tables_behind(tmp_path: Path) -> None:
    """A migration that cannot be reversed is a migration nobody dares run."""
    database_url = f"sqlite:///{(tmp_path / 'roundtrip.db').as_posix()}"
    config = _alembic_config(database_url)

    command.upgrade(config, "head")
    command.downgrade(config, "base")

    with create_sync_engine(database_url).connect() as conn:
        names = {
            row[0]
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))
        }

    assert not ({"stations", "observations", "corrections"} & names)


# ---------------------------------------------------------------------------
# Append-only, enforced by the database
# ---------------------------------------------------------------------------


def test_a_raw_observation_cannot_be_updated(engine: Engine) -> None:
    observation_id = _seed_observation(engine)

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(
            text("UPDATE observations SET temperature_c = :t WHERE id = :id"),
            {"t": 55.2, "id": observation_id},
        )


def test_a_raw_observation_cannot_be_deleted(engine: Engine) -> None:
    """Append-only means append-only. Deletion is just a slower rewrite."""
    observation_id = _seed_observation(engine)

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("DELETE FROM observations WHERE id = :id"), {"id": observation_id})


def test_the_original_value_survives_a_rejected_update(engine: Engine) -> None:
    observation_id = _seed_observation(engine)

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(
            text("UPDATE observations SET temperature_c = 55.2 WHERE id = :id"),
            {"id": observation_id},
        )

    with engine.connect() as conn:
        temperature = conn.execute(
            text("SELECT temperature_c FROM observations WHERE id = :id"),
            {"id": observation_id},
        ).scalar_one()

    assert temperature == pytest.approx(31.8)


# ---------------------------------------------------------------------------
# Corrections live beside the raw row, never on top of it
# ---------------------------------------------------------------------------


def test_a_correction_records_a_new_value_without_touching_the_raw_row(engine: Engine) -> None:
    observation_id = _seed_observation(engine)

    with engine.begin() as conn:
        conn.execute(
            INSERT_CORRECTION,
            {
                "obs": observation_id,
                "var": "temperature",
                "raw": 31.8,
                "value": 31.7,
                "method": "ensemble_v1",
                "version": "skyguard-temporal-lgbm-0.1.0",
                "confidence": 0.94,
                "reason": "temporal residual exceeded the fitted scale",
            },
        )

    with engine.connect() as conn:
        raw = conn.execute(
            text("SELECT temperature_c FROM observations WHERE id = :id"),
            {"id": observation_id},
        ).scalar_one()
        corrected = conn.execute(
            text("SELECT proposed_value FROM corrections WHERE observation_id = :id"),
            {"id": observation_id},
        ).scalar_one()

    assert raw == pytest.approx(31.8), "the raw reading must be untouched"
    assert corrected == pytest.approx(31.7)


def test_a_correction_cannot_reference_an_observation_that_does_not_exist(engine: Engine) -> None:
    """An orphan correction is a claim about a reading nobody can audit."""
    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(
            INSERT_CORRECTION,
            {
                "obs": 999_999,
                "var": "temperature",
                "raw": 31.8,
                "value": 31.7,
                "method": "ensemble_v1",
                "version": "skyguard-temporal-lgbm-0.1.0",
                "confidence": 0.94,
                "reason": "an orphan correction nothing can audit",
            },
        )


# ---------------------------------------------------------------------------
# TM-16: a duplicate timestamp is rejected, never silently accepted
# ---------------------------------------------------------------------------


def test_the_same_station_cannot_report_twice_for_one_timestamp(engine: Engine) -> None:
    _seed_observation(engine)

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(
            INSERT_OBSERVATION,
            {
                "station": STATION,
                "at": OBSERVED_AT,
                "t": 32.0,
                "p": 1006.0,
                "ref": "MSL",
                "rh": 71.0,
                "src": "test",
            },
        )


def test_two_stations_may_share_a_timestamp(engine: Engine) -> None:
    """Uniqueness is per station, not global — the network reports simultaneously,
    which is the entire premise of the ADR-0008 network-consistency view."""
    _seed_observation(engine)

    with engine.begin() as conn:
        conn.execute(
            INSERT_STATION,
            {"id": "AWS-043", "name": "Neighbour", "lat": 18.5, "lon": 73.85, "elev": 560.0},
        )
        conn.execute(
            INSERT_OBSERVATION,
            {
                "station": "AWS-043",
                "at": OBSERVED_AT,
                "t": 28.4,
                "p": 948.1,
                "ref": "MSL",
                "rh": 55.0,
                "src": "test",
            },
        )

    with engine.connect() as conn:
        count = conn.execute(
            text("SELECT count(*) FROM observations WHERE observed_at = :at"),
            {"at": OBSERVED_AT},
        ).scalar_one()

    assert count == 2
