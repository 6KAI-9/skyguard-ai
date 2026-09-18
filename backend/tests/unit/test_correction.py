"""Tests for §13.1's ensemble and §13.2's confidence gate (ADR-0042).

`docs/TESTING_MATRIX.md` named this file before it existed, for **TM-14**: a
low-confidence correction case must be "routed to manual review, **not** auto-corrected".

Two tests here carry more than the rest:

* `test_a_missing_input_routes_to_review_rather_than_auto_correcting` — the gate's
  default is refusal. The usual failure is a confidence computed from inputs that were
  silently zero, passing a threshold comparison for the wrong reason.
* `test_forecast_only_is_the_default_and_ignores_the_future` — §13.1 makes two-sided
  smoothing valid for historical correction and invalid for streaming. A default that
  leaked the future would inflate every §13.4 number with nothing downstream revealing it.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest

from app.engine.correction import (
    MAX_INTERVAL_WIDTH,
    MAX_SPREAD,
    MEASURED_VARIABLES,
    CorrectionResult,
    Decision,
    Smoothing,
    correct,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)
ROWS = 72

#: Inverse-MSE weights, as §13.1 requires them: measured on clean val by the caller.
WEIGHTS = {"temporal": 0.5, "local": 0.3, "multivariate": 0.2}
QUANTILES = (-1.0, 1.0)
HEALTHY = {"temperature": 95.0, "pressure": 95.0, "humidity": 95.0}


def _frame(temperature: list[float | None] | None = None) -> pl.DataFrame:
    base = [20.0 + 0.1 * (index % 4) for index in range(ROWS)]
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * ROWS,
            "time": [START + dt.timedelta(hours=index) for index in range(ROWS)],
            "temperature": temperature if temperature is not None else base,
            "pressure": [1010.0 + 0.1 * (index % 4) for index in range(ROWS)],
            "humidity": [60.0 + 0.1 * (index % 4) for index in range(ROWS)],
        },
        schema_overrides={
            "temperature": pl.Float64,
            "pressure": pl.Float64,
            "humidity": pl.Float64,
        },
    )


def _temporal(value: float = 20.15) -> pl.Series:
    return pl.Series("temporal", [value] * ROWS, dtype=pl.Float64)


def _multivariate(value: float = 20.1) -> pl.Series:
    """The fitted regression's estimate, supplied by the caller as Channel C's is (ADR-0048)."""
    return pl.Series("multivariate", [value] * ROWS, dtype=pl.Float64)


def _run(frame: pl.DataFrame, **kwargs: object) -> CorrectionResult:
    defaults: dict[str, object] = {
        "variable": "temperature",
        "temporal": _temporal(),
        "multivariate": _multivariate(),
        "weights": WEIGHTS,
        "residual_quantiles": QUANTILES,
        "health": HEALTHY,
    }
    defaults.update(kwargs)
    return correct(frame, **defaults)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# TM-14 and the gate's default (ADR-0042 decision 1)
# ---------------------------------------------------------------------------


def test_tm14_a_low_confidence_case_is_routed_to_review_not_corrected() -> None:
    """Estimators that disagree wildly must never auto-correct."""
    result = _run(_frame(), temporal=pl.Series("t", [95.0] * ROWS, dtype=pl.Float64))

    assert result.decision[40] == Decision.MANUAL_REVIEW
    assert result.corrected[40] is None


def test_a_confident_agreeing_case_is_auto_corrected() -> None:
    result = _run(_frame())
    assert result.decision[40] == Decision.AUTO_CORRECT
    assert result.corrected[40] is not None


def test_a_missing_input_routes_to_review_rather_than_auto_correcting() -> None:
    """The gate is reached only when every condition is affirmatively satisfied.

    An absent estimator must not become a zero that sails through a comparison.
    """
    temporal = _temporal().to_list()
    temporal[40] = None
    result = _run(_frame(), temporal=pl.Series("t", temporal, dtype=pl.Float64))

    assert result.decision[40] == Decision.MANUAL_REVIEW


def test_an_unhealthy_contributing_sensor_blocks_auto_correction() -> None:
    """§13.2's third condition: the sensors doing the reconstructing must be sound."""
    result = _run(_frame(), health={**HEALTHY, "pressure": 10.0})
    assert result.decision[40] == Decision.MANUAL_REVIEW


def test_a_wide_interval_blocks_auto_correction() -> None:
    result = _run(_frame(), residual_quantiles=(-50.0, 50.0))
    assert result.decision[40] == Decision.MANUAL_REVIEW


def test_the_shipped_thresholds_are_one_per_variable() -> None:
    """One spread limit across degrees, hectopascals and percent is a unit error (ADR-0043)."""
    assert set(MAX_SPREAD) == set(MEASURED_VARIABLES)
    assert set(MAX_INTERVAL_WIDTH) == set(MEASURED_VARIABLES)


def test_the_shipped_thresholds_are_the_latest_derivation_on_val() -> None:
    """§13.2: "chosen on val ... not by eyeballing". The code must match the run that chose them.

    Read from the newest committed §13.4 results file rather than restated here, so a
    re-derivation that is not carried into the engine fails, and so does an edit to the
    engine that no run produced.
    """
    results = sorted((REPO_ROOT / "benchmarks" / "results").glob("*-correction.json"))
    assert results, "no §13.4 results file is committed; the thresholds have no derivation"
    derivation = json.loads(results[-1].read_text(encoding="utf-8"))["results"]["derivation"]

    for variable in MEASURED_VARIABLES:
        assert MAX_SPREAD[variable] == derivation[variable]["tau_spread"]
        assert MAX_INTERVAL_WIDTH[variable] == derivation[variable]["tau_width"]


def test_thresholds_handed_in_replace_the_shipped_ones() -> None:
    """§13.4 derives the gate on val and applies it to test through this same code path."""
    disagreeing = pl.Series("t", [95.0] * ROWS, dtype=pl.Float64)

    loosened = _run(_frame(), temporal=disagreeing, max_spread=100.0, max_interval_width=10.0)
    tightened = _run(_frame(), max_spread=0.0)

    assert loosened.decision[40] == Decision.AUTO_CORRECT
    assert tightened.decision[40] == Decision.MANUAL_REVIEW


# ---------------------------------------------------------------------------
# Two-sidedness is a mode (decision 2)
# ---------------------------------------------------------------------------


def test_forecast_only_is_the_default_and_ignores_the_future() -> None:
    """The restrictive mode is the default. A leak here inflates every §13.4 number."""
    values: list[float | None] = [20.0] * ROWS
    after: list[float | None] = list(values)
    for index in range(41, ROWS):
        after[index] = 900.0

    baseline = _run(_frame(values))
    with_future = _run(_frame(after))

    assert baseline.local[40] == pytest.approx(with_future.local[40])


def test_two_sided_must_be_asked_for_and_then_uses_both_sides() -> None:
    """Checked at an early row, where the forward half of the window can dominate.

    Mid-series it cannot: with a symmetric window the trailing half plus the row
    itself always outnumbers the forward half, so a median could not move however
    wildly the future behaved. That is a property of the median, not evidence that
    the mode does nothing -- and asserting it at row 40 would have tested nothing
    while appearing to test the leak.
    """
    row = 5
    values: list[float | None] = [20.0] * ROWS
    after: list[float | None] = list(values)
    for index in range(row + 1, ROWS):
        after[index] = 40.0

    baseline = _run(_frame(values), smoothing=Smoothing.TWO_SIDED)
    with_future = _run(_frame(after), smoothing=Smoothing.TWO_SIDED)
    assert baseline.local[row] != pytest.approx(with_future.local[row])

    # ...and the default mode is untouched by the same future.
    default_baseline = _run(_frame(values))
    default_future = _run(_frame(after))
    assert default_baseline.local[row] == pytest.approx(default_future.local[row])


# ---------------------------------------------------------------------------
# Fusion, interval and governance (decisions 3, 4)
# ---------------------------------------------------------------------------


def test_the_fused_estimate_is_the_inverse_mse_weighted_blend() -> None:
    result = _run(_frame())
    row = 40
    parts = {
        "temporal": result.temporal[row],
        "local": result.local[row],
        "multivariate": result.multivariate[row],
    }
    total = sum(WEIGHTS[name] for name, value in parts.items() if value is not None)
    expected = (
        sum(WEIGHTS[name] * float(value) for name, value in parts.items() if value is not None)
        / total
    )
    assert result.fused[row] == pytest.approx(expected)


def test_the_interval_comes_from_the_empirical_quantiles_handed_in() -> None:
    result = _run(_frame())
    row = 40
    assert result.low[row] == pytest.approx(float(result.fused[row]) + QUANTILES[0])
    assert result.high[row] == pytest.approx(float(result.fused[row]) + QUANTILES[1])


def test_the_raw_frame_is_never_mutated() -> None:
    """§13.3: raw is never mutated. The property a refactor breaks silently."""
    frame = _frame()
    before = frame.clone()
    _run(frame)
    assert frame.equals(before)


def test_confidence_is_absent_where_nothing_could_be_estimated() -> None:
    blank = pl.Series("t", [None] * ROWS, dtype=pl.Float64)
    result = _run(_frame([None] * ROWS), temporal=blank)
    assert result.decision[40] == Decision.MANUAL_REVIEW
    assert result.confidence[40] is None


def test_every_row_carries_a_decision() -> None:
    result = _run(_frame())
    assert len(result.decision) == ROWS
    assert set(result.decision.to_list()) <= {Decision.AUTO_CORRECT, Decision.MANUAL_REVIEW}


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


def test_it_refuses_an_unknown_variable() -> None:
    with pytest.raises(ValueError, match="humidex"):
        _run(_frame(), variable="humidex")


def test_it_refuses_weights_that_are_not_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        _run(_frame(), weights={**WEIGHTS, "local": 0.0})


def test_it_refuses_a_reversed_interval() -> None:
    with pytest.raises(ValueError, match="ordered"):
        _run(_frame(), residual_quantiles=(1.0, -1.0))


# ---------------------------------------------------------------------------
# The multivariate estimate is supplied, not improvised (ADR-0048 finding 3)
# ---------------------------------------------------------------------------


def test_the_multivariate_estimate_is_the_one_handed_in() -> None:
    """The in-module estimator was sign-blind; the fitted one arrives from the caller."""
    result = _run(_frame(), multivariate=_multivariate(21.7))
    assert result.multivariate[40] == pytest.approx(21.7)


def test_a_missing_multivariate_estimate_routes_to_review() -> None:
    values = _multivariate().to_list()
    values[40] = None
    result = _run(_frame(), multivariate=pl.Series("m", values, dtype=pl.Float64))
    assert result.decision[40] == Decision.MANUAL_REVIEW
    assert result.corrected[40] is None
