"""What the serving path writes: verdicts, alerts, health series, feedback.

`models.py` holds the immutable spine — the station, the reading as it arrived,
and the correction proposed beside it. This module holds everything the engine
produces *about* that reading once P7 wired it up, which its docstring said
would arrive by migration at this phase rather than being declared
speculatively at P0.

**One rule governs every table here, and it is ADR-0005's, widened.** ADR-0005
made `observations` append-only because a mutated reading destroys the answer to
"can we trust your correction?". §13.3 extends the same demand to history in
general: *"A human override writes a `feedback` row; it does not edit history
either."* So nothing here is ever UPDATEd. An acknowledgement is a row. A
changed mind is a second row. A re-judgement under a new bundle is a new
verdict beside the old one, which is the only arrangement that can show what
the previous model said and what changed. The triggers that enforce it live in
the migration, not here, for the reason ADR-0005 gave: a rule that lives only
in the ORM is a rule any `psql` session walks straight past.

**Two consequences worth stating before they look like omissions.**

`alerts` has no `acknowledged` column and no `human_decision` column, although
`AlertSummary` in the frozen contract has both. They are *derived* from the
latest `feedback` row rather than stored, because a stored flag can only be
maintained by the UPDATE §13.3 forbids. The contract is unchanged — the API
still answers with both fields — so `make contract-verify` stays green.

`inference_verdicts` stores the whole frozen payload as JSON *and* a dozen
scalar columns beside it. The payload is the record; the columns are an index,
so that "every CRITICAL alert at this station last week" is a query rather than
a scan that deserialises thirty thousand documents. Two representations of one
fact drift unless something checks, so a test asserts the columns agree with
the payload they index.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.models import Base, Observation, PrimaryKeyInt, Station

#: Portable JSON that becomes a real indexable type on the backend that has one.
#: SQLite stores it as TEXT either way; PostgreSQL gets `jsonb`, so a future
#: containment query over a payload does not have to parse every row.
PortableJSON = JSON().with_variant(JSONB, "postgresql")

#: The closed sets, written once. Each is transcribed from the enum that owns
#: it — `Severity`, `GuardVerdict`, `RootCauseType` and `Variable` in
#: `app.schemas.common`, `DegradationRisk` there too since ADR-0057, and
#: `HumanDecision` for the three §13.5 labels. They are repeated here as SQL
#: CHECK constraints rather than imported because a constraint has to be a
#: literal in the migration that creates it: the database must reject a bad row
#: even when the writer never imported our enums.
_SEVERITIES = "'NORMAL', 'WATCH', 'SUSPICIOUS', 'CRITICAL'"
_GUARD_VERDICTS = "'SENSOR_FAULT', 'GENUINE_EXTREME', 'INDETERMINATE'"
_VARIABLES = "'temperature', 'pressure', 'humidity'"
_RISKS = "'LOW', 'MEDIUM', 'HIGH'"
_DECISIONS = "'confirmed', 'genuine', 'false_alarm'"


class InferenceVerdictRecord(Base):
    """One answer the engine gave about one reading. Append-only.

    The unique constraint is on `(observation_id, model_version)`, not on
    `observation_id` alone. Replaying the same window through the same bundle
    must not double the record — that is an idempotence guarantee the stream
    simulator (P7.6) will lean on. But a *new* bundle re-judging an old reading
    is a genuine new fact, and overwriting the old verdict would erase the
    evidence that anything changed.
    """

    __tablename__ = "inference_verdicts"

    id: Mapped[int] = mapped_column(PrimaryKeyInt, primary_key=True, autoincrement=True)
    observation_id: Mapped[int] = mapped_column(ForeignKey("observations.id"), index=True)
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id"), index=True)

    #: Denormalised from the observation so the common query — this station,
    #: this window — never has to join to find out when the reading happened.
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    #: Which bundle produced this. ADR-0049 refuses to load a bundle whose
    #: library environment drifted; this column is how a verdict already
    #: written says which environment it came from.
    model_version: Mapped[str] = mapped_column(String(64))

    anomaly_score: Mapped[float] = mapped_column(Float)
    calibrated_probability: Mapped[float | None] = mapped_column(Float, default=None)
    severity: Mapped[str] = mapped_column(String(16))

    #: The third of §11.1's three numbers that must never be conflated. It is a
    #: column of its own here for the same reason it is a field of its own in
    #: the contract (ADR-0052).
    detection_confidence: Mapped[float] = mapped_column(Float)

    guard_g: Mapped[float] = mapped_column(Float)
    guard_verdict: Mapped[str] = mapped_column(String(24))

    root_cause: Mapped[str] = mapped_column(String(32))

    #: Null when the fault is not attributable to one sensor — COMMUNICATION is
    #: a property of the whole station — and also on an unflagged row, which
    #: asserts nothing at all (ADR-0052).
    faulty_variable: Mapped[str | None] = mapped_column(String(16), default=None)
    root_cause_confidence: Mapped[float] = mapped_column(Float)

    trust_observation: Mapped[int] = mapped_column(Integer)
    trust_station: Mapped[int] = mapped_column(Integer)

    correction_applied: Mapped[bool] = mapped_column(Boolean)

    #: The frozen `InferenceVerdict` exactly as served. This is the record; the
    #: columns above are its index.
    payload: Mapped[dict[str, Any]] = mapped_column(PortableJSON)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    observation: Mapped[Observation] = relationship()
    station: Mapped[Station] = relationship()

    __table_args__ = (
        UniqueConstraint("observation_id", "model_version", name="uq_verdicts_observation_model"),
        Index("ix_verdicts_station_time", "station_id", "observed_at"),
        CheckConstraint("anomaly_score BETWEEN 0 AND 1", name="ck_verdicts_anomaly_score"),
        CheckConstraint("guard_g BETWEEN 0 AND 1", name="ck_verdicts_guard_g"),
        CheckConstraint(
            "detection_confidence BETWEEN 0 AND 1", name="ck_verdicts_detection_confidence"
        ),
        CheckConstraint(f"severity IN ({_SEVERITIES})", name="ck_verdicts_severity"),
        CheckConstraint(f"guard_verdict IN ({_GUARD_VERDICTS})", name="ck_verdicts_guard_verdict"),
        CheckConstraint(
            f"faulty_variable IS NULL OR faulty_variable IN ({_VARIABLES})",
            name="ck_verdicts_faulty_variable",
        ),
        CheckConstraint(
            "trust_observation BETWEEN 0 AND 100", name="ck_verdicts_trust_observation"
        ),
        CheckConstraint("trust_station BETWEEN 0 AND 100", name="ck_verdicts_trust_station"),
    )


class Alert(Base):
    """A verdict the operator is asked to look at. Append-only.

    An alert is *raised from* a verdict and never restates it: the XAI payload,
    the evidence breakdown and the correction all live in the verdict this row
    points at, exactly as `AlertDetail` composes them in the contract. What is
    duplicated here is only what the alert *list* filters on (§15.1), and it is
    duplicated because a list query that had to open every payload to decide
    whether a row is CRITICAL would be the slowest screen in the product.
    """

    __tablename__ = "alerts"

    #: A human-quotable handle — `ALERT-0001` — rather than a bare integer,
    #: because it appears in the UI and in conversation. The contract types it
    #: as a string, so the schema does too.
    id: Mapped[str] = mapped_column(String(32), primary_key=True)

    verdict_id: Mapped[int] = mapped_column(ForeignKey("inference_verdicts.id"), unique=True)
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id"), index=True)

    raised_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    severity: Mapped[str] = mapped_column(String(16))
    root_cause: Mapped[str] = mapped_column(String(32))
    faulty_variable: Mapped[str | None] = mapped_column(String(16), default=None)
    anomaly_score: Mapped[float] = mapped_column(Float)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    verdict: Mapped[InferenceVerdictRecord] = relationship()
    feedback: Mapped[list[Feedback]] = relationship(back_populates="alert")

    __table_args__ = (
        Index("ix_alerts_station_time", "station_id", "raised_at"),
        Index("ix_alerts_severity_time", "severity", "raised_at"),
        CheckConstraint("anomaly_score BETWEEN 0 AND 1", name="ck_alerts_anomaly_score"),
        CheckConstraint(f"severity IN ({_SEVERITIES})", name="ck_alerts_severity"),
        CheckConstraint(
            f"faulty_variable IS NULL OR faulty_variable IN ({_VARIABLES})",
            name="ck_alerts_faulty_variable",
        ),
    )


class AlertClosure(Base):
    """When an alert ended, and how many clean verdicts ended it. Append-only.

    Migration `0003`, ADR-0062. `alerts` cannot carry its own end: a nullable
    `closed_at` there could only be filled by the UPDATE §13.3 forbids. At most
    one closure per alert — a relapse after closure is a new episode and a new
    alert, never a reopened one.
    """

    __tablename__ = "alert_closures"

    id: Mapped[int] = mapped_column(PrimaryKeyInt, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(ForeignKey("alerts.id"), unique=True)

    #: The instant of the verdict that completed the clean run: a reading's
    #: time, so a replay of history closes where it did live.
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    clean_verdicts: Mapped[int] = mapped_column(Integer)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    alert: Mapped[Alert] = relationship()

    __table_args__ = (
        CheckConstraint("clean_verdicts > 0", name="ck_alert_closures_clean_verdicts"),
    )


class SensorHealthSample(Base):
    """One point of §12.3's health series, per station per variable. Append-only.

    §12.3 is explicit that health is *per variable*: a station can have a sound
    thermometer and a failing hygrometer, and a single station-level number
    hides exactly the fact a maintenance crew needs. So the grain here is
    `(station, variable, instant)` and the station-level figure on the grid is
    an aggregate of these rows, never a separate stored truth.

    Revising a past sample is forbidden for a reason peculiar to this table: the
    drift slope and its confidence interval are *fitted across the series*, so
    editing yesterday's point silently rewrites today's degradation outlook.
    """

    __tablename__ = "sensor_health"

    id: Mapped[int] = mapped_column(PrimaryKeyInt, primary_key=True, autoincrement=True)
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id"), index=True)
    variable: Mapped[str] = mapped_column(String(16))
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    health: Mapped[int] = mapped_column(Integer)

    #: Null when the estimator could not fit a slope at all — too few points, or
    #: a window with no variation. A null slope is a different statement from a
    #: slope of zero, and §20.1 forbids presenting the second when we have the
    #: first.
    drift_slope_per_day: Mapped[float | None] = mapped_column(Float, default=None)
    drift_ci_low: Mapped[float | None] = mapped_column(Float, default=None)
    drift_ci_high: Mapped[float | None] = mapped_column(Float, default=None)
    drift_significant: Mapped[bool | None] = mapped_column(Boolean, default=None)

    degradation_risk: Mapped[str] = mapped_column(String(8))

    #: "Time to threshold under linear continuation", never a predicted failure
    #: date (§20.1). Null when no threshold is reachable under continuation.
    hours_to_threshold: Mapped[float | None] = mapped_column(Float, default=None)

    #: §12.3's per-term breakdown of why the health is what it is. Stored so the
    #: maintenance panel can explain a number rather than assert it.
    penalties: Mapped[dict[str, Any]] = mapped_column(PortableJSON)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    station: Mapped[Station] = relationship()

    __table_args__ = (
        UniqueConstraint("station_id", "variable", "computed_at", name="uq_sensor_health_grain"),
        Index("ix_sensor_health_series", "station_id", "variable", "computed_at"),
        CheckConstraint("health BETWEEN 0 AND 100", name="ck_sensor_health_health"),
        CheckConstraint(f"variable IN ({_VARIABLES})", name="ck_sensor_health_variable"),
        CheckConstraint(f"degradation_risk IN ({_RISKS})", name="ck_sensor_health_risk"),
    )


class Feedback(Base):
    """An operator's verdict on our verdict (§13.5). Append-only.

    This is the table §13.3's third sentence calls for, and the reason `alerts`
    carries no mutable state: *"A human override writes a `feedback` row; it
    does not edit history either."* An operator who confirms an alert and later
    decides it was a genuine extreme writes a second row; both survive, and the
    current decision is the most recent one.

    That is not merely tidy. These three labels are the training signal §13.5's
    loop runs on, and "the operator changed their mind at 14:10" is a different
    datum from "the operator said GENUINE" — the first is the one that tells you
    the guard was confusing. An UPDATE would throw it away.
    """

    __tablename__ = "feedback"

    id: Mapped[int] = mapped_column(PrimaryKeyInt, primary_key=True, autoincrement=True)
    alert_id: Mapped[str] = mapped_column(ForeignKey("alerts.id"), index=True)

    #: confirmed | genuine | false_alarm. A closed set, because free text cannot
    #: be counted and "confirmed" versus "genuine" is exactly the distinction
    #: the extreme-event guard is measured on.
    decision: Mapped[str] = mapped_column(String(16))

    #: The reviewer's own record. Deliberately not part of the label.
    note: Mapped[str | None] = mapped_column(Text, default=None)
    reviewer: Mapped[str | None] = mapped_column(String(64), default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    alert: Mapped[Alert] = relationship(back_populates="feedback")

    __table_args__ = (
        Index("ix_feedback_alert_time", "alert_id", "created_at"),
        CheckConstraint(f"decision IN ({_DECISIONS})", name="ck_feedback_decision"),
    )
