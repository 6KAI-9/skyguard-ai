"""Serving records: verdicts, alerts, health series, feedback — and §13.3's trail.

Revision ID: 0002
Revises: 0001
Create Date: 2026-09-20

P7.3. Four new tables, and the two columns §13.3 names that `0001` had nowhere
to put (`raw_value`, `reason_text`).

**The append-only guarantee is widened here, and that is the substance of this
migration rather than a detail of it.** `0001` made `observations` immutable
because ADR-0005 demanded it of the raw reading. §13.3 demands the same of
history in general — *"A human override writes a `feedback` row; it does not
edit history either"* — so every table this migration creates, plus
`corrections`, is given UPDATE and DELETE triggers in the dialect of whichever
backend is running. `corrections.human_decision` is dropped in the same breath:
a nullable decision column can only ever be filled by the UPDATE the rule
forbids, so leaving it would have been publishing a loaded gun beside a sign
asking people not to fire it.

**The trigger helper is duplicated from `0001` rather than imported from it.**
Migrations are a historical record: one that imports a helper from application
code — or from a sibling revision — starts failing the day that code is
refactored, and a migration that cannot be replayed on an empty database is not
a migration. The cost is a few repeated lines; the alternative is a history that
rots.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


#: Portable JSON: `jsonb` where there is one, TEXT-backed JSON on SQLite.
PortableJSON = sa.JSON().with_variant(JSONB, "postgresql")

PrimaryKeyInt = sa.BigInteger().with_variant(sa.Integer, "sqlite")

#: Every table whose rows are history. The list is the point: adding a table to
#: this migration without adding it here would ship a hole in the guarantee.
APPEND_ONLY_TABLES = (
    "corrections",
    "inference_verdicts",
    "alerts",
    "sensor_health",
    "feedback",
)

_MESSAGES = {
    "corrections": "corrections is append-only (13.3): the trail records what we proposed",
    "inference_verdicts": "inference_verdicts is append-only (13.3): re-judge with a new row",
    "alerts": "alerts is append-only (13.3): acknowledgement is a feedback row",
    "sensor_health": "sensor_health is append-only (13.3): a health series is a series",
    "feedback": "feedback is append-only (13.3): a changed mind is a second row",
}

#: The closed sets, as SQL literals. They mirror `Severity`, `GuardVerdict`,
#: `Variable` and `HumanDecision` in `app.schemas.common` and `DegradationRisk`
#: in `app.engine.health`, and are written out rather than imported because a
#: migration must not depend on application code that may be refactored later.
_SEVERITIES = "'NORMAL', 'WATCH', 'SUSPICIOUS', 'CRITICAL'"
_GUARD_VERDICTS = "'SENSOR_FAULT', 'GENUINE_EXTREME', 'INDETERMINATE'"
_VARIABLES = "'temperature', 'pressure', 'humidity'"
_RISKS = "'LOW', 'MEDIUM', 'HIGH'"
_DECISIONS = "'confirmed', 'genuine', 'false_alarm'"


def _create_append_only_triggers(dialect: str, table: str) -> None:
    """Block UPDATE and DELETE on `table` at the database level."""
    message = _MESSAGES[table]

    if dialect == "sqlite":
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {table}_no_{operation.lower()} "
                f"BEFORE {operation} ON {table} "
                f"BEGIN SELECT RAISE(ABORT, '{message}'); END"
            )
    elif dialect == "postgresql":
        op.execute(
            f"CREATE OR REPLACE FUNCTION {table}_append_only() RETURNS trigger AS $$ "
            f"BEGIN RAISE EXCEPTION '{message}'; END; "
            "$$ LANGUAGE plpgsql"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_update_or_delete "
            f"BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION {table}_append_only()"
        )
    else:  # pragma: no cover - only two backends are supported (ADR-0005)
        raise RuntimeError(
            f"No append-only trigger defined for dialect {dialect!r}. "
            f"Refusing to create {table} without the section 13.3 guarantee."
        )


def _drop_append_only_triggers(dialect: str, table: str) -> None:
    if dialect == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_delete")
    elif dialect == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_update_or_delete ON {table}")
        op.execute(f"DROP FUNCTION IF EXISTS {table}_append_only()")


def upgrade() -> None:
    dialect = op.get_bind().dialect.name

    # -----------------------------------------------------------------------
    # Section 13.3's correction row, completed.
    #
    # The `IF EXISTS` drop is a no-op on a fresh chain — `0001` guarded only
    # `observations` — and it is here because SQLite's batch mode alters a
    # table by rewriting it under a new name and copying the rows across. A
    # DELETE trigger attached to the table would abort that copy, so the drop
    # has to precede any future revision that alters a guarded table, and
    # stating it once here is cheaper than rediscovering it then.
    # -----------------------------------------------------------------------
    _drop_append_only_triggers(dialect, "corrections")

    with op.batch_alter_table("corrections") as batch:
        batch.add_column(sa.Column("raw_value", sa.Float(), nullable=True))
        # `server_default` exists for the length of this migration and no
        # longer. A NOT NULL column cannot be added to a table that might hold
        # rows without one; leaving it in place afterwards would let a future
        # insert omit the reason and get an empty string instead of an error.
        batch.add_column(sa.Column("reason_text", sa.Text(), nullable=False, server_default=""))
        batch.alter_column("reason_text", server_default=None)
        batch.drop_column("human_decision")

    # -----------------------------------------------------------------------
    # The verdict: the payload is the record, the columns are its index.
    # -----------------------------------------------------------------------
    op.create_table(
        "inference_verdicts",
        sa.Column("id", PrimaryKeyInt, primary_key=True, autoincrement=True),
        sa.Column(
            "observation_id",
            PrimaryKeyInt,
            sa.ForeignKey("observations.id"),
            nullable=False,
        ),
        sa.Column("station_id", sa.String(16), sa.ForeignKey("stations.id"), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("anomaly_score", sa.Float(), nullable=False),
        sa.Column("calibrated_probability", sa.Float(), nullable=True),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("detection_confidence", sa.Float(), nullable=False),
        sa.Column("guard_g", sa.Float(), nullable=False),
        sa.Column("guard_verdict", sa.String(24), nullable=False),
        sa.Column("root_cause", sa.String(32), nullable=False),
        sa.Column("faulty_variable", sa.String(16), nullable=True),
        sa.Column("root_cause_confidence", sa.Float(), nullable=False),
        sa.Column("trust_observation", sa.Integer(), nullable=False),
        sa.Column("trust_station", sa.Integer(), nullable=False),
        sa.Column("correction_applied", sa.Boolean(), nullable=False),
        sa.Column("payload", PortableJSON, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        # One verdict per observation per bundle: a replay is idempotent, a
        # re-judgement under a new bundle is a new row.
        sa.UniqueConstraint(
            "observation_id", "model_version", name="uq_verdicts_observation_model"
        ),
        sa.CheckConstraint("anomaly_score BETWEEN 0 AND 1", name="ck_verdicts_anomaly_score"),
        sa.CheckConstraint("guard_g BETWEEN 0 AND 1", name="ck_verdicts_guard_g"),
        sa.CheckConstraint(
            "detection_confidence BETWEEN 0 AND 1", name="ck_verdicts_detection_confidence"
        ),
        sa.CheckConstraint(f"severity IN ({_SEVERITIES})", name="ck_verdicts_severity"),
        sa.CheckConstraint(
            f"guard_verdict IN ({_GUARD_VERDICTS})", name="ck_verdicts_guard_verdict"
        ),
        sa.CheckConstraint(
            f"faulty_variable IS NULL OR faulty_variable IN ({_VARIABLES})",
            name="ck_verdicts_faulty_variable",
        ),
        sa.CheckConstraint(
            "trust_observation BETWEEN 0 AND 100", name="ck_verdicts_trust_observation"
        ),
        sa.CheckConstraint("trust_station BETWEEN 0 AND 100", name="ck_verdicts_trust_station"),
    )
    op.create_index("ix_verdicts_observation_id", "inference_verdicts", ["observation_id"])
    op.create_index("ix_verdicts_station_id", "inference_verdicts", ["station_id"])
    op.create_index("ix_verdicts_station_time", "inference_verdicts", ["station_id", "observed_at"])

    # -----------------------------------------------------------------------
    # The alert: what the list filters on, and a pointer to the whole verdict.
    # No `acknowledged`, no `human_decision` — both are feedback rows.
    # -----------------------------------------------------------------------
    op.create_table(
        "alerts",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column(
            "verdict_id",
            PrimaryKeyInt,
            sa.ForeignKey("inference_verdicts.id"),
            nullable=False,
            unique=True,
        ),
        sa.Column("station_id", sa.String(16), sa.ForeignKey("stations.id"), nullable=False),
        sa.Column("raised_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("root_cause", sa.String(32), nullable=False),
        sa.Column("faulty_variable", sa.String(16), nullable=True),
        sa.Column("anomaly_score", sa.Float(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("anomaly_score BETWEEN 0 AND 1", name="ck_alerts_anomaly_score"),
        sa.CheckConstraint(f"severity IN ({_SEVERITIES})", name="ck_alerts_severity"),
        sa.CheckConstraint(
            f"faulty_variable IS NULL OR faulty_variable IN ({_VARIABLES})",
            name="ck_alerts_faulty_variable",
        ),
    )
    op.create_index("ix_alerts_station_id", "alerts", ["station_id"])
    op.create_index("ix_alerts_station_time", "alerts", ["station_id", "raised_at"])
    op.create_index("ix_alerts_severity_time", "alerts", ["severity", "raised_at"])

    # -----------------------------------------------------------------------
    # Section 12.3's health series. Grain: station, variable, instant.
    # -----------------------------------------------------------------------
    op.create_table(
        "sensor_health",
        sa.Column("id", PrimaryKeyInt, primary_key=True, autoincrement=True),
        sa.Column("station_id", sa.String(16), sa.ForeignKey("stations.id"), nullable=False),
        sa.Column("variable", sa.String(16), nullable=False),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("health", sa.Integer(), nullable=False),
        # Null slope is not a zero slope: it means no fit was possible, and
        # section 20.1 forbids presenting the second when we only have the first.
        sa.Column("drift_slope_per_day", sa.Float(), nullable=True),
        sa.Column("drift_ci_low", sa.Float(), nullable=True),
        sa.Column("drift_ci_high", sa.Float(), nullable=True),
        sa.Column("drift_significant", sa.Boolean(), nullable=True),
        sa.Column("degradation_risk", sa.String(8), nullable=False),
        sa.Column("hours_to_threshold", sa.Float(), nullable=True),
        sa.Column("penalties", PortableJSON, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.UniqueConstraint("station_id", "variable", "computed_at", name="uq_sensor_health_grain"),
        sa.CheckConstraint("health BETWEEN 0 AND 100", name="ck_sensor_health_health"),
        sa.CheckConstraint(f"variable IN ({_VARIABLES})", name="ck_sensor_health_variable"),
        sa.CheckConstraint(f"degradation_risk IN ({_RISKS})", name="ck_sensor_health_risk"),
    )
    op.create_index("ix_sensor_health_station_id", "sensor_health", ["station_id"])
    op.create_index(
        "ix_sensor_health_series", "sensor_health", ["station_id", "variable", "computed_at"]
    )

    # -----------------------------------------------------------------------
    # Section 13.3's human override, and section 13.5's training signal.
    # -----------------------------------------------------------------------
    op.create_table(
        "feedback",
        sa.Column("id", PrimaryKeyInt, primary_key=True, autoincrement=True),
        sa.Column("alert_id", sa.String(32), sa.ForeignKey("alerts.id"), nullable=False),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("reviewer", sa.String(64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(f"decision IN ({_DECISIONS})", name="ck_feedback_decision"),
    )
    op.create_index("ix_feedback_alert_id", "feedback", ["alert_id"])
    op.create_index("ix_feedback_alert_time", "feedback", ["alert_id", "created_at"])

    for table in APPEND_ONLY_TABLES:
        _create_append_only_triggers(dialect, table)


def downgrade() -> None:
    dialect = op.get_bind().dialect.name

    for table in APPEND_ONLY_TABLES:
        _drop_append_only_triggers(dialect, table)

    op.drop_index("ix_feedback_alert_time", table_name="feedback")
    op.drop_index("ix_feedback_alert_id", table_name="feedback")
    op.drop_table("feedback")

    op.drop_index("ix_sensor_health_series", table_name="sensor_health")
    op.drop_index("ix_sensor_health_station_id", table_name="sensor_health")
    op.drop_table("sensor_health")

    op.drop_index("ix_alerts_severity_time", table_name="alerts")
    op.drop_index("ix_alerts_station_time", table_name="alerts")
    op.drop_index("ix_alerts_station_id", table_name="alerts")
    op.drop_table("alerts")

    op.drop_index("ix_verdicts_station_time", table_name="inference_verdicts")
    op.drop_index("ix_verdicts_station_id", table_name="inference_verdicts")
    op.drop_index("ix_verdicts_observation_id", table_name="inference_verdicts")
    op.drop_table("inference_verdicts")

    # `corrections` returns to exactly the shape `0001` left it in, including
    # the column P7.3 judged a liability: a downgrade restores the prior
    # revision's schema, it does not preserve this one's opinion of it.
    with op.batch_alter_table("corrections") as batch:
        batch.add_column(sa.Column("human_decision", sa.String(16), nullable=True))
        batch.drop_column("reason_text")
        batch.drop_column("raw_value")
