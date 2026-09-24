"""Unit tests for the remaining §10.3 feature families.

Cyclic time, the station-relative climatology z-score, run-length state, and the
cross-variable sign product.

The climatology tests carry the weight here. §10.3 asks for a z-score "against
that station's own climatology for that hour-of-day and month -- not a global
threshold", and the obvious implementation of that sentence computes the cell
mean over the whole record, which is leakage: the value at `t` would have
contributed to the reference it is scored against, and every anomaly would have
quietly deflated its own z-score. `TestClimatologyIsCausal` is what stops that
implementation from passing.
"""

from __future__ import annotations

import datetime as dt
import math
import random
import statistics

import polars as pl
import pytest

from app.engine.features import build_features
from app.engine.features.context import (
    MINIMUM_CLIMATOLOGY_SAMPLES,
    add_climatology_z,
    add_cross_variable,
    add_run_lengths,
    climatology_prior,
)
from app.engine.features.cyclic import add_cyclic_time
from app.engine.features.temporal import FEATURE_VARIABLES

UTC = dt.UTC


def _at(start: dt.datetime, values: dict[str, list[float | None]]) -> pl.DataFrame:
    length = len(next(iter(values.values())))
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * length,
            "time": [start + dt.timedelta(hours=i) for i in range(length)],
            **values,
        }
    )


def _daily_cell(values: list[float | None]) -> pl.DataFrame:
    """One observation per day at the same hour, so every row shares a cell."""
    start = dt.datetime(2024, 5, 1, 9, tzinfo=UTC)
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * len(values),
            "time": [start + dt.timedelta(days=index) for index in range(len(values))],
            "temperature": values,
        }
    )


class TestCyclicTime:
    def test_midnight_sits_at_the_start_of_the_daily_circle(self) -> None:
        out = add_cyclic_time(_at(dt.datetime(2024, 3, 10, tzinfo=UTC), {"temperature": [1.0]}))

        assert out["hour_sin"][0] == pytest.approx(0.0, abs=1e-15)
        assert out["hour_cos"][0] == pytest.approx(1.0, abs=1e-15)

    def test_six_and_eighteen_hundred_are_opposite_points_on_the_daily_circle(self) -> None:
        frame = _at(dt.datetime(2024, 3, 10, 6, tzinfo=UTC), {"temperature": [1.0] * 13})

        out = add_cyclic_time(frame)

        assert out["hour_sin"][0] == pytest.approx(1.0)
        assert out["hour_sin"][12] == pytest.approx(-1.0)
        assert out["hour_cos"][0] == pytest.approx(0.0, abs=1e-15)
        assert out["hour_cos"][12] == pytest.approx(0.0, abs=1e-15)

    def test_the_daily_encoding_wraps_so_that_2300_is_adjacent_to_0000(self) -> None:
        """The whole reason for sin/cos rather than a raw hour: hour 23 and
        hour 0 are one hour apart, and a linear encoding says they are 23.
        """
        frame = _at(dt.datetime(2024, 3, 10, 23, tzinfo=UTC), {"temperature": [1.0, 1.0]})

        out = add_cyclic_time(frame)

        distance = math.dist(
            (out["hour_sin"][0], out["hour_cos"][0]), (out["hour_sin"][1], out["hour_cos"][1])
        )
        assert distance == pytest.approx(2 * math.sin(math.pi / 24))

    def test_the_day_of_year_encoding_uses_the_ordinal_day(self) -> None:
        """1 January is day 1, so the annual circle starts one step in --
        `sin(2*pi/365)`, not zero.
        """
        out = add_cyclic_time(_at(dt.datetime(2024, 1, 1, tzinfo=UTC), {"temperature": [1.0]}))

        assert out["doy_sin"][0] == pytest.approx(math.sin(2 * math.pi / 365))
        assert out["doy_cos"][0] == pytest.approx(math.cos(2 * math.pi / 365))

    def test_every_cyclic_value_lies_on_the_unit_circle(self) -> None:
        frame = _at(dt.datetime(2024, 6, 15, tzinfo=UTC), {"temperature": [1.0] * 100})

        out = add_cyclic_time(frame)

        for row in out.iter_rows(named=True):
            assert row["hour_sin"] ** 2 + row["hour_cos"] ** 2 == pytest.approx(1.0)
            assert row["doy_sin"] ** 2 + row["doy_cos"] ** 2 == pytest.approx(1.0)


class TestClimatologyIsCausal:
    def test_the_reference_excludes_the_observation_being_scored(self) -> None:
        """Otherwise an anomaly deflates its own z-score by contributing to the
        mean it is measured against.
        """
        ordinary = [20.0, 21.0, 20.5, 19.5, 20.2, 20.8, 19.8, 20.4, 20.1, 20.6, 19.9, 20.3]
        values: list[float | None] = [*ordinary, 60.0]

        out = add_climatology_z(_daily_cell(values), variables=("temperature",))

        expected = (60.0 - statistics.fmean(ordinary)) / statistics.stdev(ordinary)
        assert out["temperature_climatology_z"][12] == pytest.approx(expected)

    def test_a_later_observation_never_changes_an_earlier_z_score(self) -> None:
        values: list[float | None] = [
            20.0,
            21.0,
            20.5,
            19.5,
            20.2,
            20.8,
            19.8,
            20.4,
            20.1,
            20.6,
            19.9,
            20.3,
            20.7,
        ]
        tampered: list[float | None] = [*values, 900.0]

        original = add_climatology_z(_daily_cell(values), variables=("temperature",))
        altered = add_climatology_z(_daily_cell(tampered), variables=("temperature",))

        assert (
            original["temperature_climatology_z"].to_list()
            == altered["temperature_climatology_z"].to_list()[:13]
        )

    def test_a_cell_with_too_few_prior_observations_scores_null(self) -> None:
        """A z-score against three prior readings is noise wearing a number's
        clothes. Null says "no climatology yet", which a consumer can see.
        """
        values: list[float | None] = [20.0 + index for index in range(30)]

        out = add_climatology_z(_daily_cell(values), variables=("temperature",))

        assert (
            out["temperature_climatology_z"].to_list()[:MINIMUM_CLIMATOLOGY_SAMPLES]
            == [None] * MINIMUM_CLIMATOLOGY_SAMPLES
        )
        assert out["temperature_climatology_z"][MINIMUM_CLIMATOLOGY_SAMPLES] is not None

    def test_a_cell_with_no_spread_scores_null_rather_than_dividing_by_zero(self) -> None:
        values: list[float | None] = [20.0] * 30

        out = add_climatology_z(_daily_cell(values), variables=("temperature",))

        assert all(value is None for value in out["temperature_climatology_z"])

    def test_a_null_observation_neither_scores_nor_enters_the_reference(self) -> None:
        ordinary = [20.0, 21.0, 20.5, 19.5, 20.2, 20.8, 19.8, 20.4, 20.1, 20.6, 19.9, 20.3]
        values: list[float | None] = [*ordinary, None, 60.0]

        out = add_climatology_z(_daily_cell(values), variables=("temperature",))

        expected = (60.0 - statistics.fmean(ordinary)) / statistics.stdev(ordinary)
        assert out["temperature_climatology_z"][12] is None
        assert out["temperature_climatology_z"][13] == pytest.approx(expected)

    def test_each_hour_of_the_day_is_scored_against_its_own_cell(self) -> None:
        """A station at 40 degC at noon and 20 degC at midnight is not anomalous
        at either hour. Scored against one global mean, both look extreme; each
        scored against its own hour, neither does.
        """
        hourly: list[float | None] = []
        for _ in range(30):
            hourly.extend([20.0 + 10.0 * math.sin(2 * math.pi * hour / 24) for hour in range(24)])
        frame = _at(dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": hourly})

        out = add_climatology_z(frame, variables=("temperature",))

        # Every cell repeats exactly, so no cell has spread and nothing scores.
        # A global reference would have scored the noon and midnight rows near
        # +/- 1.4 despite both being the station's ordinary behaviour.
        assert all(value is None for value in out["temperature_climatology_z"])


def _noisy_hourly(days: int, *, seed: int = 11) -> pl.DataFrame:
    """Hourly readings with a diurnal cycle and noise, starting mid-May.

    Starting mid-May puts the window the tests cut into two months, so both
    "cell carried by the prior" and "cell the prior never saw" are exercised.
    """
    rng = random.Random(seed)
    start = dt.datetime(2024, 5, 10, tzinfo=UTC)
    hours = days * 24
    temperature: list[float | None] = [
        20.0 + 6.0 * math.sin(2 * math.pi * (index % 24) / 24) + rng.gauss(0.0, 1.5)
        for index in range(hours)
    ]
    temperature[30] = None  # a gap inside the prior must stay out of its counts
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * hours,
            "time": [start + dt.timedelta(hours=index) for index in range(hours)],
            "temperature": temperature,
            "pressure": [1010.0 + rng.gauss(0.0, 2.0) for _ in range(hours)],
            "humidity": [min(100.0, max(5.0, 60.0 + rng.gauss(0.0, 8.0))) for _ in range(hours)],
        }
    )


class TestClimatologyPrior:
    """Live scoring sees a short window; the benchmark saw the whole record.

    Without a prior, a 169-hour window holds at most seven readings per (month,
    hour) cell, below `MINIMUM_CLIMATOLOGY_SAMPLES`, so every climatology z in
    it is null -- and the channels that read it go quiet. The prior carries the
    earlier record's running totals in, so a window scores what the full record
    would have scored at the same rows.
    """

    def test_a_window_seeded_with_its_earlier_record_scores_as_the_full_record(self) -> None:
        frame = _noisy_hourly(40)
        cut = 25 * 24 + 7
        variables = ("temperature",)

        full = add_climatology_z(frame, variables=variables)
        prior = climatology_prior(frame.slice(0, cut), variables=variables)
        seeded = add_climatology_z(frame.slice(cut), variables=variables, prior=prior)

        expected = full["temperature_climatology_z"].to_list()[cut:]
        actual = seeded["temperature_climatology_z"].to_list()
        assert sum(value is not None for value in expected) > 0
        assert [value is None for value in actual] == [value is None for value in expected]
        assert [v for v in actual if v is not None] == pytest.approx(
            [v for v in expected if v is not None], rel=1e-9, abs=1e-9
        )

    def test_an_unseeded_short_window_has_no_climatology(self) -> None:
        """The failure the prior exists to fix, pinned so it stays understood."""
        frame = _noisy_hourly(40).slice(25 * 24, 169)

        out = add_climatology_z(frame, variables=("temperature",))

        assert all(value is None for value in out["temperature_climatology_z"])


class TestBuildFeaturesHistory:
    def test_history_at_or_after_the_window_start_never_enters_the_reference(self) -> None:
        """The served record can overlap the history (the demo replays its last
        year). A row from the window itself, or later, inside the reference is
        the leakage `add_climatology_z` exists to prevent.
        """
        frame = _noisy_hourly(40)
        cut = 25 * 24
        window = frame.slice(cut, 169)
        start = window["time"][0]

        honest = build_features(window, history=frame.filter(pl.col("time") < start))
        tampered_history = frame.with_columns(
            pl.when(pl.col("time") >= start)
            .then(pl.col("temperature") + 500.0)
            .otherwise(pl.col("temperature"))
            .alias("temperature")
        )
        leaked = build_features(window, history=tampered_history)

        column = "temperature_climatology_z"
        assert honest[column].null_count() < honest.height
        assert leaked[column].to_list() == honest[column].to_list()

    def test_history_seeds_every_climatology_variable_including_derived_ones(self) -> None:
        frame = _noisy_hourly(40)
        window = frame.slice(25 * 24, 169)

        out = build_features(window, history=frame.slice(0, 25 * 24))

        for variable in FEATURE_VARIABLES:
            assert out[f"{variable}_climatology_z"].null_count() < out.height, variable


class TestRunLengths:
    def test_identical_consecutive_values_count_up(self) -> None:
        """A frozen sensor (§9.1) is exactly this signal."""
        frame = _at(
            dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": [20.0, 20.0, 20.0, 21.0, 21.0]}
        ).with_columns(pl.Series("temperature_rollmedian_24h", [20.0] * 5))

        out = add_run_lengths(frame, variables=("temperature",))

        assert out["temperature_identical_run"].to_list() == [1, 2, 3, 1, 2]

    def test_a_null_breaks_an_identical_run_and_scores_null_itself(self) -> None:
        frame = _at(
            dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": [20.0, 20.0, None, 20.0, 20.0]}
        ).with_columns(pl.Series("temperature_rollmedian_24h", [20.0] * 5))

        out = add_run_lengths(frame, variables=("temperature",))

        assert out["temperature_identical_run"].to_list() == [1, 2, None, 1, 2]

    def test_consecutive_missing_values_count_up_and_reset_on_an_observation(self) -> None:
        frame = _at(
            dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": [20.0, None, None, None, 21.0]}
        ).with_columns(pl.Series("temperature_rollmedian_24h", [20.0] * 5))

        out = add_run_lengths(frame, variables=("temperature",))

        assert out["temperature_missing_run"].to_list() == [0, 1, 2, 3, 0]

    def test_same_sign_deviations_from_the_trailing_median_count_up(self) -> None:
        """§10.3's "consecutive same-sign residuals". Before Channel C exists
        (§10.5, P4) the available residual is the deviation from the station's
        own trailing median, which is what this column is named after.
        """
        frame = _at(
            dt.datetime(2024, 5, 1, tzinfo=UTC),
            {"temperature": [11.0, 12.0, 13.0, 9.0, 8.0, 14.0]},
        ).with_columns(pl.Series("temperature_rollmedian_24h", [10.0] * 6))

        out = add_run_lengths(frame, variables=("temperature",))

        assert out["temperature_same_sign_run_24h"].to_list() == [1, 2, 3, 1, 2, 1]

    def test_the_same_sign_run_needs_its_trailing_median_column(self) -> None:
        frame = _at(dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": [1.0, 2.0]})

        with pytest.raises(ValueError, match="temperature_rollmedian_24h"):
            add_run_lengths(frame, variables=("temperature",))


def _sign_product(
    temperature_diff: list[float | None], humidity_diff: list[float | None]
) -> pl.Series:
    frame = _at(
        dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": [1.0] * len(temperature_diff)}
    ).with_columns(
        pl.Series("temperature_diff_1h", temperature_diff, dtype=pl.Float64),
        pl.Series("humidity_diff_1h", humidity_diff, dtype=pl.Float64),
    )
    return add_cross_variable(frame)["delta_t_delta_rh_sign"]


class TestCrossVariable:
    def test_warming_with_falling_humidity_gives_a_negative_sign_product(self) -> None:
        """The ordinary daytime signature: one air mass warming, so relative
        humidity falls while vapour pressure holds.
        """
        out = _sign_product([None, 1.0], [None, -3.0])

        assert out[1] == -1.0

    def test_warming_with_rising_humidity_gives_a_positive_sign_product(self) -> None:
        out = _sign_product([None, 1.0], [None, 3.0])

        assert out[1] == 1.0

    def test_an_unchanged_variable_gives_a_zero_product(self) -> None:
        out = _sign_product([None, 0.0], [None, 3.0])

        assert out[1] == 0.0

    def test_a_null_difference_gives_a_null_product(self) -> None:
        out = _sign_product([None, 1.0], [None, None])

        assert out[0] is None
        assert out[1] is None

    def test_the_cross_variable_builder_needs_its_difference_columns(self) -> None:
        frame = _at(dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": [1.0, 2.0]})

        with pytest.raises(ValueError, match="temperature_diff_1h"):
            add_cross_variable(frame)


class TestFrameContract:
    def test_none_of_the_builders_mutate_their_input(self) -> None:
        frame = _at(
            dt.datetime(2024, 5, 1, tzinfo=UTC), {"temperature": [20.0, 20.0, 21.0]}
        ).with_columns(
            pl.Series("temperature_rollmedian_24h", [20.0, 20.0, 20.0]),
            pl.Series("temperature_diff_1h", [None, 0.0, 1.0], dtype=pl.Float64),
            pl.Series("humidity_diff_1h", [None, 1.0, -1.0], dtype=pl.Float64),
        )
        before = frame.clone()

        add_cyclic_time(frame)
        add_climatology_z(frame, variables=("temperature",))
        add_run_lengths(frame, variables=("temperature",))
        add_cross_variable(frame)

        assert frame.equals(before)
