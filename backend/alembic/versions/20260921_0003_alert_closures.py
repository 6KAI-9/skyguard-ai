"""Alert closures: an alert ends by a row, never by an UPDATE.

Revision ID: 0003
Revises: 0002
Create Date: 2026-09-21

P7.5 (ADR-0062). §16.1's matrix row "sensor recovers after fault window: health
recovers, alert closes" needs an alert to have an end. `alerts` is append-only
(§13.3), so the end cannot be a column on it: a nullable `closed_at` could only
ever be filled by the UPDATE the trigger forbids. It is a row here instead — one
per alert at most, recording when the alert closed and how many clean verdicts
closed it — and this table is append-only too, because a closure is history.

**The trigger helper is duplicated from `0002` rather than imported**, for the
reason `0002` gives: a migration that imports from a sibling revision stops
replaying the day that revision is edited.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

_TABLE = "alert_closures"
_MESSAGE = "alert_closures is append-only (13.3): a closure is history"


def _create_append_only_triggers(dialect: str) -> None:
    if dialect == "sqlite":
        for operation in ("UPDATE", "DELETE"):
            op.execute(
                f"CREATE TRIGGER {_TABLE}_no_{operation.lower()} "
                f"BEFORE {operation} ON {_TABLE} "
                f"BEGIN SELECT RAISE(ABORT, '{_MESSAGE}'); END"
            )
    elif dialect == "postgresql":
        op.execute(
            f"CREATE OR REPLACE FUNCTION {_TABLE}_append_only() RETURNS trigger AS $$ "
            f"BEGIN RAISE EXCEPTION '{_MESSAGE}'; END; "
            "$$ LANGUAGE plpgsql"
        )
        op.execute(
            f"CREATE TRIGGER {_TABLE}_no_update_or_delete "
            f"BEFORE UPDATE OR DELETE ON {_TABLE} "
            f"FOR EACH ROW EXECUTE FUNCTION {_TABLE}_append_only()"
        )
    else:  # pragma: no cover - only two backends are supported (ADR-0005)
        raise RuntimeError(
            f"No append-only trigger defined for dialect {dialect!r}. "
            f"Refusing to create {_TABLE} without the section 13.3 guarantee."
        )


def _drop_append_only_triggers(dialect: str) -> None:
    if dialect == "sqlite":
        op.execute(f"DROP TRIGGER IF EXISTS {_TABLE}_no_update")
        op.execute(f"DROP TRIGGER IF EXISTS {_TABLE}_no_delete")
    elif dialect == "postgresql":
        op.execute(f"DROP TRIGGER IF EXISTS {_TABLE}_no_update_or_delete ON {_TABLE}")
        op.execute(f"DROP FUNCTION IF EXISTS {_TABLE}_append_only()")


def upgrade() -> None:
    op.create_table(
        _TABLE,
        sa.Column("id", sa.BigInteger().with_variant(sa.Integer, "sqlite"), primary_key=True),
        # Unique: an alert closes once. A relapse after closure is a new
        # episode and a new alert, never a reopened one (ADR-0062).
        sa.Column(
            "alert_id", sa.String(32), sa.ForeignKey("alerts.id"), nullable=False, unique=True
        ),
        # The instant of the verdict that completed the clean run — a reading's
        # time, not the wall clock, so replaying history closes at the same
        # instants it did live.
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("clean_verdicts", sa.Integer, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("clean_verdicts > 0", name="ck_alert_closures_clean_verdicts"),
    )
    _create_append_only_triggers(op.get_bind().dialect.name)


def downgrade() -> None:
    _drop_append_only_triggers(op.get_bind().dialect.name)
    op.drop_table(_TABLE)
