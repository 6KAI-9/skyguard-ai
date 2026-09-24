"""§15.1's example inference payload must validate, verbatim, and round-trip.

The dict below is transcribed character-for-character from ROADMAP §15.1. That
is the whole point: §15.1 is the contract, so the contract's own worked example
is the acceptance test. If a field is renamed, retyped or dropped, this fails —
and it fails against the roadmap rather than against a fixture somebody wrote to
match the code.

The guard tests that follow assert the invariants the schema adds on top of
§15.1's shape. Each one is a bug we would otherwise ship to five teammates and
discover during integration week.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.schemas.common import (
    GuardVerdict,
    QCFlag,
    RootCauseType,
    Severity,
    Variable,
    severity_for,
)
from app.schemas.inference import Anomaly, Correction, Explanation, InferenceVerdict

#: ROADMAP §15.1, verbatim.
ROADMAP_EXAMPLE: dict[str, object] = {
    "station_id": "AWS-042",
    "timestamp": "2026-09-15T09:30:00Z",
    "observed": {"temperature": 55.2, "pressure": 1006.2, "humidity": 72.1},
    "derived": {"dew_point": 48.9, "vapour_pressure": 113.4},
    "qc_flags": {"temperature": 2, "pressure": 0, "humidity": 0},
    "anomaly": {
        "score": 0.981,
        "calibrated_probability": 0.967,
        "flagged": True,
        "severity": "CRITICAL",
        "detection_confidence": 0.967,
        "evidence": {
            "statistical": 0.94,
            "isolation": 0.88,
            "temporal": 0.99,
            "coherence": 1.00,
            "persistence": 0.10,
        },
        "extreme_guard": {
            "G": 0.04,
            "verdict": "SENSOR_FAULT",
            "reasons": [
                "isolated_sample",
                "vapour_pressure_discontinuity",
                "no_cross_variable_corroboration",
            ],
        },
    },
    "root_cause": {"type": "SPIKE", "faulty_variable": "temperature", "confidence": 0.94},
    "explanation": {
        "contributions": [
            {"channel": "coherence", "weight": 0.41},
            {"channel": "temporal", "weight": 0.33},
            {"channel": "statistical", "weight": 0.19},
            {"channel": "isolation", "weight": 0.05},
            {"channel": "persistence", "weight": 0.02},
        ],
        "narrative": (
            "Temperature reported 55.2 °C against an expected 31.8 °C. Humidity did not "
            "change, which would require atmospheric water vapour to have tripled in one "
            "minute — physically impossible."
        ),
    },
    "correction": {
        "applied": True,
        "value": 31.7,
        "confidence": 0.94,
        "prediction_interval": [30.9, 32.5],
        "method": "ensemble_v1",
        "model_version": "skyguard-temporal-lgbm-1.2.0",
    },
    "trust_score": {"observation": 22, "station": 61},
}


def test_roadmap_example_validates() -> None:
    verdict = InferenceVerdict.model_validate(ROADMAP_EXAMPLE)

    assert verdict.station_id == "AWS-042"
    assert verdict.timestamp == datetime(2026, 9, 15, 9, 30, tzinfo=UTC)
    assert verdict.anomaly.severity is Severity.CRITICAL
    assert verdict.anomaly.extreme_guard.verdict is GuardVerdict.SENSOR_FAULT
    assert verdict.qc_flags.temperature is QCFlag.DOUBTFUL
    assert verdict.root_cause.type is RootCauseType.SPIKE
    assert verdict.root_cause.faulty_variable is Variable.TEMPERATURE
    assert verdict.correction.applied is True


def test_roadmap_example_round_trips_without_loss() -> None:
    """Serialising and re-validating must be a fixed point.

    This is what `openapi-typescript` consumers depend on: the shape that goes
    out is the shape that comes back.
    """
    once = InferenceVerdict.model_validate(ROADMAP_EXAMPLE)
    twice = InferenceVerdict.model_validate(once.model_dump(mode="json"))

    assert once == twice


def test_unknown_field_is_rejected() -> None:
    """A freeze that accepts undeclared fields is not a freeze."""
    payload = {**ROADMAP_EXAMPLE, "confidence_v2": 0.5}

    with pytest.raises(ValidationError, match="confidence_v2"):
        InferenceVerdict.model_validate(payload)


def test_naive_timestamp_is_rejected_not_assumed_utc() -> None:
    """§6.5. Guessing the timezone is how a reading moves by 5.5 hours."""
    payload = {**ROADMAP_EXAMPLE, "timestamp": "2026-09-15T09:30:00"}

    with pytest.raises(ValidationError, match="timezone-aware"):
        InferenceVerdict.model_validate(payload)


def test_severity_contradicting_its_own_score_is_rejected() -> None:
    """§11.1's bands are one definition, not a suggestion the payload may ignore."""
    anomaly = dict(ROADMAP_EXAMPLE["anomaly"])  # type: ignore[arg-type]
    anomaly["severity"] = "WATCH"  # 0.981 is squarely in the CRITICAL band

    with pytest.raises(ValidationError, match=r"§11\.1|CRITICAL band"):
        Anomaly.model_validate(anomaly)


#: Inside §11.1's NORMAL band (below 0.30) and above the shipped operating point
#: (0.252 at the time of writing), which is where a flagged verdict used to be
#: labelled NORMAL (BLOCKERS 2026-09-24, finding 3).
BETWEEN_OPERATING_POINT_AND_WATCH = 0.27


def _anomaly_at(score: float, *, flagged: bool, severity: str) -> dict[str, object]:
    anomaly = dict(ROADMAP_EXAMPLE["anomaly"])  # type: ignore[arg-type]
    anomaly.update(score=score, flagged=flagged, severity=severity)
    return anomaly


def test_a_flagged_verdict_is_never_normal() -> None:
    """The flag is the detector's decision; a NORMAL label on it contradicts it.

    The operating point sits inside the NORMAL band, so the band alone would
    label some flagged rows NORMAL -- and an alert raised on them read NORMAL.
    """
    raised = _anomaly_at(BETWEEN_OPERATING_POINT_AND_WATCH, flagged=True, severity="WATCH")
    assert Anomaly.model_validate(raised).severity is Severity.WATCH

    contradicted = _anomaly_at(BETWEEN_OPERATING_POINT_AND_WATCH, flagged=True, severity="NORMAL")
    with pytest.raises(ValidationError, match="flagged"):
        Anomaly.model_validate(contradicted)


def test_an_unflagged_verdict_keeps_its_band() -> None:
    """The floor raises flagged rows only; it never re-labels a calm one."""
    calm = _anomaly_at(BETWEEN_OPERATING_POINT_AND_WATCH, flagged=False, severity="NORMAL")
    assert Anomaly.model_validate(calm).severity is Severity.NORMAL

    inflated = _anomaly_at(BETWEEN_OPERATING_POINT_AND_WATCH, flagged=False, severity="WATCH")
    with pytest.raises(ValidationError):
        Anomaly.model_validate(inflated)


def test_the_floor_never_lowers_a_higher_band() -> None:
    critical = _anomaly_at(0.981, flagged=True, severity="CRITICAL")
    assert Anomaly.model_validate(critical).severity is Severity.CRITICAL


@pytest.mark.parametrize(
    ("score", "flagged", "expected"),
    [
        (0.10, False, Severity.NORMAL),
        (0.10, True, Severity.WATCH),
        (0.45, True, Severity.WATCH),
        (0.70, False, Severity.SUSPICIOUS),
        (0.90, True, Severity.CRITICAL),
    ],
)
def test_severity_for_is_the_band_raised_to_watch_when_flagged(
    score: float, flagged: bool, expected: Severity
) -> None:
    assert severity_for(score, flagged=flagged) is expected


def test_contributions_that_do_not_sum_to_one_are_rejected() -> None:
    """A CLAUDE.md testing invariant; the decomposition is exact (§11.3)."""
    explanation = {
        "contributions": [
            {"channel": "coherence", "weight": 0.41},
            {"channel": "temporal", "weight": 0.33},
        ],
        "narrative": "two channels cannot account for the whole score",
    }

    with pytest.raises(ValidationError, match="sum to 1"):
        Explanation.model_validate(explanation)


def test_a_channel_cannot_appear_twice_in_the_decomposition() -> None:
    explanation = {
        "contributions": [
            {"channel": "coherence", "weight": 0.5},
            {"channel": "coherence", "weight": 0.5},
        ],
        "narrative": "the same channel counted twice sums to 1 and is still wrong",
    }

    with pytest.raises(ValidationError, match="appears twice"):
        Explanation.model_validate(explanation)


def test_applied_correction_must_carry_its_provenance() -> None:
    """`applied: true` with no method or model version is an unauditable edit."""
    with pytest.raises(ValidationError, match="missing"):
        Correction.model_validate({"applied": True, "value": 31.7, "confidence": 0.94})


def test_corrected_value_outside_its_own_interval_is_rejected() -> None:
    with pytest.raises(ValidationError, match="outside its own"):
        Correction.model_validate(
            {
                "applied": True,
                "value": 99.0,
                "confidence": 0.94,
                "prediction_interval": [30.9, 32.5],
                "method": "ensemble_v1",
                "model_version": "skyguard-temporal-lgbm-1.2.0",
            }
        )


def test_declining_to_correct_is_representable() -> None:
    """The confidence gate must be able to say no without inventing a value."""
    correction = Correction.model_validate({"applied": False})

    assert correction.applied is False
    assert correction.value is None
