"""The persistence spine: stations, raw observations, and corrections.

The governing rule is ADR-0005's, and it is why this file is shaped the way it
is: **the raw observation table is append-only and never updated.** A correction
is a new row in `corrections` pointing at the untouched original, not an edit.
That is what makes "can we trust your correction?" answerable by inspection
rather than by assurance.

The append-only guarantee is enforced by database triggers created in the
migration, not here — a rule that lives only in the ORM is a rule any `psql`
session walks straight past.

Only the immutable spine is modelled at P0. Inference verdicts, alerts and
sensor-health series arrive with the phases that produce them (P6, P7), added by
migration rather than declared speculatively now.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

#: SQLite has no distinct BIGINT autoincrement — only INTEGER PRIMARY KEY gets
#: rowid aliasing. Postgres wants a real bigint at 1M+ rows per season.
PrimaryKeyInt = BigInteger().with_variant(Integer, "sqlite")


class Base(DeclarativeBase):
    """Declarative base for every SkyGuard table."""


class Station(Base):
    """An Automatic Weather Station.

    `id` is our internal `AWS-###` handle (ROADMAP §6.5). Real WMO and ICAO
    identifiers are recorded alongside rather than used as the key, so a station
    that lacks one — or reports under two — does not break the schema.
    """

    __tablename__ = "stations"

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    wmo_id: Mapped[str | None] = mapped_column(String(16), default=None)
    icao_id: Mapped[str | None] = mapped_column(String(8), default=None)

    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    elevation_m: Mapped[float] = mapped_column(Float)

    #: Coastal humid, inland arid, high altitude, monsoon-heavy (§6.2). Free text
    #: at P0; it becomes an enum once the vendored set is fixed at P1.
    climate_zone: Mapped[str | None] = mapped_column(String(32), default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    observations: Mapped[list[Observation]] = relationship(back_populates="station")

    __table_args__ = (
        CheckConstraint("latitude BETWEEN -90 AND 90", name="ck_stations_latitude"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_stations_longitude"),
    )


class Observation(Base):
    """One raw reading. **Append-only — never updated, never deleted.**

    Values are nullable because a real station drops variables: a missing
    temperature is a fact about the sensor, and coercing it to a number here
    would destroy the very signal that Layer 0 QC and the MISSING /
    COMMUNICATION root causes exist to detect.
    """

    __tablename__ = "observations"

    id: Mapped[int] = mapped_column(PrimaryKeyInt, primary_key=True, autoincrement=True)
    station_id: Mapped[str] = mapped_column(ForeignKey("stations.id"), index=True)

    #: Timezone-aware UTC, always. Stored UTC, displayed IST (§6.5).
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    temperature_c: Mapped[float | None] = mapped_column(Float, default=None)
    pressure_hpa: Mapped[float | None] = mapped_column(Float, default=None)

    #: STATION or MSL. §6.5 insists this is explicit in every schema: Meteostat
    #: reports mean-sea-level, and silently mixing the two makes every pressure
    #: residual meaningless.
    pressure_reference: Mapped[str] = mapped_column(String(8))

    relative_humidity_pct: Mapped[float | None] = mapped_column(Float, default=None)

    #: Which acquisition path produced this row — meteostat, isd, synthetic,
    #: faultlab, simulator. Needed to answer "was this real data?" per row.
    source: Mapped[str] = mapped_column(String(32))

    ingested_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    station: Mapped[Station] = relationship(back_populates="observations")
    corrections: Mapped[list[Correction]] = relationship(back_populates="observation")

    __table_args__ = (
        # TM-16: a station reporting twice for one instant is a duplicate, and it
        # is rejected here rather than deduplicated later by guesswork.
        UniqueConstraint("station_id", "observed_at", name="uq_observations_station_time"),
        # Every query in this system is "this station, this window".
        Index("ix_observations_station_time", "station_id", "observed_at"),
        CheckConstraint(
            "pressure_reference IN ('STATION', 'MSL')",
            name="ck_observations_pressure_reference",
        ),
    )


class Correction(Base):
    """A proposed replacement value for one variable of one raw observation.

    Never applied in place. The raw row stays exactly as the station sent it, and
    this table is the audit log of everything we came to think about it —
    including the human verdict, when a person gave one.
    """

    __tablename__ = "corrections"

    id: Mapped[int] = mapped_column(PrimaryKeyInt, primary_key=True, autoincrement=True)
    observation_id: Mapped[int] = mapped_column(ForeignKey("observations.id"), index=True)

    #: temperature | pressure | humidity — which variable this corrects.
    variable: Mapped[str] = mapped_column(String(16))
    proposed_value: Mapped[float] = mapped_column(Float)

    method: Mapped[str] = mapped_column(String(64))
    model_version: Mapped[str] = mapped_column(String(64))

    #: Correction confidence. Kept distinct from the anomaly score and from
    #: detection confidence — §11.1 forbids conflating the three.
    confidence: Mapped[float] = mapped_column(Float)

    #: Prediction interval. A correction without one is a point estimate
    #: pretending to be a measurement.
    pi_lower: Mapped[float | None] = mapped_column(Float, default=None)
    pi_upper: Mapped[float | None] = mapped_column(Float, default=None)

    #: accepted | rejected | flagged_genuine, or NULL while awaiting review.
    #: Low-confidence corrections are routed here rather than auto-applied.
    human_decision: Mapped[str | None] = mapped_column(String(16), default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    observation: Mapped[Observation] = relationship(back_populates="corrections")

    __table_args__ = (
        CheckConstraint(
            "variable IN ('temperature', 'pressure', 'humidity')",
            name="ck_corrections_variable",
        ),
        CheckConstraint("confidence BETWEEN 0 AND 1", name="ck_corrections_confidence"),
    )
