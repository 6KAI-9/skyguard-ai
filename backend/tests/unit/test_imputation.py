"""Tests for §13.4's correction benchmark: the baselines, the mask and the scoring (ADR-0043).

Three tests here carry more than the rest:

* `test_knn_does_not_depend_on_the_units_a_variable_is_recorded_in` -- `KNNImputer`'s
  distance is unscaled, so on raw columns each feature's say is set by its units: the
  clock columns, spanning ±1, would be all but ignored. Standardising gives every column
  equal standing, and the testable form of that is unit invariance (decision 2).
* `test_the_ranking_uses_only_rows_every_method_answered` -- a method scored only on
  the rows it chose to answer can win by declining the hard ones (decision 4).
* `test_the_largest_qualifying_spread_wins_even_past_a_failing_one` -- the gate rule is
  "largest", not "first that passes"; a scan that stopped early would ship a tighter
  gate than the budget requires and send work to humans for no accuracy gain (decision 7).
"""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import polars as pl
import pytest

from app.engine.correction import Smoothing, local_baseline
from app.eval.imputation import (
    carry_forward,
    clean_probe_rows,
    derive_spread_threshold,
    interpolate,
    interval_coverage,
    inverse_mse_weights,
    knn_impute,
    mask_labels,
    mice_impute,
    residual_quantiles,
    rolling_median,
    score_cell,
)

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)


def _hours(count: int) -> list[dt.datetime]:
    return [START + dt.timedelta(hours=index) for index in range(count)]


def _frame(
    temperature: list[float | None] | list[float],
    pressure: list[float | None] | list[float] | None = None,
    humidity: list[float | None] | list[float] | None = None,
) -> pl.DataFrame:
    rows = len(temperature)
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": _hours(rows),
            "temperature": temperature,
            "pressure": pressure if pressure is not None else [1010.0] * rows,
            "humidity": humidity if humidity is not None else [60.0] * rows,
        },
        schema_overrides={
            "temperature": pl.Float64,
            "pressure": pl.Float64,
            "humidity": pl.Float64,
        },
    )


def _labels(*windows: tuple[str | None, int, int]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "variable": [variable for variable, _, _ in windows],
            "fault_type": ["SPIKE"] * len(windows),
            "severity_band": ["mild"] * len(windows),
            "t_start": [START + dt.timedelta(hours=start) for _, start, _ in windows],
            "t_end": [START + dt.timedelta(hours=end) for _, _, end in windows],
        },
        schema_overrides={"variable": pl.String},
    )


# -- the mask ------------------------------------------------------------------


def test_the_mask_includes_t_end_and_leaves_the_input_untouched() -> None:
    frame = _frame([float(index) for index in range(6)])
    masked, cells = mask_labels(frame, _labels(("temperature", 2, 3)))

    assert masked["temperature"].to_list() == [0.0, 1.0, None, None, 4.0, 5.0]
    assert masked["pressure"].null_count() == 0
    assert cells["temperature"].tolist() == [False, False, True, True, False, False]
    assert not cells["pressure"].any()
    assert frame["temperature"].null_count() == 0


def test_a_label_with_no_variable_masks_all_three() -> None:
    frame = _frame([1.0] * 4)
    masked, cells = mask_labels(frame, _labels((None, 1, 1)))

    for variable in ("temperature", "pressure", "humidity"):
        assert masked[variable][1] is None
        assert cells[variable].tolist() == [False, True, False, False]


# -- the simple baselines ------------------------------------------------------


def test_carry_forward_has_nothing_before_the_first_value() -> None:
    frame = _frame([None, 3.0, None, None, 7.0])

    assert carry_forward(frame, "temperature").to_list() == [None, 3.0, 3.0, 3.0, 7.0]


def test_interpolation_is_linear_in_time_and_never_extrapolates() -> None:
    frame = _frame([None, 2.0, None, None, 8.0, None])

    assert interpolate(frame, "temperature").to_list() == [None, 2.0, 4.0, 6.0, 8.0, None]


def test_rolling_median_is_the_ensembles_own_local_estimator() -> None:
    rng = np.random.default_rng(3)
    values = [
        None if index % 7 == 0 else float(value) for index, value in enumerate(rng.normal(size=60))
    ]
    frame = _frame(values)
    raw = frame["temperature"].fill_null(np.nan).to_numpy()

    assert rolling_median(frame, "temperature").to_list() == local_baseline(
        raw, Smoothing.TWO_SIDED
    )


# -- the imputers --------------------------------------------------------------


def test_knn_does_not_depend_on_the_units_a_variable_is_recorded_in() -> None:
    # The same record with pressure in pascals instead of hectopascals. Nothing about the
    # weather changed, so nothing about the imputation may. Unscaled, pressure's spread
    # grows a hundredfold and takes over the choice of neighbours.
    rng = np.random.default_rng(11)
    rows = 400
    temperature = rng.uniform(0.0, 30.0, size=rows)
    pressure = rng.uniform(1000.0, 1020.0, size=rows)
    humidity: list[float | None] = [float(value) for value in 90.0 - 2.0 * temperature]
    masked_rows = np.arange(0, rows, 20)
    for index in masked_rows:
        humidity[int(index)] = None

    hectopascals = knn_impute(_frame(temperature.tolist(), pressure.tolist(), humidity))
    pascals = knn_impute(_frame(temperature.tolist(), (pressure * 100.0).tolist(), humidity))

    assert pascals["humidity"].to_numpy()[masked_rows] == pytest.approx(
        hectopascals["humidity"].to_numpy()[masked_rows], rel=1e-9
    )


def test_the_imputers_answer_every_row_and_keep_observed_cells() -> None:
    rng = np.random.default_rng(5)
    rows = 120
    temperature: list[float | None] = [float(value) for value in 15.0 + rng.normal(size=rows)]
    pressure: list[float | None] = [float(value) for value in 1010.0 + rng.normal(size=rows)]
    humidity: list[float | None] = [float(value) for value in 60.0 + rng.normal(size=rows)]
    for index in (10, 50, 51):
        temperature[index] = None
        pressure[index] = None
        humidity[index] = None
    frame = _frame(temperature, pressure, humidity)

    for imputer in (knn_impute, mice_impute):
        out = imputer(frame)
        for variable, observed in (("temperature", temperature), ("pressure", pressure)):
            assert out[variable].null_count() == 0
            kept = [value for value in observed if value is not None]
            assert out[variable].filter(frame[variable].is_not_null()).to_list() == pytest.approx(
                kept
            )


def test_mice_is_deterministic_and_recovers_a_linear_relation() -> None:
    rng = np.random.default_rng(7)
    rows = 300
    temperature = rng.uniform(0.0, 30.0, size=rows)
    humidity = 90.0 - 2.0 * temperature
    observed: list[float | None] = [float(value) for value in humidity]
    for index in range(0, rows, 10):
        observed[index] = None
    frame = _frame(temperature.tolist(), (1010.0 + rng.normal(size=rows)).tolist(), observed)

    first = mice_impute(frame)["humidity"].to_numpy()
    second = mice_impute(frame)["humidity"].to_numpy()

    assert np.array_equal(first, second)
    gaps = np.arange(0, rows, 10)
    assert float(np.max(np.abs(first[gaps] - humidity[gaps]))) < 0.5


# -- scoring -------------------------------------------------------------------


def test_the_ranking_uses_only_rows_every_method_answered() -> None:
    truth = np.array([0.0, 0.0, 0.0, 0.0])
    estimates = {
        # Answers only the two easy rows, perfectly.
        "shy": np.array([0.0, 0.0, np.nan, np.nan]),
        # Answers all four; wrong by 1 on the easy rows, by 5 on the hard ones.
        "bold": np.array([1.0, 1.0, 5.0, 5.0]),
    }

    cell = score_cell(truth, estimates)

    assert cell.rows == 4
    assert cell.common_rows == 2
    assert cell.methods["shy"].answer_rate == 0.5
    assert cell.methods["shy"].mae == 0.0
    assert cell.methods["bold"].mae == 3.0
    assert cell.methods["bold"].common_mae == 1.0
    assert cell.methods["bold"].rmse == pytest.approx(math.sqrt(13.0))


def test_a_cell_with_no_common_rows_is_not_ranked() -> None:
    truth = np.array([0.0, 0.0])
    cell = score_cell(truth, {"a": np.array([1.0, np.nan]), "b": np.array([np.nan, 1.0])})

    assert cell.common_rows == 0
    assert cell.methods["a"].common_mae is None
    assert cell.methods["a"].mae == 1.0


def test_a_method_that_answers_nothing_has_no_error_rather_than_zero() -> None:
    cell = score_cell(np.array([1.0]), {"silent": np.array([np.nan])})

    assert cell.methods["silent"].answer_rate == 0.0
    assert cell.methods["silent"].mae is None
    assert cell.methods["silent"].rmse is None


def test_scoring_skips_rows_with_no_truth() -> None:
    cell = score_cell(np.array([np.nan, 2.0]), {"m": np.array([5.0, 3.0])})

    assert cell.rows == 1
    assert cell.methods["m"].mae == 1.0


def test_coverage_counts_truth_inside_the_interval_over_rows_that_have_one() -> None:
    truth = np.array([0.0, 5.0, 1.0, 9.0])
    low = np.array([-1.0, -1.0, np.nan, 8.0])
    high = np.array([1.0, 1.0, np.nan, 10.0])

    assert interval_coverage(truth, low, high) == pytest.approx(2.0 / 3.0)
    assert interval_coverage(np.array([1.0]), np.array([np.nan]), np.array([np.nan])) is None


# -- the val derivation --------------------------------------------------------


def test_inverse_mse_weights_favour_the_smaller_error() -> None:
    weights = inverse_mse_weights({"a": np.array([1.0, -1.0]), "b": np.array([2.0, -2.0, np.nan])})

    assert weights["a"] == pytest.approx(1.0)
    assert weights["b"] == pytest.approx(0.25)


def test_inverse_mse_weights_refuse_an_estimator_with_no_errors() -> None:
    with pytest.raises(ValueError, match="b"):
        inverse_mse_weights({"a": np.array([1.0]), "b": np.array([np.nan])})


def test_residual_quantiles_bound_the_central_ninety_percent() -> None:
    residuals = np.concatenate([np.arange(-50.0, 51.0), [np.nan]])

    low, high = residual_quantiles(residuals)

    assert low == pytest.approx(-45.0)
    assert high == pytest.approx(45.0)


def test_clean_probes_keep_clear_of_labels_by_a_day_either_side() -> None:
    times = pl.Series("time", _hours(300))
    labels = _labels(("temperature", 100, 110))

    # Every 49th row, minus 98, which sits inside [100 - 24, 110 + 24].
    assert clean_probe_rows(times, labels).tolist() == [0, 49, 147, 196, 245, 294]


def test_the_largest_qualifying_spread_wins_even_past_a_failing_one() -> None:
    # 40 rows at spread 1 corrected perfectly; 10 at spread 2 badly; 50 at spread 3
    # perfectly. tau=2 fails the budget, tau=3 passes it again and is the answer.
    spread = np.array([1.0] * 40 + [2.0] * 10 + [3.0] * 50)
    fused_error = np.array([0.0] * 40 + [9.0] * 10 + [0.0] * 50)
    baselines = {"interp": np.full(100, 1.0), "knn": np.full(100, 2.0)}

    assert derive_spread_threshold(spread, fused_error, baselines) == 3.0


def test_no_threshold_when_the_ensemble_never_matches_the_best_baseline() -> None:
    spread = np.linspace(0.0, 1.0, 100)
    fused_error = np.full(100, 2.0)
    baselines = {"interp": np.full(100, 1.0), "knn": np.full(100, 3.0)}

    assert derive_spread_threshold(spread, fused_error, baselines) is None


def test_a_threshold_needs_thirty_rows_behind_it() -> None:
    spread = np.array([0.1] * 29 + [5.0] * 71)
    fused_error = np.array([0.0] * 29 + [4.0] * 71)
    baselines = {"interp": np.full(100, 1.0)}

    assert derive_spread_threshold(spread, fused_error, baselines) is None


def test_rows_the_ensemble_did_not_answer_never_count_toward_the_gate() -> None:
    spread = np.array([np.nan] * 50 + [1.0] * 40)
    fused_error = np.array([np.nan] * 50 + [0.5] * 40)
    baselines = {"interp": np.full(90, 1.0)}

    assert derive_spread_threshold(spread, fused_error, baselines) == 1.0
