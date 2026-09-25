"""ADR-0088 §1: the ERA5 reference is fetched as UTC hectopascals, and its agreement disclosed."""

from __future__ import annotations

import datetime as dt

import fetch_era5
import polars as pl
import pytest
from data_acquisition import STATIONS

UTC = dt.UTC


def _payload(values: list[float | None], unit: str = "hPa") -> dict[str, object]:
    times = [f"2024-01-01T{h:02d}:00" for h in range(len(values))]
    return {
        "hourly_units": {"pressure_msl": unit},
        "hourly": {"time": times, "pressure_msl": values},
    }


def test_the_request_asks_for_era5_in_utc_at_the_station() -> None:
    url = fetch_era5.build_url(STATIONS[0], dt.date(2021, 1, 1), dt.date(2024, 12, 31))

    assert "models=era5" in url
    assert "hourly=pressure_msl" in url
    assert "timezone=GMT" in url
    assert f"latitude={STATIONS[0].latitude}" in url
    assert "start_date=2021-01-01" in url and "end_date=2024-12-31" in url


def test_times_are_parsed_as_utc_and_nulls_survive() -> None:
    frame = fetch_era5.parse_archive(_payload([1010.0, None, 1011.5]))

    assert frame.schema == {"time": pl.Datetime("us", "UTC"), "era5_pressure_msl": pl.Float64}
    assert frame["time"][0] == dt.datetime(2024, 1, 1, 0, tzinfo=UTC)
    assert frame["era5_pressure_msl"].to_list() == [1010.0, None, 1011.5]


def test_a_payload_in_another_unit_is_refused() -> None:
    with pytest.raises(ValueError, match="hPa"):
        fetch_era5.parse_archive(_payload([101000.0], unit="Pa"))


def test_agreement_reports_centre_spread_and_near_identical_rows() -> None:
    times = [dt.datetime(2024, 1, 1, h, tzinfo=UTC) for h in range(4)]
    station = pl.DataFrame({"time": times, "pressure": [1010.0, 1011.0, 1012.0, 1013.0]})
    reference = pl.DataFrame({"time": times, "era5_pressure_msl": [1010.0, 1010.0, 1010.0, 1010.0]})

    summary = fetch_era5.agreement(station, reference)

    assert summary["rows"] == 4
    assert summary["median_hpa"] == pytest.approx(1.5)
    assert summary["near_identical_fraction"] == pytest.approx(0.25)
    assert summary["robust_spread_hpa"] > 0
