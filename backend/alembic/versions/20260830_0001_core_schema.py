"""Core schema: stations, append-only observations, corrections.

Revision ID: 0001
Revises:
Create Date: 2026-08-30

The append-only rule of ADR-0005 is enforced here, by trigger, rather than in
the ORM. A rule that lives in application code protects only the callers who go
through that code; the raw observation table has to be immutable to *everyone*,
including a maintenance script and a curious `psql` session, or the answer to
"can we trust your correction?" degrades from a demonstration to a promise.

Both supported backends get the guarantee, written in their own dialect:
SQLite via RAISE(ABORT), PostgreSQL via a trigger function.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


_APPEND_ONLY_MESSAGE = "observations is append-only (ADR-0005): write a correction instead"


def _create_append_only_triggers(dialect: str) -> None:
    """Block UPDATE and DELETE on `observations` at the database level."""
    if dialect == "sqlite":
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER observations_no_{operation.lower()} "
                f"BEFORE {operation} ON observations "
                f"BEGIN SELECT RAISE(ABORT, '{_APPEND_ONLY_MESSAGE}'); END"
            )
    elif dialect == "postgresql":
        op.execute(
            "CREATE OR REPLACE FUNCTION observations_append_only() RETURNS trigger AS $$ "
            f"BEGIN RAISE EXCEPTION '{_APPEND_ONLY_MESSAGE}'; END; "
            "$$ LANGUAGE plpgsql"
        )
        op.execute(
            "CREATE TRIGGER observations_no_update_or_delete "
            "BEFORE UPDATE OR DELETE ON observations "
            "FOR EACH ROW EXECUTE FUNCTION observations_append_only()"
        )
    else:  # pragma: no cover - only two backends are supported (ADR-0005)
        raise RuntimeError(
            f"No append-only trigger defined for dialect {dialect!r}. "
            "Refusing to create an observations table without the ADR-0005 guarantee."
        )


def _drop_append_only_triggers(dialect: str) -> None:
    if dialect == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS observations_no_update")
        op.execute("DROP TRIGGER IF EXISTS observations_no_delete")
    elif dialect == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS observations_no_update_or_delete ON observations")
        op.execute("DROP FUNCTION IF EXISTS observations_append_only()")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    op.create_table(
        "stations",
        sa.Column("id", sa.String(16), primary_key=True),
        sa.Column("name", sa.String(128), nullable=False),
        sa.Column("wmo_id", sa.String(16), nullable=True),
        sa.Column("icao_id", sa.String(8), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("elevation_m", sa.Float(), nullable=False),
        sa.Column("climate_zone", sa.String(32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_stations_latitude"),
        sa.CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_stations_longitude"),
    )

    op.create_table(
        "observations",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer, "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column("station_id", sa.String(16), sa.ForeignKey("stations.id"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        # Nullable on purpose: a dropped variable is a fact about the sensor, and
        # substituting a number here would erase what Layer 0 QC exists to find.
        sa.Column("temperature_c", sa.Float(), nullable=True),
        sa.Column("pressure_hpa", sa.Float(), nullable=True),
        sa.Column("pressure_reference", sa.String(8), nullable=False),
        sa.Column("relative_humidity_pct", sa.Float(), nullable=True),
        sa.Column("source", sa.String(32), nullable=False),
        sa.Column(
            "ingested_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        # TM-16: one station, one instant, one reading.
        sa.UniqueConstraint("station_id", "observed_at", name="uq_observations_station_time"),
        sa.CheckConstraint(
            "pressure_reference IN ('STATION', 'MSL')",
            name="ck_observations_pressure_reference",
        ),
    )
    op.create_index("ix_observations_station_id", "observations", ["station_id"])
    op.create_index("ix_observations_station_time", "observations", ["station_id", "observed_at"])

    _create_append_only_triggers(dialect)

    op.create_table(
        "corrections",
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer, "sqlite"),
            primary_key=True,
            autoincrement=True,
        ),
        sa.Column(
            "observation_id",
            sa.BigInteger().with_variant(sa.Integer, "sqlite"),
            sa.ForeignKey("observations.id"),
            nullable=False,
        ),
        sa.Column("variable", sa.String(16), nullable=False),
        sa.Column("proposed_value", sa.Float(), nullable=False),
        sa.Column("method", sa.String(64), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("pi_lower", sa.Float(), nullable=True),
        sa.Column("pi_upper", sa.Float(), nullable=True),
        sa.Column("human_decision", sa.String(16), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "variable IN ('temperature', 'pressure', 'humidity')",
            name="ck_corrections_variable",
        ),
        sa.CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_corrections_confidence"),
    )
    op.create_index("ix_corrections_observation_id", "corrections", ["observation_id"])


def downgrade() -> None:
    dialect = op.get_bind().dialect.name

    op.drop_index("ix_corrections_observation_id", table_name="corrections")
    op.drop_table("corrections")

    # Triggers first: on PostgreSQL the function outlives the table it guarded,
    # and a later upgrade would then collide with the leftover.
    _drop_append_only_triggers(dialect)

    op.drop_index("ix_observations_station_time", table_name="observations")
    op.drop_index("ix_observations_station_id", table_name="observations")
    op.drop_table("observations")

    op.drop_table("stations")
