"""Unit tests for the trailing rolling statistics (ROADMAP §10.3).

§10.3 asks for mean / std / **median / MAD** / min / max over 3, 6, 24 and 168
hours, and states the preference for the robust pair in the same breath as the
reason: "mean and std are themselves corrupted by the anomaly you're trying to
detect". `test_the_robust_pair_survives_a_spike_the_moment_pair_does_not` is
that sentence written as an assertion.

Every window is **trailing and inclusive of `t`** -- it spans `(t - w, t]` -- so
every value is computable from data at or before `t`. `TestCausality` pins that
directly rather than trusting the implementation to have used the right kernel.
"""

from __future__ import annotations

import datetime as dt
import math
import statistics

import polars as pl
import pytest

from app.engine.features.rolling import (
    ROLLING_STATISTICS,
    ROLLING_WINDOWS_HOURS,
    add_rolling,
    minimum_samples,
)

UTC = dt.UTC
START = dt.datetime(2024, 6, 1, tzinfo=UTC)


def _hourly(values: list[float | None], column: str = "temperature") -> pl.DataFrame:
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * len(values),
            "time": [START + dt.timedelta(hours=i) for i in range(len(values))],
            column: values,
        }
    )


def _roll(values: list[float | None], window: int = 3) -> pl.DataFrame:
    return add_rolling(_hourly(values), variables=("temperature",), windows=(window,))


class TestTheStatisticsThemselves:
    def test_the_rolling_median_is_the_median_of_the_trailing_window(self) -> None:
        out = _roll([1.0, 2.0, 3.0, 4.0, 10.0])

        assert out["temperature_rollmedian_3h"].to_list() == [None, None, 2.0, 3.0, 4.0]

    def test_the_rolling_mean_is_the_mean_of_the_trailing_window(self) -> None:
        out = _roll([1.0, 2.0, 3.0, 4.0, 10.0])

        assert out["temperature_rollmean_3h"].to_list() == pytest.approx(
            [None, None, 2.0, 3.0, 17.0 / 3.0], nan_ok=False
        )

    def test_the_rolling_min_and_max_bracket_the_trailing_window(self) -> None:
        out = _roll([1.0, 2.0, 3.0, 4.0, 10.0])

        assert out["temperature_rollmin_3h"].to_list() == [None, None, 1.0, 2.0, 3.0]
        assert out["temperature_rollmax_3h"].to_list() == [None, None, 3.0, 4.0, 10.0]

    def test_the_rolling_standard_deviation_is_the_sample_standard_deviation(self) -> None:
        """`statistics.stdev` is ddof = 1, which is what Polars' default means."""
        values = [1.0, 2.0, 3.0, 4.0, 10.0]
        out = _roll(values)

        got = out["temperature_rollstd_3h"].to_list()
        assert got[:2] == [None, None]
        for index in (2, 3, 4):
            assert got[index] == pytest.approx(statistics.stdev(values[index - 2 : index + 1]))

    def test_the_rolling_mad_is_the_median_absolute_deviation_from_the_window_median(
        self,
    ) -> None:
        """Hand-computed. Window [10, 12, 100]: median 12, deviations
        [2, 0, 88], whose median is 2 -- not 30, which is what a mean absolute
        deviation would give, and not 49.1, which is the standard deviation.
        """
        out = _roll([10.0, 12.0, 100.0])

        assert out["temperature_rollmad_3h"].to_list() == [None, None, 2.0]

    def test_the_rolling_mad_is_zero_on_a_constant_window(self) -> None:
        """A frozen sensor produces exactly this, and Channel E (§10.5) reads it
        as the variance-collapse signal -- so zero must be zero, not epsilon.
        """
        out = _roll([7.0, 7.0, 7.0, 7.0])

        assert out["temperature_rollmad_3h"].to_list() == [None, None, 0.0, 0.0]


class TestWhyTheRobustPairIsPreferred:
    def test_the_robust_pair_survives_a_spike_the_moment_pair_does_not(self) -> None:
        """§10.3's stated rationale, written as an assertion.

        Eleven steady readings then one gross spike. Across that window the
        median and MAD are almost unchanged, while the mean and the standard
        deviation are wrecked -- which is why a detector built on the moment
        pair stops seeing the very anomaly that moved its own reference.
        """
        steady = [20.0, 20.5, 20.2, 20.4, 20.1, 20.3, 20.6, 20.2, 20.0, 20.5, 20.3]
        clean = _roll([*steady, 20.4], window=12)
        spiked = _roll([*steady, 95.0], window=12)

        median_shift = abs(
            spiked["temperature_rollmedian_12h"][11] - clean["temperature_rollmedian_12h"][11]
        )
        mean_shift = abs(
            spiked["temperature_rollmean_12h"][11] - clean["temperature_rollmean_12h"][11]
        )
        mad_ratio = spiked["temperature_rollmad_12h"][11] / clean["temperature_rollmad_12h"][11]
        std_ratio = spiked["temperature_rollstd_12h"][11] / clean["temperature_rollstd_12h"][11]

        assert median_shift < 0.2
        assert mean_shift > 6.0
        assert mad_ratio < 1.5
        assert std_ratio > 20.0


class TestCausality:
    def test_no_rolling_value_changes_when_a_later_observation_changes(self) -> None:
        """The §16.2 invariant, checked at this module rather than only at the
        library boundary: a trailing window that accidentally centred itself
        would still pass every arithmetic test above.
        """
        base = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0]
        tampered = [*base[:5], 900.0, -900.0, 8.0]

        original = _roll(base)
        altered = _roll(tampered)

        for statistic in ROLLING_STATISTICS:
            column = f"temperature_roll{statistic}_3h"
            assert original[column].to_list()[:5] == altered[column].to_list()[:5]

    def test_the_window_includes_the_current_observation(self) -> None:
        """Trailing and inclusive: `(t - w, t]`. A window that excluded `t`
        would be equally causal but would mean something different, and
        Channel A (§10.5) scores `x_t` against this window.
        """
        out = _roll([5.0, 5.0, 11.0])

        assert out["temperature_rollmax_3h"][2] == 11.0


class TestPartialWindows:
    def test_a_window_below_the_coverage_floor_is_null_not_an_estimate(self) -> None:
        out = _roll([1.0, 2.0, 3.0, 4.0], window=4)

        assert out["temperature_rollmedian_4h"].to_list()[:3] == [None, None, None]
        assert out["temperature_rollmedian_4h"][3] == 2.5

    def test_the_coverage_floor_is_three_quarters_of_the_window(self) -> None:
        assert minimum_samples(3) == 3
        assert minimum_samples(6) == 5
        assert minimum_samples(24) == 18
        assert minimum_samples(168) == 126

    def test_nulls_inside_a_window_are_skipped_while_enough_remain(self) -> None:
        """A MISSING fault (§9.1) blanks values without removing rows. The
        statistic is computed over what was observed.
        """
        out = _roll([10.0, None, 20.0, 30.0, 40.0, 50.0], window=6)

        assert out["temperature_rollmedian_6h"][5] == 30.0

    def test_too_many_nulls_in_a_window_yields_null(self) -> None:
        out = _roll([10.0, None, None, None, 40.0, 50.0], window=6)

        assert out["temperature_rollmedian_6h"][5] is None

    def test_an_entirely_null_window_yields_null_rather_than_nan(self) -> None:
        out = _roll([None, None, None, None], window=3)

        for value in out["temperature_rollmad_3h"]:
            assert value is None or math.isfinite(value)
        assert out["temperature_rollmad_3h"].to_list() == [None, None, None, None]


class TestDeclaredSurface:
    def test_the_declared_windows_are_the_ones_roadmap_names(self) -> None:
        assert ROLLING_WINDOWS_HOURS == (3, 6, 24, 168)

    def test_the_declared_statistics_are_the_six_roadmap_names(self) -> None:
        assert set(ROLLING_STATISTICS) == {"mean", "std", "median", "mad", "min", "max"}

    def test_every_variable_gets_every_statistic_over_every_window(self) -> None:
        frame = _hourly([1.0] * 200).with_columns(pl.Series("pressure", [1000.0] * 200))

        out = add_rolling(frame, variables=("temperature", "pressure"))

        for variable in ("temperature", "pressure"):
            for statistic in ROLLING_STATISTICS:
                for window in ROLLING_WINDOWS_HOURS:
                    assert f"{variable}_roll{statistic}_{window}h" in out.columns

    def test_the_input_frame_is_never_mutated(self) -> None:
        frame = _hourly([1.0, 2.0, 3.0, 4.0])
        before = frame.clone()

        add_rolling(frame, variables=("temperature",), windows=(3,))

        assert frame.equals(before)
