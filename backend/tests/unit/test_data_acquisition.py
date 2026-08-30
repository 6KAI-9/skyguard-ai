"""Unit tests for the pure, no-I/O parts of §6.1 acquisition
(`scripts/data_acquisition.py`).

File I/O (checksum computation, manifest read/write, Parquet round-trips)
belongs in `backend/tests/integration/test_data_acquisition_io.py` — the
`unit/` layout §2 of `docs/TEST_PLAN.md` documents is explicitly "no I/O".
"""

from __future__ import annotations

import datetime as dt

import pandas as pd
import polars as pl
import pytest
from data_acquisition import (
    STATIONS,
    StationSpec,
    fetch_station_series,
    to_canonical_frame,
)

from app.engine.units import is_valid_station_id

# --------------------------------------------------------------------------
# INDIA_BBOX: a coarse sanity bound, not a precise territorial claim. Every
# station in the registry must fall inside it or the registry entry is wrong.
# --------------------------------------------------------------------------
_INDIA_LAT_RANGE = (6.0, 38.0)
_INDIA_LON_RANGE = (68.0, 98.0)


class TestStationRegistry:
    """§6.2: 8-15 Indian stations spanning climate zones."""

    def test_has_at_least_eight_stations(self) -> None:
        assert len(STATIONS) >= 8

    def test_has_no_more_than_fifteen_stations(self) -> None:
        assert len(STATIONS) <= 15

    def test_every_internal_station_id_is_canonical(self) -> None:
        for station in STATIONS:
            assert is_valid_station_id(station.station_id), station.station_id

    def test_internal_station_ids_are_unique(self) -> None:
        ids = [s.station_id for s in STATIONS]
        assert len(ids) == len(set(ids))

    def test_meteostat_ids_are_unique(self) -> None:
        """Two internal stations pointing at the same external source would
        mean one station is silently duplicated data, not two real stations.
        """
        ids = [s.meteostat_id for s in STATIONS]
        assert len(ids) == len(set(ids))

    def test_every_station_falls_within_india(self) -> None:
        for station in STATIONS:
            assert _INDIA_LAT_RANGE[0] <= station.latitude <= _INDIA_LAT_RANGE[1]
            assert _INDIA_LON_RANGE[0] <= station.longitude <= _INDIA_LON_RANGE[1]

    def test_every_station_has_a_climate_zone_label(self) -> None:
        """The dataset card (§6.2) must say which climate zone each station
        represents; an empty label here would silently defeat that.
        """
        for station in STATIONS:
            assert station.climate_zone.strip() != ""

    def test_climate_zones_span_more_than_one_kind(self) -> None:
        """§6.2 names four target zones. Every station sharing one label would
        technically satisfy 'a climate_zone field exists' while failing the
        actual requirement to span zones.
        """
        zones = {s.climate_zone for s in STATIONS}
        assert len(zones) >= 3


class TestToCanonicalFrame:
    """The transform from Meteostat's pandas shape to this project's
    canonical schema — the one place that boundary crossing happens.
    """

    def _sample_meteostat_frame(self) -> pd.DataFrame:
        """A hand-built frame shaped exactly like `meteostat.hourly(...)
        .fetch()` returns: a tz-naive `DatetimeIndex` named "time" (documented
        UTC, per meteostat's own `timezone=None` default), float64 temp/pres,
        UInt8 rhum, plus columns this project does not use.
        """
        index = pd.DatetimeIndex(
            [
                dt.datetime(2024, 1, 1, 0, 0, 0),  # noqa: DTZ001 - meteostat's real shape is naive
                dt.datetime(2024, 1, 1, 1, 0, 0),  # noqa: DTZ001
            ],
            name="time",
        )
        return pd.DataFrame(
            {
                "temp": pd.array([10.8, 9.2], dtype="Float64"),
                "rhum": pd.array([95, 98], dtype="UInt8"),
                "pres": pd.array([1018.9, 1019.6], dtype="Float64"),
                "wspd": pd.array([5.0, 4.0], dtype="Float64"),  # not our concern
            },
            index=index,
        )

    def test_renames_to_the_canonical_column_names(self) -> None:
        df = to_canonical_frame(self._sample_meteostat_frame(), station_id="AWS-001")
        assert set(df.columns) == {"station_id", "time", "temperature", "pressure", "humidity"}

    def test_localizes_the_naive_index_to_utc(self) -> None:
        """meteostat's index is tz-naive but documented UTC. Passing it
        through naive would violate §6.5; assuming a different zone would
        silently shift every reading. UTC is asserted, not guessed.
        """
        df = to_canonical_frame(self._sample_meteostat_frame(), station_id="AWS-001")
        first = df["time"][0]
        assert first == dt.datetime(2024, 1, 1, 0, 0, 0, tzinfo=dt.UTC)

    def test_station_id_column_is_the_internal_id_not_the_meteostat_id(self) -> None:
        df = to_canonical_frame(self._sample_meteostat_frame(), station_id="AWS-007")
        assert df["station_id"].unique().to_list() == ["AWS-007"]

    def test_preserves_row_order_and_count(self) -> None:
        df = to_canonical_frame(self._sample_meteostat_frame(), station_id="AWS-001")
        assert df.height == 2
        assert df["temperature"].to_list() == [10.8, 9.2]
        assert df["humidity"].to_list() == [95.0, 98.0]
        assert df["pressure"].to_list() == [1018.9, 1019.6]

    def test_a_missing_reading_becomes_a_null_not_a_sentinel(self) -> None:
        """Meteostat reports gaps as NA, not a -999-style sentinel. The
        canonical frame must preserve that as an actual null — §10.1's own
        prose is explicit that a sentinel poisons downstream statistics, and
        this is the boundary where that could quietly happen if pandas' NA
        were coerced into a float on the way through.
        """
        raw = self._sample_meteostat_frame()
        raw.loc[raw.index[0], "temp"] = pd.NA
        df = to_canonical_frame(raw, station_id="AWS-001")
        assert df["temperature"][0] is None


class TestFetchStationSeriesFallback:
    """§1.1: never block the build on network availability — fall back to the
    synthetic generator and log the fallback loudly. Tested by injecting a
    failing fetch function rather than by disconnecting the network.
    """

    def _station(self) -> StationSpec:
        return StationSpec(
            station_id="AWS-999",
            meteostat_id="00000",
            name="Test Station",
            latitude=20.0,
            longitude=80.0,
            elevation_m=100,
            climate_zone="test",
        )

    def test_uses_the_live_fetch_when_it_succeeds(self) -> None:
        station = self._station()
        called = {}

        def fake_fetch(meteostat_id: str, start: dt.date, end: dt.date) -> pl.DataFrame:
            called["args"] = (meteostat_id, start, end)
            return pl.DataFrame(
                {
                    "station_id": ["AWS-999"],
                    "time": [dt.datetime(2024, 1, 1, tzinfo=dt.UTC)],
                    "temperature": [25.0],
                    "pressure": [1013.0],
                    "humidity": [60.0],
                }
            )

        df, source = fetch_station_series(
            station,
            start=dt.date(2024, 1, 1),
            end=dt.date(2024, 1, 1),
            seed=1,
            fetch_fn=fake_fetch,
        )
        assert source == "meteostat"
        assert df.height == 1
        assert called["args"] == (station.meteostat_id, dt.date(2024, 1, 1), dt.date(2024, 1, 1))

    def test_falls_back_to_the_generator_when_the_fetch_raises(self) -> None:
        station = self._station()

        def failing_fetch(meteostat_id: str, start: dt.date, end: dt.date) -> pl.DataFrame:
            raise ConnectionError("simulated network failure")

        df, source = fetch_station_series(
            station,
            start=dt.date(2024, 1, 1),
            end=dt.date(2024, 1, 2),
            seed=42,
            fetch_fn=failing_fetch,
        )
        assert source == "synthetic-fallback"
        assert df.height == 2 * 24
        assert set(df.columns) == {"station_id", "time", "temperature", "pressure", "humidity"}

    def test_the_fallback_is_deterministic_under_the_given_seed(self) -> None:
        station = self._station()

        def failing_fetch(meteostat_id: str, start: dt.date, end: dt.date) -> pl.DataFrame:
            raise ConnectionError("simulated network failure")

        first, _ = fetch_station_series(
            station,
            start=dt.date(2024, 1, 1),
            end=dt.date(2024, 1, 1),
            seed=7,
            fetch_fn=failing_fetch,
        )
        second, _ = fetch_station_series(
            station,
            start=dt.date(2024, 1, 1),
            end=dt.date(2024, 1, 1),
            seed=7,
            fetch_fn=failing_fetch,
        )
        assert first.equals(second)

    def test_the_fallback_logs_loudly(self, caplog: pytest.LogCaptureFixture) -> None:
        station = self._station()

        def failing_fetch(meteostat_id: str, start: dt.date, end: dt.date) -> pl.DataFrame:
            raise ConnectionError("simulated network failure")

        with caplog.at_level("WARNING"):
            fetch_station_series(
                station,
                start=dt.date(2024, 1, 1),
                end=dt.date(2024, 1, 1),
                seed=1,
                fetch_fn=failing_fetch,
            )
        assert any(
            "fallback" in record.message.lower() and station.station_id in record.message
            for record in caplog.records
        )
