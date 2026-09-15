"""Tests for §12.1's stage-1 versus stage-2 scoring (ADR-0045).

Two tests here carry more than the rest:

* `test_unknown_counts_against_recall_and_never_lifts_precision` -- the tree may abstain,
  and abstaining is not winning (decision 4). If `UNKNOWN` were dropped from the rows
  scored, a tree that answered only the easy rows would out-score one that tried all.
* `test_one_large_window_is_not_a_significant_lead` -- rows inside a fault window are not
  independent (decision 5). A row bootstrap would call a lead carried by one long drift
  overwhelming; resampling windows shows how little it rests on.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.eval.root_cause_eval import (
    FAULT_CLASSES,
    as_root_cause,
    bootstrap_difference,
    row_truth,
    scorecard,
)

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)


def _times(count: int) -> pl.Series:
    return pl.Series("time", [START + dt.timedelta(hours=hour) for hour in range(count)])


def _labels(*windows: tuple[str | None, str, int, int]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "variable": [window[0] for window in windows],
            "fault_type": [window[1] for window in windows],
            "severity_band": ["mild"] * len(windows),
            "t_start": [START + dt.timedelta(hours=window[2]) for window in windows],
            "t_end": [START + dt.timedelta(hours=window[3]) for window in windows],
        },
        schema_overrides={"variable": pl.String},
    )


# -- the truth ---------------------------------------------------------------


def test_the_nine_classes_are_the_tree_outputs_without_unknown() -> None:
    assert len(FAULT_CLASSES) == 9
    assert "UNKNOWN" not in FAULT_CLASSES
    assert "MULTIVARIATE_INCONSISTENCY" in FAULT_CLASSES


def test_faultlab_spelling_maps_onto_the_trees() -> None:
    assert as_root_cause("MULTIVARIATE") == "MULTIVARIATE_INCONSISTENCY"
    assert as_root_cause("SPIKE") == "SPIKE"
    with pytest.raises(ValueError, match="WOBBLE"):
        as_root_cause("WOBBLE")


def test_a_single_label_gives_its_rows_a_class_and_a_window() -> None:
    truth = row_truth(_times(6), _labels(("temperature", "DRIFT", 2, 3)))

    assert truth.classes == [None, None, "DRIFT", "DRIFT", None, None]
    assert truth.windows.tolist() == [-1, -1, 0, 0, -1, -1]
    assert not truth.ambiguous.any()


def test_a_row_under_two_windows_of_one_type_belongs_to_the_earliest() -> None:
    labels = _labels(
        ("humidity", "CALIBRATION_OFFSET", 3, 5), ("pressure", "CALIBRATION_OFFSET", 1, 4)
    )

    truth = row_truth(_times(6), labels)

    assert truth.classes[1:6] == ["CALIBRATION_OFFSET"] * 5
    assert truth.windows.tolist() == [-1, 1, 1, 1, 1, 0]


def test_a_row_under_two_different_types_is_ambiguous_and_unscored() -> None:
    labels = _labels(("temperature", "SPIKE", 2, 2), (None, "COMMUNICATION", 2, 3))

    truth = row_truth(_times(5), labels)

    assert truth.classes[2] is None
    assert truth.windows[2] == -1
    assert truth.ambiguous.tolist() == [False, False, True, False, False]
    assert truth.classes[3] == "COMMUNICATION"


# -- the scorecard -----------------------------------------------------------


def test_unknown_counts_against_recall_and_never_lifts_precision() -> None:
    card = scorecard(["SPIKE", "SPIKE", "DROP"], ["SPIKE", "UNKNOWN", "SPIKE"])

    spike, drop = card.per_class["SPIKE"], card.per_class["DROP"]
    assert (spike.support, spike.predicted) == (2, 2)
    assert spike.precision == pytest.approx(0.5)
    assert spike.recall == pytest.approx(0.5)
    assert spike.f1 == pytest.approx(0.5)
    assert drop.f1 == 0.0
    assert card.macro_f1 == pytest.approx(0.25)
    assert card.unknown_rate == pytest.approx(1 / 3)
    assert card.answered_accuracy == pytest.approx(0.5)


def test_a_class_with_no_rows_is_left_out_of_the_macro_rather_than_scored_zero() -> None:
    card = scorecard(["SPIKE", "SPIKE"], ["SPIKE", "FROZEN"])

    frozen = card.per_class["FROZEN"]
    assert frozen.support == 0
    assert frozen.recall is None
    assert frozen.f1 is None
    assert frozen.precision == 0.0
    assert card.macro_f1 == pytest.approx(2 * 1.0 * 0.5 / 1.5)


def test_an_empty_scorecard_has_no_figures() -> None:
    card = scorecard([], [])

    assert card.rows == 0
    assert card.macro_f1 is None
    assert card.unknown_rate is None
    assert card.answered_accuracy is None


def test_the_confusion_matrix_has_an_unknown_column() -> None:
    card = scorecard(["DRIFT", "DRIFT", "NOISE"], ["DRIFT", "UNKNOWN", "DRIFT"])

    assert card.confusion["DRIFT"]["DRIFT"] == 1
    assert card.confusion["DRIFT"]["UNKNOWN"] == 1
    assert card.confusion["NOISE"]["DRIFT"] == 1
    assert set(card.confusion["NOISE"]) == {*FAULT_CLASSES, "UNKNOWN"}


def test_the_scorecard_refuses_a_truth_that_is_not_a_fault_class() -> None:
    with pytest.raises(ValueError, match="UNKNOWN"):
        scorecard(["UNKNOWN"], ["SPIKE"])


# -- the window bootstrap ----------------------------------------------------


def test_identical_classifiers_differ_by_exactly_nothing() -> None:
    truth = ["SPIKE", "DROP"] * 10
    predicted = ["SPIKE", "SPIKE"] * 10
    windows = np.arange(20, dtype=np.int64)

    result = bootstrap_difference(truth, predicted, predicted, windows, resamples=200)

    assert result.difference == 0.0
    assert result.lower == 0.0


def test_a_candidate_right_everywhere_leads_in_every_resample() -> None:
    truth = ["SPIKE", "DROP"] * 10
    wrong = ["DROP", "SPIKE"] * 10
    windows = np.arange(20, dtype=np.int64)

    result = bootstrap_difference(truth, wrong, truth, windows, resamples=200)

    assert result.difference == pytest.approx(1.0)
    assert result.lower == pytest.approx(1.0)
    assert result.windows == 20


def test_one_large_window_is_not_a_significant_lead() -> None:
    # Nine small windows where both classifiers agree and are right, and one long
    # window that only the candidate gets right. Most resamples include that window,
    # but enough leave it out that the lead's lower bound cannot clear zero.
    truth = ["SPIKE", "DROP"] * 9 + ["DRIFT"] * 100
    incumbent = truth[:18] + ["UNKNOWN"] * 100
    candidate = list(truth)
    windows = np.array([*np.repeat(np.arange(9), 2), *([9] * 100)], dtype=np.int64)

    result = bootstrap_difference(truth, incumbent, candidate, windows, resamples=2000)

    assert result.difference > 0.0
    assert result.lower <= 0.0


def test_the_bootstrap_is_seeded() -> None:
    truth = ["SPIKE", "DROP", "DRIFT"] * 12
    rng = np.random.default_rng(1)
    incumbent = [str(value) for value in rng.choice(["SPIKE", "DROP", "DRIFT"], size=36)]
    windows = np.arange(36, dtype=np.int64) // 3

    first = bootstrap_difference(truth, incumbent, truth, windows, resamples=300)
    second = bootstrap_difference(truth, incumbent, truth, windows, resamples=300)

    assert first == second


def test_every_scored_row_must_belong_to_a_window() -> None:
    with pytest.raises(ValueError, match="window"):
        bootstrap_difference(["SPIKE"], ["SPIKE"], ["SPIKE"], np.array([-1], dtype=np.int64))
