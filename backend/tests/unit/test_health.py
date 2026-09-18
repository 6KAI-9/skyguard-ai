"""Tests for §12.3's sensor health index (ADR-0041).

`docs/TESTING_MATRIX.md` named this file before it existed, for **TM-06**: a gradual
drift must raise degradation risk and its **slope CI must exclude zero**. That is the
test the Theil-Sen estimator is chosen for — §12.3 refuses OLS specifically because it
wants an interval, and the interval is what separates a real trend from a slope that
merely has a sign.

The other load-bearing test here is `test_nothing_in_the_output_is_a_date`. §12.3's hard
honesty rule — "**Never output a predicted failure date**" — appears in three documents,
which is a fair measure of how easily a UI-minded change violates it. ADR-0041 decision
4 makes it structural: the outlook type has no date field, and this asserts it.
"""

from __future__ import annotations

import math

import pytest

from app.engine.health import (
    MAX_HEALTH,
    DegradationRisk,
    assess,
    ewma_penalty,
    theil_sen,
)


def _clean(count: int = 240) -> list[float]:
    """Small, *regular* fluctuation -- every step the same size.

    Deliberately not a sawtooth. A sawtooth resets with a step several times its
    own median, which is real instability, and a clean sensor should not be
    modelled with one: the fixture would then assert that healthy hardware scores
    below full health, which is a claim about the fixture rather than the code.
    """
    return [0.05 if index % 2 else -0.05 for index in range(count)]


def _drifting(count: int = 240, slope: float = 0.02) -> list[float]:
    return [slope * index + (0.05 if index % 2 else -0.05) for index in range(count)]


# ---------------------------------------------------------------------------
# Theil-Sen and its interval (ADR-0041 decision 2)
# ---------------------------------------------------------------------------


def test_theil_sen_recovers_a_known_slope() -> None:
    estimate = theil_sen([3.0 * index + 1.0 for index in range(50)])
    assert estimate.slope == pytest.approx(3.0, abs=1e-9)


def test_theil_sen_is_unmoved_by_outliers_that_would_drag_ols() -> None:
    """§12.3's stated reason for refusing OLS: the outliers are everywhere."""
    values = [2.0 * index for index in range(60)]
    for index in (7, 23, 41):
        values[index] += 500.0

    estimate = theil_sen(values)
    assert estimate.slope == pytest.approx(2.0, abs=0.05)


def test_a_flat_series_has_an_interval_spanning_zero() -> None:
    estimate = theil_sen(_clean())
    assert estimate.low <= 0.0 <= estimate.high
    assert not estimate.significant


def test_tm06_a_drifting_series_has_an_interval_excluding_zero() -> None:
    """TM-06's literal requirement, and what makes a drift real."""
    estimate = theil_sen(_drifting())
    assert estimate.low > 0.0
    assert estimate.significant


def test_theil_sen_needs_more_than_a_couple_of_points() -> None:
    estimate = theil_sen([1.0, 2.0])
    assert estimate.slope is None or not estimate.significant


# ---------------------------------------------------------------------------
# Penalties recover (decision 3)
# ---------------------------------------------------------------------------


def test_a_penalty_decays_once_the_misbehaviour_stops() -> None:
    """Health must climb back. A cumulative count could not express this."""
    misbehaving = ewma_penalty([1.0] * 50)
    recovered = ewma_penalty([*[1.0] * 50, *[0.0] * 200])
    assert recovered < misbehaving


def test_a_penalty_is_bounded_so_no_single_term_sinks_health_alone() -> None:
    assert 0.0 <= ewma_penalty([1.0] * 500) <= 1.0
    assert ewma_penalty([0.0] * 500) == pytest.approx(0.0)


def test_an_empty_series_carries_no_penalty() -> None:
    assert ewma_penalty([]) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# The index itself
# ---------------------------------------------------------------------------


def test_a_clean_sensor_is_in_full_health() -> None:
    report = assess(residuals=_clean(), anomalies=[False] * 240, present=[True] * 240)
    assert report.health == pytest.approx(MAX_HEALTH)
    assert report.risk == DegradationRisk.LOW


def test_health_is_clamped_into_its_range() -> None:
    report = assess(
        residuals=_drifting(slope=5.0),
        anomalies=[True] * 240,
        present=[False] * 240,
    )
    assert 0.0 <= report.health <= MAX_HEALTH


def test_every_penalty_is_reported_so_the_number_can_be_argued_with() -> None:
    report = assess(residuals=_clean(), anomalies=[True] * 240, present=[True] * 240)
    assert set(report.penalties) == {"anomaly", "drift", "missing", "instability"}
    assert report.penalties["anomaly"] > 0.0
    assert report.penalties["missing"] == pytest.approx(0.0)


def test_a_drifting_sensor_loses_more_health_than_a_clean_one() -> None:
    clean = assess(residuals=_clean(), anomalies=[False] * 240, present=[True] * 240)
    drifting = assess(residuals=_drifting(), anomalies=[False] * 240, present=[True] * 240)
    assert drifting.health < clean.health


def test_tm06_drift_raises_the_degradation_risk() -> None:
    report = assess(residuals=_drifting(), anomalies=[False] * 240, present=[True] * 240)
    assert report.risk in {DegradationRisk.MEDIUM, DegradationRisk.HIGH}
    assert report.drift.significant


def test_a_large_but_uncertain_slope_cannot_raise_risk_on_its_own() -> None:
    """Decision 6: the interval promotes the risk, never the point estimate alone."""
    noisy = [200.0 * ((index % 2) - 0.5) for index in range(240)]
    report = assess(residuals=noisy, anomalies=[False] * 240, present=[True] * 240)
    assert not report.drift.significant
    assert report.risk == DegradationRisk.LOW


# ---------------------------------------------------------------------------
# The prohibition (decision 4)
# ---------------------------------------------------------------------------


def test_nothing_in_the_output_is_a_date() -> None:
    """§12.3: "Never output a predicted failure date." Structural, not advisory."""
    report = assess(residuals=_drifting(), anomalies=[False] * 240, present=[True] * 240)
    fields = set(vars(report.outlook)) | set(vars(report))
    for name in fields:
        assert "date" not in name.lower()
        assert "failure_at" not in name.lower()
    for value in vars(report.outlook).values():
        assert not hasattr(value, "year")


def test_the_outlook_names_its_own_assumption() -> None:
    report = assess(residuals=_drifting(), anomalies=[False] * 240, present=[True] * 240)
    assert "linear" in report.outlook.basis.lower()
    assert report.outlook.hours_to_threshold is not None
    assert report.outlook.low is not None
    assert report.outlook.high is not None


def test_no_extrapolation_when_the_slope_could_be_zero() -> None:
    """There is no trend to continue, so continuing one is the overclaim."""
    report = assess(residuals=_clean(), anomalies=[False] * 240, present=[True] * 240)
    assert report.outlook.hours_to_threshold is None


def test_the_interval_brackets_the_point_estimate() -> None:
    report = assess(residuals=_drifting(), anomalies=[False] * 240, present=[True] * 240)
    outlook = report.outlook
    assert outlook.hours_to_threshold is not None
    assert outlook.low is not None
    assert outlook.high is not None
    assert outlook.low <= outlook.hours_to_threshold <= outlook.high
    assert all(math.isfinite(value) for value in (outlook.low, outlook.high))


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_it_refuses_series_of_different_lengths() -> None:
    with pytest.raises(ValueError, match="same length"):
        assess(residuals=_clean(10), anomalies=[False] * 9, present=[True] * 10)


# ---------------------------------------------------------------------------
# P6 phase-end review, finding 1 (ADR-0048): the outlook must respect direction
# ---------------------------------------------------------------------------


def _line(end: float, slope: float, count: int = 50) -> list[float]:
    """A noiseless line ending at `end`: Theil-Sen recovers `slope` exactly, interval and all."""
    return [end - slope * (count - 1 - index) for index in range(count)]


@pytest.mark.parametrize(
    ("end", "slope", "hours"),
    [
        # Heading away from zero: the near threshold, (5 - 3) / 0.1.
        (3.0, 0.1, 20.0),
        (-3.0, -0.1, 20.0),
        # Heading back through zero: the far threshold, (5 + 3) / 0.1. The review
        # found these reported as 20 -- the distance to the wrong side.
        (3.0, -0.1, 80.0),
        (-3.0, 0.1, 80.0),
    ],
)
def test_time_to_threshold_is_measured_toward_the_side_the_drift_is_heading(
    end: float, slope: float, hours: float
) -> None:
    report = assess(residuals=_line(end, slope), anomalies=[False] * 50, present=[True] * 50)
    assert report.drift.significant
    assert report.outlook.hours_to_threshold == pytest.approx(hours)
    assert report.outlook.low == pytest.approx(hours)
    assert report.outlook.high == pytest.approx(hours)


def test_a_residual_already_past_the_threshold_has_reached_it() -> None:
    report = assess(residuals=_line(6.0, -0.1), anomalies=[False] * 50, present=[True] * 50)
    assert report.outlook.hours_to_threshold == 0.0
