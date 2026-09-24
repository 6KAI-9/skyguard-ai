"""Ingest: what a station sends us, and the verdicts that come straight back.

§15.1: *"ingest single or batch, returns inference verdicts."* Both shapes go to
one route, so the request body is a list with a length floor of one — a client
sending a single reading sends a one-element list. The alternative, a union of
"object or array", produces a genuinely awkward generated TypeScript type for
every consumer, and every consumer here is a teammate.

`pressure_reference` is required and has no default. §6.5 is emphatic: Meteostat
reports mean-sea-level, and silently mixing STATION and MSL makes every pressure
residual in the system meaningless. A default would let a caller be wrong by
omission, which is the failure mode most likely to survive to Day 17.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field, field_validator

from app.schemas.common import PressureReference
from app.schemas.inference import ContractModel, InferenceVerdict

#: A batch large enough to backfill efficiently, small enough that one request
#: cannot monopolise the event loop. Reported in the 413 body so a client that
#: exceeds it is told the limit rather than left to guess.
MAX_BATCH_SIZE = 1000


class ObservationIn(ContractModel):
    """One raw reading as a station reports it.

    The three values are optional for the same reason they are nullable in the
    database: a dropped variable is a fact about the sensor, and the MISSING and
    COMMUNICATION root causes exist to detect exactly that. A client must be
    able to say "the hygrometer sent nothing" without inventing a number.
    """

    station_id: str
    observed_at: datetime
    temperature_c: float | None = None
    pressure_hpa: float | None = None
    #: Unbounded, as temperature and pressure always were. A broken hygrometer
    #: can report 118 %, and that reading *is* the fault: refusing it at the API
    #: hid gross humidity faults from the detector entirely (a 422, nothing
    #: stored, nothing scored). §10.1's Layer 0 flags it ERRONEOUS instead.
    relative_humidity_pct: float | None = None
    pressure_reference: PressureReference
    source: str = Field(description="meteostat | isd | synthetic | faultlab | simulator")

    @field_validator("observed_at")
    @classmethod
    def _observed_at_is_timezone_aware(cls, value: datetime) -> datetime:
        """§6.5 again, at the boundary where external timestamps actually arrive.

        STATE.md notes that `sqlite3.register_adapter` rejects naive datetimes
        outright rather than guessing. Rejecting here too means the API says no
        with a readable message instead of the persistence layer saying no with
        a stack trace.
        """
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("observed_at must be timezone-aware (ROADMAP §6.5)")
        return value


class IngestRequest(ContractModel):
    """Single or batch — always a list, possibly of length one."""

    observations: list[ObservationIn] = Field(min_length=1, max_length=MAX_BATCH_SIZE)


class RejectedObservation(ContractModel):
    """A row Layer-0 QC refused, and why. Defined before its container so the
    forward reference resolves at class-creation time rather than needing a
    `model_rebuild()` that a future import reshuffle could quietly strand."""

    index: int = Field(ge=0, description="Position in the submitted batch")
    station_id: str
    reason: str


class IngestResponse(ContractModel):
    """One verdict per accepted observation, in the order they were sent.

    `rejected` carries the ones Layer-0 QC refused outright, with the reason.
    Returning them alongside the verdicts rather than failing the whole batch
    means one malformed row in a thousand-row backfill does not discard the
    other 999 — while still making the rejection visible rather than silent.
    """

    verdicts: list[InferenceVerdict]
    accepted: int = Field(ge=0)
    rejected: list[RejectedObservation] = Field(default_factory=list)
