"""Unit tests for the causal temporal features (ROADMAP §10.3).

Lags, first differences and the 3-hour pressure tendency. Every expected value
here is hand-written from a frame small enough to read, not copied from output.

These features are shift-based, which is only equivalent to "the value six hours
ago" on a regular hourly grid. That equivalence is not assumed — it is enforced
by `require_regular_hourly_grid` and tested first, because a silently irregular
grid would make every lag in the library quietly mean something else.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.engine.features.temporal import (
    LAG_HOURS,
    add_differences,
    add_lags,
    add_pressure_tendency,
    require_regular_hourly_grid,
)

UTC = dt.UTC
START = dt.datetime(2024, 6, 1, tzinfo=UTC)


def _hourly(
    values: dict[str, list[float | None]], *, hours: list[int] | None = None
) -> pl.DataFrame:
    length = len(next(iter(values.values())))
    offsets = hours if hours is not None else list(range(length))
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * length,
            "time": [START + dt.timedelta(hours=h) for h in offsets],
            **values,
        }
    )


class TestGridValidation:
    def test_a_regular_hourly_grid_is_accepted(self) -> None:
        require_regular_hourly_grid(_hourly({"temperature": [1.0, 2.0, 3.0]}))

    def test_a_missing_hour_is_refused(self) -> None:
        frame = _hourly({"temperature": [1.0, 2.0, 3.0]}, hours=[0, 1, 3])

        with pytest.raises(ValueError, match="regular hourly grid"):
            require_regular_hourly_grid(frame)

    def test_an_out_of_order_frame_is_refused(self) -> None:
        frame = _hourly({"temperature": [1.0, 2.0, 3.0]}, hours=[0, 2, 1])

        with pytest.raises(ValueError, match="regular hourly grid"):
            require_regular_hourly_grid(frame)

    def test_a_duplicated_timestamp_is_refused(self) -> None:
        frame = _hourly({"temperature": [1.0, 2.0, 3.0]}, hours=[0, 1, 1])

        with pytest.raises(ValueError, match="regular hourly grid"):
            require_regular_hourly_grid(frame)

    def test_more_than_one_station_is_refused(self) -> None:
        frame = _hourly({"temperature": [1.0, 2.0]}).with_columns(
            pl.Series("station_id", ["AWS-001", "AWS-002"])
        )

        with pytest.raises(ValueError, match="single station"):
            require_regular_hourly_grid(frame)

    def test_a_single_row_is_accepted(self) -> None:
        """One observation has no interval to be irregular, and rejecting it
        would make the first row of a stream unprocessable."""
        require_regular_hourly_grid(_hourly({"temperature": [1.0]}))


class TestLags:
    def test_a_lag_column_holds_the_value_that_many_hours_earlier(self) -> None:
        frame = _hourly({"temperature": [10.0, 11.0, 12.0, 13.0, 14.0]})

        out = add_lags(frame, variables=("temperature",), lags=(1, 3))

        assert out["temperature_lag_1h"].to_list() == [None, 10.0, 11.0, 12.0, 13.0]
        assert out["temperature_lag_3h"].to_list() == [None, None, None, 10.0, 11.0]

    def test_the_head_of_a_lag_column_is_null_never_backfilled(self) -> None:
        """A backfilled head is future data wearing a past label — the exact
        leakage §14.1 says inflates every metric."""
        out = add_lags(
            _hourly({"temperature": [10.0, 11.0]}), variables=("temperature",), lags=(1,)
        )

        assert out["temperature_lag_1h"][0] is None

    def test_a_null_in_the_source_travels_into_the_lag_unchanged(self) -> None:
        out = add_lags(
            _hourly({"temperature": [10.0, None, 12.0]}), variables=("temperature",), lags=(1,)
        )

        assert out["temperature_lag_1h"].to_list() == [None, 10.0, None]

    def test_the_declared_lag_horizons_are_the_ones_roadmap_names(self) -> None:
        assert LAG_HOURS == (1, 2, 3, 6, 12, 24)

    def test_every_declared_variable_gets_every_declared_lag(self) -> None:
        frame = _hourly({"temperature": [1.0] * 30, "pressure": [2.0] * 30})

        out = add_lags(frame, variables=("temperature", "pressure"))

        for variable in ("temperature", "pressure"):
            for lag in LAG_HOURS:
                assert f"{variable}_lag_{lag}h" in out.columns


class TestFirstDifferences:
    def test_a_difference_column_is_this_value_minus_the_previous_one(self) -> None:
        out = add_differences(
            _hourly({"temperature": [10.0, 11.5, 11.0, 14.0]}), variables=("temperature",)
        )

        assert out["temperature_diff_1h"].to_list() == pytest.approx(
            [None, 1.5, -0.5, 3.0], nan_ok=False
        )

    def test_the_first_difference_is_null_not_zero(self) -> None:
        """Zero would assert "nothing changed", which is a claim the data does
        not support at the first row of a record."""
        out = add_differences(_hourly({"temperature": [10.0, 11.0]}), variables=("temperature",))

        assert out["temperature_diff_1h"][0] is None

    def test_a_null_neighbour_yields_a_null_difference(self) -> None:
        out = add_differences(
            _hourly({"temperature": [10.0, None, 12.0, 13.0]}), variables=("temperature",)
        )

        assert out["temperature_diff_1h"].to_list() == [None, None, None, 1.0]


class TestPressureTendency:
    def test_the_tendency_is_the_change_over_the_preceding_three_hours(self) -> None:
        """WMO's 3-hour pressure tendency: p(t) - p(t-3h), signed."""
        frame = _hourly({"pressure": [1010.0, 1009.5, 1008.0, 1006.2, 1005.0]})

        out = add_pressure_tendency(frame)

        assert out["pressure_tendency_3h"].to_list() == pytest.approx(
            [None, None, None, -3.8, -4.5], nan_ok=False
        )

    def test_a_falling_pressure_gives_a_negative_tendency(self) -> None:
        frame = _hourly({"pressure": [1010.0, 1009.0, 1008.0, 1000.0]})

        out = add_pressure_tendency(frame)

        assert out["pressure_tendency_3h"][3] == pytest.approx(-10.0)

    def test_the_first_three_rows_are_null(self) -> None:
        frame = _hourly({"pressure": [1010.0, 1009.0, 1008.0, 1007.0]})

        out = add_pressure_tendency(frame)

        assert out["pressure_tendency_3h"].to_list()[:3] == [None, None, None]


class TestFrameContract:
    def test_none_of_the_builders_mutate_their_input(self) -> None:
        frame = _hourly({"temperature": [10.0, 11.0, 12.0, 13.0], "pressure": [1.0] * 4})
        before = frame.clone()

        add_lags(frame, variables=("temperature",), lags=(1,))
        add_differences(frame, variables=("temperature",))
        add_pressure_tendency(frame)

        assert frame.equals(before)
