"""Tests for §11.1's isotonic calibration (ADR-0034).

§11.1: "isotonic regression on val. Only after calibration may you use the word
*probability* in the UI. Before that, it is an *anomaly score*."

**These tests corrected the ADR they were written against.** ADR-0034 decision 6 first
claimed that monotonicity made every ranking metric "unchanged by construction";
`test_calibration_merges_ties_so_a_ranking_metric_may_move` failed against that claim
on the first run. Monotonicity forbids *inverting* a pair, not *merging* one, and
merging is most of what isotonic does — four hundred distinct scores collapse onto
sixteen here. Average precision depends on resolution inside a tie, so it moves.

What actually keeps §14.3's frozen ablation baseline (ADR-0030), the guard row and
§14.4's real-label evaluation valid is narrower and is pinned below: calibration never
inverts a pair, a threshold decision maps to an equivalent one up to ties, and **the
committed tables score the raw fused score, which calibration does not replace**.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.engine.calibration import (
    BAND_EDGES,
    BANDS,
    IsotonicCalibrator,
    band_occupancy,
    band_of,
    calibration_report,
    time_blocks,
)

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)


def _series(values: list[float | None], name: str = "score") -> pl.Series:
    return pl.Series(name, values, dtype=pl.Float64)


def _truth(values: list[bool]) -> pl.Series:
    return pl.Series("truth", values, dtype=pl.Boolean)


def _fitted(seed: int = 0, rows: int = 400) -> tuple[IsotonicCalibrator, pl.Series, pl.Series]:
    """A calibrator fitted on scores whose fault probability rises with the score."""
    rng = np.random.default_rng(seed)
    scores = rng.uniform(0.0, 1.0, size=rows)
    truth = rng.uniform(size=rows) < (scores**2)
    calibrator = IsotonicCalibrator()
    calibrator.fit(_series(list(scores)), _truth(list(truth)))
    return calibrator, _series(list(scores)), _truth(list(truth))


# ---------------------------------------------------------------------------
# The invariant that keeps every committed table valid (decision 6)
# ---------------------------------------------------------------------------


def test_calibration_cannot_reorder_rows() -> None:
    """Monotone non-decreasing: it may merge a pair, never invert one."""
    calibrator, scores, _ = _fitted()
    probabilities = calibrator.transform(scores)

    order = np.argsort(np.asarray(scores.to_list()))
    ranked = np.asarray(probabilities.to_list())[order]
    assert np.all(np.diff(ranked) >= -1e-12)


def test_calibration_leaves_a_threshold_decision_reproducible() -> None:
    """Any row set flagged at a raw threshold is flagged at its transformed one.

    This is the operational form of the invariant: precision, recall and F1 are
    computed from exactly the same rows before and after, so §14.3's tables stand.
    """
    calibrator, scores, _ = _fitted()
    probabilities = calibrator.transform(scores)

    raw_threshold = 0.6
    transformed = float(calibrator.transform(_series([raw_threshold]))[0])

    before = {index for index, value in enumerate(scores.to_list()) if value >= raw_threshold}
    after = {index for index, value in enumerate(probabilities.to_list()) if value >= transformed}
    assert before <= after  # ties may only ever add, never drop a flagged row


def test_calibration_merges_ties_so_a_ranking_metric_may_move() -> None:
    """The correction ADR-0034 decision 6 records, pinned so it cannot be re-forgotten.

    Monotonicity forbids *inverting* a pair, not *merging* one -- and merging is most
    of what isotonic does. Average precision depends on how rows inside a tie are
    resolved, so it legitimately moves. The committed detection tables are unaffected
    because they score the **raw** fused score and calibration does not replace it;
    §15's payload carries `score` and `calibrated_probability` as separate fields.
    """
    from app.eval.metrics import average_precision

    calibrator, scores, truth = _fitted()
    probabilities = calibrator.transform(scores)

    distinct_before = len(set(scores.to_list()))
    distinct_after = len(set(probabilities.to_list()))
    assert distinct_after < distinct_before  # ties are created, and that is the cause

    # Both remain well-defined measurements; they are simply not the same measurement.
    assert average_precision(scores, truth) is not None
    assert average_precision(probabilities, truth) is not None


# ---------------------------------------------------------------------------
# The calibrator itself
# ---------------------------------------------------------------------------


def test_it_maps_into_the_unit_interval() -> None:
    calibrator, scores, _ = _fitted()
    values = [v for v in calibrator.transform(scores).to_list() if v is not None]
    assert min(values) >= 0.0
    assert max(values) <= 1.0


def test_an_unscored_row_stays_unscored_rather_than_becoming_zero() -> None:
    """A null score means the detector said nothing. Calibrating it to 0.0 would
    turn silence into a confident claim of "almost certainly fine"."""
    calibrator, _, _ = _fitted()
    out = calibrator.transform(_series([0.5, None, 0.9]))
    assert out[1] is None
    assert out[0] is not None
    assert out[2] is not None


def test_scores_outside_the_fitted_range_are_clipped_not_extrapolated() -> None:
    calibrator, _, _ = _fitted()
    out = calibrator.transform(_series([-5.0, 5.0]))
    assert 0.0 <= float(out[0]) <= 1.0
    assert 0.0 <= float(out[1]) <= 1.0


def test_transform_before_fit_is_refused() -> None:
    with pytest.raises(RuntimeError, match="not fitted"):
        IsotonicCalibrator().transform(_series([0.5]))


def test_fit_rejects_mismatched_lengths() -> None:
    with pytest.raises(ValueError, match="same length"):
        IsotonicCalibrator().fit(_series([0.1, 0.2]), _truth([True]))


def test_fit_rejects_a_record_with_no_usable_rows() -> None:
    with pytest.raises(ValueError, match="no scored rows"):
        IsotonicCalibrator().fit(_series([None, None]), _truth([True, False]))


def test_calibration_improves_an_overconfident_score() -> None:
    """The point of the exercise: a score that claims 0.9 where truth is 0.3 must
    be pulled toward 0.3, and the Brier score must fall."""
    rng = np.random.default_rng(7)
    rows = 2000
    latent = rng.uniform(0.0, 1.0, size=rows)
    truth = rng.uniform(size=rows) < (latent * 0.3)
    overconfident = np.clip(latent**0.3, 0.0, 1.0)

    scores = _series(list(overconfident))
    truths = _truth(list(truth))
    calibrator = IsotonicCalibrator()
    calibrator.fit(scores, truths)

    before = calibration_report(scores, truths)
    after = calibration_report(calibrator.transform(scores), truths)
    assert after.brier < before.brier
    assert after.expected_calibration_error < before.expected_calibration_error


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------


def test_brier_is_the_mean_squared_error_against_the_outcome() -> None:
    report = calibration_report(_series([1.0, 0.0, 0.5]), _truth([True, False, True]))
    assert report.brier == pytest.approx((0.0 + 0.0 + 0.25) / 3)
    assert report.rows == 3
    assert report.positives == 2


def test_a_perfect_forecaster_scores_zero_on_both_measures() -> None:
    report = calibration_report(_series([1.0, 0.0, 1.0, 0.0]), _truth([True, False, True, False]))
    assert report.brier == pytest.approx(0.0)
    assert report.expected_calibration_error == pytest.approx(0.0)


def test_the_reliability_curve_covers_the_unit_interval_without_gaps() -> None:
    _, scores, truth = _fitted()
    report = calibration_report(scores, truth, bins=10)
    assert len(report.bins) == 10
    assert report.bins[0].lower == pytest.approx(0.0)
    assert report.bins[-1].upper == pytest.approx(1.0)
    assert sum(entry.count for entry in report.bins) == report.rows
    for left, right in zip(report.bins, report.bins[1:], strict=False):
        assert left.upper == pytest.approx(right.lower)


def test_an_empty_bin_reports_no_frequency_rather_than_zero() -> None:
    """An empty bin has no observed frequency. Reporting 0.0 would draw a point on
    a reliability curve where nothing was measured."""
    report = calibration_report(_series([0.95, 0.96]), _truth([True, True]), bins=10)
    empty = report.bins[0]
    assert empty.count == 0
    assert empty.observed_frequency is None
    assert empty.mean_predicted is None


def test_unscored_rows_are_excluded_from_the_report() -> None:
    report = calibration_report(_series([1.0, None, 0.0]), _truth([True, True, False]))
    assert report.rows == 2


# ---------------------------------------------------------------------------
# §11.1's display bands (decision 5)
# ---------------------------------------------------------------------------


def test_the_bands_are_exactly_the_four_the_roadmap_names() -> None:
    assert [name for name, _, _ in BANDS] == ["Normal", "Watch", "Suspicious", "Critical"]
    assert BAND_EDGES == (0.0, 0.30, 0.60, 0.80, 1.0)


def test_band_edges_are_lower_inclusive_and_the_top_band_is_closed() -> None:
    """A value on an edge must land in exactly one band, and 1.0 must not fall out
    of the scale entirely."""
    assert band_of(0.0) == "Normal"
    assert band_of(0.2999) == "Normal"
    assert band_of(0.30) == "Watch"
    assert band_of(0.60) == "Suspicious"
    assert band_of(0.80) == "Critical"
    assert band_of(1.0) == "Critical"


def test_band_occupancy_reports_what_each_band_actually_contained() -> None:
    """A band is a claim to an operator: "Critical" has to mean something."""
    probabilities = _series([0.1, 0.2, 0.45, 0.7, 0.9, 0.95])
    truth = _truth([False, False, False, True, True, False])
    occupancy = band_occupancy(probabilities, truth)

    assert occupancy["Normal"]["count"] == 2
    assert occupancy["Normal"]["observed_frequency"] == pytest.approx(0.0)
    assert occupancy["Critical"]["count"] == 2
    assert occupancy["Critical"]["observed_frequency"] == pytest.approx(0.5)
    assert occupancy["Watch"]["count"] == 1
    assert occupancy["Suspicious"]["count"] == 1


def test_an_unoccupied_band_reports_no_frequency() -> None:
    occupancy = band_occupancy(_series([0.1, 0.2]), _truth([False, True]))
    assert occupancy["Critical"]["count"] == 0
    assert occupancy["Critical"]["observed_frequency"] is None


# ---------------------------------------------------------------------------
# Cross-fitting folds (decision 3)
# ---------------------------------------------------------------------------


def test_time_blocks_are_contiguous_and_cover_every_row() -> None:
    """Random folds would put a fault's own neighbours in the training half."""
    times = pl.Series("time", [START + dt.timedelta(hours=h) for h in range(100)])
    blocks = time_blocks(times, folds=5)

    assert len(blocks) == 100
    assert sorted(set(blocks.tolist())) == [0, 1, 2, 3, 4]
    seen: list[int] = []
    for value in blocks.tolist():
        if not seen or seen[-1] != value:
            seen.append(int(value))
    assert len(seen) == len(set(seen))


def test_time_blocks_follow_time_even_if_the_rows_arrive_unsorted() -> None:
    hours = [5, 1, 4, 2, 3, 0]
    times = pl.Series("time", [START + dt.timedelta(hours=h) for h in hours])
    blocks = time_blocks(times, folds=2).tolist()
    early = [block for hour, block in zip(hours, blocks, strict=True) if hour < 3]
    late = [block for hour, block in zip(hours, blocks, strict=True) if hour >= 3]
    assert set(early) == {0}
    assert set(late) == {1}


def test_time_blocks_rejects_fewer_than_two_folds() -> None:
    times = pl.Series("time", [START + dt.timedelta(hours=h) for h in range(10)])
    with pytest.raises(ValueError, match="at least two"):
        time_blocks(times, folds=1)
