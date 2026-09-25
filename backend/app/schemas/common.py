"""Shared vocabularies for the frozen contract.

Every enum here is transcribed from a numbered ROADMAP section, and each one
says which. That matters more than it looks: these strings go into the OpenAPI
document on Day 2, get generated into TypeScript, and appear in five teammates'
code within a week. A value invented here for convenience becomes a value we are
stuck with, so anything *not* sourced from the roadmap is called out explicitly
rather than blended in.

The two severity vocabularies are deliberately separate types:

- `Severity` is the operator-facing band of a live anomaly score (§11.1).
- `SeverityBand` is how hard an *injected* fault was in FaultLab (§9.2).

They are both "severity" in English and they are never the same axis — a mild
injected fault that the detector scores 0.9 is a mild fault at CRITICAL severity.
Collapsing them into one enum would make the benchmark's severity-stratified
reporting (§14.3) quietly meaningless.
"""

from __future__ import annotations

from enum import IntEnum, StrEnum

#: §11.1 display bands, as half-open intervals `[lower, upper)` on the fused
#: score. The top band is closed at 1.0 so a score of exactly 1.0 is CRITICAL
#: rather than unclassified.
_SEVERITY_BANDS: tuple[tuple[float, str], ...] = (
    (0.30, "NORMAL"),
    (0.60, "WATCH"),
    (0.80, "SUSPICIOUS"),
    (1.01, "CRITICAL"),
)


class Severity(StrEnum):
    """Operator-facing severity of one observation's anomaly score (§11.1)."""

    NORMAL = "NORMAL"
    WATCH = "WATCH"
    SUSPICIOUS = "SUSPICIOUS"
    CRITICAL = "CRITICAL"


class SeverityBand(StrEnum):
    """How hard an injected FaultLab fault was (§9.1, §9.2). Benchmark axis only."""

    MILD = "mild"
    MODERATE = "moderate"
    SEVERE = "severe"
    GROSS = "gross"


class Variable(StrEnum):
    """The three measured variables (§2). Derived quantities are not members.

    A fourth member here would be the scope creep §21 names as the top risk;
    adding one requires an ADR.
    """

    TEMPERATURE = "temperature"
    PRESSURE = "pressure"
    HUMIDITY = "humidity"


class QCFlag(IntEnum):
    """Layer-0 QC codes (§10.4). Integers on the wire, exactly as §15.1 shows.

    ERRONEOUS values must never enter rolling statistics — §10.4 is explicit
    that one -999 sentinel poisons a 24-hour mean and cascades false alarms for
    a day. Mask first, compute second.
    """

    GOOD = 0
    INCONSISTENT = 1
    DOUBTFUL = 2
    ERRONEOUS = 3
    MISSING = 9


class RootCauseType(StrEnum):
    """Stage-1 rule-tree outputs (§12.1), including its `UNKNOWN` fallthrough.

    Distinct from `FaultType`: this is what the classifier *concluded*, whereas
    `FaultType` is what FaultLab *injected*. §12.1 spells the multivariate case
    `MULTIVARIATE_INCONSISTENCY` while §9.1 injects it as `MULTIVARIATE`; both
    spellings are kept, on their own enums, rather than reconciled into one that
    matches neither section.
    """

    SPIKE = "SPIKE"
    DROP = "DROP"
    FROZEN = "FROZEN"
    DRIFT = "DRIFT"
    NOISE = "NOISE"
    MISSING = "MISSING"
    COMMUNICATION = "COMMUNICATION"
    CALIBRATION_OFFSET = "CALIBRATION_OFFSET"
    MULTIVARIATE_INCONSISTENCY = "MULTIVARIATE_INCONSISTENCY"
    UNKNOWN = "UNKNOWN"


class DegradationRisk(StrEnum):
    """§12.3's three levels, and the wire form of `VariableHealth.degradation_risk`.

    **It lives here on purpose, and ADR-0041 decision 5 is why that sentence is
    needed.** That decision kept this enum out of this module so a contract
    change could not arrive as a *side effect* of an engine item. ADR-0057 makes
    the same change deliberately: the field it fills was a float in [0, 1]
    invented on Day 2, §12.3 has no fourth level between MEDIUM and HIGH to
    express, and `sensor_health.degradation_risk` already stores these three
    strings. Widening the contract is the change that makes all three agree.

    `app.engine.health` imports this rather than declaring its own, the way
    every other shared enum here is used, so the CHECK constraint transcribed
    into migration 0002 has exactly one definition behind it.
    """

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


class FaultType(StrEnum):
    """FaultLab injection taxonomy (§9.1). What we injected, not what we detected."""

    SPIKE = "SPIKE"
    DROP = "DROP"
    FROZEN = "FROZEN"
    DRIFT = "DRIFT"
    NOISE = "NOISE"
    MISSING = "MISSING"
    COMMUNICATION = "COMMUNICATION"
    MULTIVARIATE = "MULTIVARIATE"
    CALIBRATION_OFFSET = "CALIBRATION_OFFSET"


class EvidenceChannel(StrEnum):
    """The six fusion channels, `s_A`..`s_F` (§11.1, §15.1; F by ADR-0088)."""

    STATISTICAL = "statistical"
    ISOLATION = "isolation"
    TEMPORAL = "temporal"
    COHERENCE = "coherence"
    PERSISTENCE = "persistence"
    REANALYSIS = "reanalysis"


class GuardVerdict(StrEnum):
    """The extreme-event guard's call (§11.2).

    `SENSOR_FAULT` is §15.1's own example value. The other two members are
    **not** spelled out in the roadmap — §11.2 describes `G` as a continuous
    gate and never names its discrete outcomes. They are introduced here
    because the contract needs a closed set on Day 2, and are recorded in
    DECISIONS.md rather than left as an undocumented invention.
    """

    SENSOR_FAULT = "SENSOR_FAULT"
    GENUINE_EXTREME = "GENUINE_EXTREME"
    INDETERMINATE = "INDETERMINATE"


class PressureReference(StrEnum):
    """STATION or MSL (§6.5). Explicit in every schema, never inferred.

    Meteostat reports mean-sea-level. Silently mixing the two references makes
    every pressure residual in the system meaningless, which is why this is a
    required field rather than a defaulted one.
    """

    STATION = "STATION"
    MSL = "MSL"


class HumanDecision(StrEnum):
    """The human-in-the-loop verdict on an alert (§15.1 `/alerts/{id}/feedback`)."""

    CONFIRMED = "confirmed"
    GENUINE = "genuine"
    FALSE_ALARM = "false_alarm"


class AlertStatus(StrEnum):
    """Whether an alert's episode has ended (ADR-0062). A filter, not a stored column.

    Closure is a row in `alert_closures`, so "open" means "no closure row yet".
    """

    OPEN = "open"
    CLOSED = "closed"


def severity_for_score(score: float) -> Severity:
    """Map a fused anomaly score onto its §11.1 display band.

    Lives here, not in the frontend, so that "what counts as CRITICAL" has one
    definition. A band boundary re-decided in TypeScript is a band boundary that
    disagrees with the benchmark.
    """
    if not 0.0 <= score <= 1.0:
        raise ValueError(f"anomaly score must lie in [0, 1], got {score!r}")
    for upper, name in _SEVERITY_BANDS:
        if score < upper:
            return Severity(name)
    raise AssertionError("unreachable: the top band is closed above 1.0")


def severity_for(score: float, *, flagged: bool) -> Severity:
    """The severity a verdict displays: its score's band, raised to WATCH when flagged.

    The flag is the detector's decision, read off the score at the bundle's
    operating point; the bands are §11.1's display scale. The operating point is
    chosen on `val` and sits inside the NORMAL band, so the band alone labelled
    some flagged readings -- and the alerts raised on them -- NORMAL, a verdict
    that contradicts itself (BLOCKERS 2026-09-24, finding 3). The floor only
    ever raises: an unflagged reading keeps its band, and a band above WATCH is
    never lowered.
    """
    band = severity_for_score(score)
    if flagged and band is Severity.NORMAL:
        return Severity.WATCH
    return band
