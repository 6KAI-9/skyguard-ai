"""The inference verdict — §15.1's central payload, and the thing the whole system produces.

§15.1 calls this out specifically: *"this is what the whole system produces — get
it right on Day 2."* Everything else in the contract is a container for it.

Three properties are enforced here rather than left to the engine, because they
are contract-level promises the frontend is entitled to rely on:

1. **Channel contributions sum to 1.** A CLAUDE.md testing invariant. The
   dashboard renders them as a stacked bar; contributions that sum to 0.87 draw
   a bar with a silent hole in it.
2. **Severity agrees with the score's §11.1 band.** §11.1 forbids conflating the
   three numbers it keeps separate; a payload whose severity disagrees with its
   own score is that conflation happening in transit.
3. **Timestamps are timezone-aware.** §6.5. A naive datetime here is a five-and-
   a-half-hour error waiting to be displayed in IST.

A correction is *described* here, never *applied*: the raw observation is
immutable (ADR-0005), so `correction.value` is a proposal carrying its own
interval and confidence, and the original reading stays in `observed`.
"""

from __future__ import annotations

import math
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.common import (
    EvidenceChannel,
    GuardVerdict,
    QCFlag,
    RootCauseType,
    Severity,
    Variable,
    severity_for,
    severity_for_score,
)

#: Contributions are floats; they will not sum to exactly 1.0 in binary. This is
#: a rendering tolerance, not a modelling one — anything looser would let a real
#: normalisation bug through.
_CONTRIBUTION_SUM_TOLERANCE = 1e-6


class ContractModel(BaseModel):
    """Base for every frozen-contract model: unknown fields are an error.

    `extra="forbid"` is the point of a freeze. Silently accepting a field nobody
    declared is how a contract erodes without any commit ever recording that it
    did.
    """

    model_config = ConfigDict(extra="forbid")


class ObservedValues(ContractModel):
    """The reading exactly as the station sent it. Never modified (ADR-0005).

    All three are optional because a real station drops variables, and a missing
    temperature is a *fact about the sensor* that MISSING and COMMUNICATION
    root-cause detection depends on. Coercing it to a number would destroy the
    signal.
    """

    temperature: float | None = Field(default=None, description="°C")
    pressure: float | None = Field(default=None, description="hPa")
    humidity: float | None = Field(default=None, description="% RH")


class DerivedValues(ContractModel):
    """Quantities computed from the measured three (§2). Never measured directly."""

    dew_point: float | None = Field(default=None, description="Td, °C")
    vapour_pressure: float | None = Field(default=None, description="e, hPa")
    #: §15.1's example payload shows only `dew_point` and `vapour_pressure`, but
    #: CLAUDE.md's locked scope names three derived quantities (Td, e, e_s), and
    #: the coherence narrative in §10.4 is written in terms of e against e_s.
    #: Optional, so §15.1's example still validates unchanged.
    saturation_vapour_pressure: float | None = Field(default=None, description="e_s, hPa")


class QCFlags(ContractModel):
    """Layer-0 verdict per variable (§10.4)."""

    temperature: QCFlag = QCFlag.GOOD
    pressure: QCFlag = QCFlag.GOOD
    humidity: QCFlag = QCFlag.GOOD


class EvidenceScores(ContractModel):
    """The six channel scores that fusion consumes (§11.1; F by ADR-0088). Each in [0, 1].

    A channel that was silent on the row is sent as 0.0, the existing convention:
    `detection_confidence` is where silence is reported.
    """

    statistical: float = Field(ge=0.0, le=1.0)
    isolation: float = Field(ge=0.0, le=1.0)
    temporal: float = Field(ge=0.0, le=1.0)
    coherence: float = Field(ge=0.0, le=1.0)
    persistence: float = Field(ge=0.0, le=1.0)
    #: Additive (ADR-0088): defaulted so a payload written before Channel F -- §15.1's own
    #: example among them -- still validates.
    reanalysis: float = Field(default=0.0, ge=0.0, le=1.0)


class ExtremeGuard(ContractModel):
    """The post-fusion gate that keeps real weather (§11.2).

    `reasons` is a free list of short machine-readable tokens rather than an
    enum: §11.2 lists five *contributing factors* to `G`, not a closed set of
    emitted labels, and freezing a vocabulary the engine has not been built
    against would be freezing a guess.
    """

    G: float = Field(ge=0.0, le=1.0, description="Guard strength; higher means more weather-like")
    verdict: GuardVerdict
    reasons: list[str] = Field(default_factory=list)


class Anomaly(ContractModel):
    """The detection verdict.

    `score`, `calibrated_probability` and `detection_confidence` are the three
    numbers §11.1 insists stay conceptually separate. They are separate fields
    here for the same reason, and the UI is forbidden from merging them.
    """

    score: float = Field(ge=0.0, le=1.0, description="Fused anomaly score F* after the guard")
    calibrated_probability: float | None = Field(
        default=None,
        ge=0.0,
        le=1.0,
        description="Isotonic-calibrated P(fault). Null until calibration exists (§11.1)",
    )
    flagged: bool = Field(
        description=(
            "Whether the detector flagged this reading: the score reached the "
            "model's operating point. Alerts are raised on this, never on severity"
        )
    )
    severity: Severity
    detection_confidence: float = Field(ge=0.0, le=1.0)
    evidence: EvidenceScores
    extreme_guard: ExtremeGuard

    @model_validator(mode="after")
    def _severity_matches_the_score_band(self) -> Anomaly:
        expected = severity_for(self.score, flagged=self.flagged)
        if self.severity is not expected:
            band = severity_for_score(self.score)
            raised = " raised to WATCH because it is flagged" if expected is not band else ""
            raise ValueError(
                f"severity {self.severity} contradicts score {self.score} "
                f"(flagged={self.flagged}), which falls in the {band} band"
                f"{raised} (ROADMAP §11.1)"
            )
        return self


class RootCause(ContractModel):
    """What kind of fault, and *which sensor* (§12.1, §12.2).

    `faulty_variable` is the field §12.2 argues converts "an anomaly occurred at
    AWS-042" into an actionable instruction. It is null when the root cause is
    not attributable to a single sensor — COMMUNICATION, for instance, is a
    property of the whole station.
    """

    type: RootCauseType
    faulty_variable: Variable | None = None
    confidence: float = Field(ge=0.0, le=1.0)


class ChannelContribution(ContractModel):
    """One channel's exact share of the fused score (§11.3)."""

    channel: EvidenceChannel
    weight: float = Field(ge=0.0, le=1.0)


class Explanation(ContractModel):
    """Exact linear decomposition plus the generated paragraph (§11.3).

    The narrative is *generated from the evidence* — §11.3 is explicit that it
    must never be hardcoded — so it is a plain string here and the templating
    lives in the engine.
    """

    contributions: list[ChannelContribution]
    narrative: str

    @model_validator(mode="after")
    def _contributions_are_a_normalised_decomposition(self) -> Explanation:
        if not self.contributions:
            return self

        channels = [c.channel for c in self.contributions]
        if len(set(channels)) != len(channels):
            raise ValueError(f"a channel appears twice in the decomposition: {channels}")

        total = math.fsum(c.weight for c in self.contributions)
        if not math.isclose(total, 1.0, abs_tol=_CONTRIBUTION_SUM_TOLERANCE):
            raise ValueError(
                f"channel contributions must sum to 1, got {total!r}. "
                "The decomposition is exact (§11.3), so this is a normalisation bug."
            )
        return self


class Correction(ContractModel):
    """A *proposed* replacement value. Never applied to the raw row (ADR-0005).

    When `applied` is false the remaining fields are null: the system declined
    to correct, usually because confidence fell below the gate, and inventing a
    value to fill the shape would defeat the gate.
    """

    applied: bool
    value: float | None = None
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    prediction_interval: tuple[float, float] | None = Field(
        default=None,
        description="Lower and upper bound. A correction without one is a point "
        "estimate pretending to be a measurement.",
    )
    method: str | None = None
    model_version: str | None = None

    @model_validator(mode="after")
    def _an_applied_correction_is_fully_specified(self) -> Correction:
        if self.applied:
            missing = [
                name
                for name in ("value", "confidence", "method", "model_version")
                if getattr(self, name) is None
            ]
            if missing:
                raise ValueError(f"applied correction is missing {missing}")

        if self.prediction_interval is not None:
            lower, upper = self.prediction_interval
            if lower > upper:
                raise ValueError(f"prediction interval is inverted: [{lower}, {upper}]")
            if self.value is not None and not lower <= self.value <= upper:
                raise ValueError(
                    f"corrected value {self.value} lies outside its own "
                    f"prediction interval [{lower}, {upper}]"
                )
        return self


class TrustScore(ContractModel):
    """Product-level reliability index, 0-100 (§20.1 — never a scientific standard).

    Two scopes: this observation, and the station's rolling state. §11.1's rule
    against conflating numbers applies here too — trust is not the anomaly score
    inverted.
    """

    observation: int = Field(ge=0, le=100)
    station: int = Field(ge=0, le=100)


class InferenceVerdict(ContractModel):
    """The full per-observation answer. §15.1's central payload."""

    station_id: str
    timestamp: datetime
    observed: ObservedValues
    derived: DerivedValues
    qc_flags: QCFlags
    anomaly: Anomaly
    root_cause: RootCause
    explanation: Explanation
    correction: Correction
    trust_score: TrustScore

    @field_validator("timestamp")
    @classmethod
    def _timestamp_is_timezone_aware(cls, value: datetime) -> datetime:
        """§6.5: stored UTC, displayed IST, never naive.

        Rejecting rather than assuming UTC is deliberate, and matches the
        `sqlite3.register_adapter` behaviour STATE.md records: a naive timestamp
        is missing information, and guessing which of two timezones the caller
        meant is how a reading silently moves by five and a half hours.
        """
        if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
            raise ValueError("timestamp must be timezone-aware (ROADMAP §6.5)")
        return value
