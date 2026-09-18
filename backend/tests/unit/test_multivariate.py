"""Tests for §13.1's third estimator as a fitted regression (ADR-0048 finding 3).

The load-bearing test is `test_an_anti_correlated_companion_moves_the_estimate_the_right_way`.
The first implementation averaged the companions' signed shifts as if every one moved
with the suspect, so rising temperature -- which lowers RH -- pulled the temperature
estimate *down*. On a real station record its hourly change correlated negatively with
the truth. A regression learns the sign; this asserts that it did.
"""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import polars as pl
import pytest

from app.engine.multivariate import MultivariateModel, estimate, fit_multivariate

ROWS = 400
START = dt.datetime(2021, 1, 1, tzinfo=dt.UTC)


def _frame(
    temperature: list[float], pressure: list[float], humidity: list[float | None]
) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "time": [START + dt.timedelta(hours=index) for index in range(len(temperature))],
            "temperature": temperature,
            "pressure": pressure,
            "humidity": humidity,
        },
        schema_overrides=dict.fromkeys(("temperature", "pressure", "humidity"), pl.Float64),
    )


def _diurnal(rows: int = ROWS) -> pl.DataFrame:
    """Temperature on a daily cycle; RH falls as it warms; pressure on its own slow cycle.

    Aperiodic enough through the pressure term that the two companions are not
    collinear, which a regression with two features needs to be identifiable.
    """
    hours = np.arange(rows, dtype=np.float64)
    temperature = 25.0 + 5.0 * np.sin(2 * math.pi * hours / 24.0)
    pressure = 1010.0 + 2.0 * np.sin(2 * math.pi * hours / 12.0 + 1.0)
    humidity = 70.0 - 3.0 * (temperature - 25.0)
    return _frame(temperature.tolist(), pressure.tolist(), humidity.tolist())


def _array(series: pl.Series) -> np.ndarray:
    return np.asarray(series.cast(pl.Float64).to_numpy(), dtype=np.float64)


def test_an_anti_correlated_companion_moves_the_estimate_the_right_way() -> None:
    frame = _diurnal()
    model = fit_multivariate(frame, "temperature")
    guess = _array(estimate(model, frame))
    truth = _array(frame["temperature"])

    usable = np.isfinite(guess[1:]) & np.isfinite(guess[:-1])
    moved = np.diff(guess)[usable]
    actual = np.diff(truth)[usable]
    assert float(np.corrcoef(moved, actual)[0, 1]) > 0.9


def test_the_fit_learns_the_sign_and_size_of_a_known_linear_relation() -> None:
    """Humidity's deviation is exactly -3 times temperature's, so temperature's is -1/3 of RH's."""
    model = fit_multivariate(_diurnal(), "temperature")
    by_name = dict(zip(model.companions, model.coefficients, strict=True))
    assert by_name["humidity"] == pytest.approx(-1.0 / 3.0, abs=1e-6)
    assert by_name["pressure"] == pytest.approx(0.0, abs=1e-6)
    assert model.intercept == pytest.approx(0.0, abs=1e-6)


def test_it_reconstructs_a_clean_record_it_was_not_fitted_on() -> None:
    model = fit_multivariate(_diurnal(), "temperature")
    unseen = _diurnal(rows=ROWS + 48).tail(48)
    guess = _array(estimate(model, unseen))
    truth = _array(unseen["temperature"])
    usable = np.isfinite(guess)
    assert usable.sum() > 24
    assert np.max(np.abs(guess[usable] - truth[usable])) < 1e-6


def test_the_suspect_value_itself_never_enters_its_own_estimate() -> None:
    """§13.1: a single-sensor fault leaves the others intact -- so it must not feed itself."""
    frame = _diurnal()
    model = fit_multivariate(frame, "temperature")
    faulted = frame.with_columns(
        pl.when(pl.int_range(pl.len()) == 200)
        .then(pl.lit(99.0))
        .otherwise(pl.col("temperature"))
        .alias("temperature")
    )
    assert estimate(model, faulted)[200] == pytest.approx(estimate(model, frame)[200])


def test_no_estimate_without_the_companions_current_reading() -> None:
    frame = _diurnal()
    model = fit_multivariate(frame, "temperature")
    humidity = frame["humidity"].to_list()
    humidity[200] = None
    gapped = frame.with_columns(pl.Series("humidity", humidity, dtype=pl.Float64))
    assert estimate(model, gapped)[200] is None


def test_no_estimate_before_the_window_has_history() -> None:
    frame = _diurnal()
    model = fit_multivariate(frame, "temperature")
    assert estimate(model, frame)[0] is None


def test_it_is_deterministic() -> None:
    frame = _diurnal()
    first = estimate(fit_multivariate(frame, "temperature"), frame)
    second = estimate(fit_multivariate(frame, "temperature"), frame)
    assert first.to_list() == second.to_list()


def test_the_estimate_is_a_named_float_series_one_per_row() -> None:
    frame = _diurnal()
    result = estimate(fit_multivariate(frame, "humidity"), frame)
    assert result.name == "multivariate"
    assert result.dtype == pl.Float64
    assert result.len() == frame.height


def test_it_refuses_a_variable_that_is_not_measured() -> None:
    with pytest.raises(ValueError, match="measured"):
        fit_multivariate(_diurnal(), "dew_point")


def test_it_refuses_a_record_too_short_to_fit() -> None:
    with pytest.raises(ValueError, match="rows"):
        fit_multivariate(_diurnal(rows=10), "temperature")


def test_a_model_is_applied_only_to_the_variable_it_was_fitted_for() -> None:
    model = fit_multivariate(_diurnal(), "temperature")
    assert isinstance(model, MultivariateModel)
    assert model.variable == "temperature"
    assert set(model.companions) == {"pressure", "humidity"}
