"""I/O and assembly tests for NOAA ISD acquisition (`scripts/isd_acquisition.py`).

No network. Every test builds its own gzip payload from lines hand-constructed
to NOAA's field specification and injects it through `fetch_fn`, the same
seam `data_acquisition.py` uses to keep `make data`'s logic testable offline.

The behaviours asserted here are the ones real ISD files forced into
existence, each measured during ADR-0014 rather than imagined:

- A year of New Delhi holds 20,006 records of which 17,123 are FM-15 METAR,
  and **every one of those carries a missing sea-level pressure**. Keeping
  them would produce a dataset that is 86 per cent pressure-free.
- Srinagar has no bulk file at all for 2021, 2022 or 2023 — NCEI answers 404
  — while the other eight stations have all four years. A missing
  station-year must not abort the run.
- `curl` happily writes a 404's HTML body to a file named `.gz`. A payload
  that is not gzip must be refused loudly, never parsed as if it were data.
"""

from __future__ import annotations

import gzip
import logging
from pathlib import Path

import polars as pl
import pytest
from isd_acquisition import (
    ISD_SOURCE_NAME,
    STATIONS,
    build_station_frame,
    to_canonical_frame,
)
from isd_format import SYNOP_REPORT_TYPE, decompress_isd, parse_isd_lines

# --------------------------------------------------------------------------
# Line fixtures — hand-built to the published field positions, one per case.
# --------------------------------------------------------------------------

_PREFIX = "0053421810999992022"  # length prefix + USAF + WBAN + YYYY
_TAIL = "ADDAY101021AY201021MD1999999-0071MW1111REMSYN05242182"


def _line(
    *,
    month_day_hour: str,
    report_type: str = SYNOP_REPORT_TYPE,
    temperature: str = "+0056",
    temperature_quality: str = "1",
    dew_point: str = "+0042",
    dew_point_quality: str = "1",
    pressure: str = "10231",
    pressure_quality: str = "1",
) -> str:
    """Assemble one mandatory-section line at NOAA's exact field positions.

    `month_day_hour` is `MMDDHHMM`, appended to the fixed `2022` in `_PREFIX`.
    """
    line = (
        _PREFIX
        + month_day_hour
        + "4+28583+077200"
        + report_type
        + "+021199999V0202701N001019999999N001000199"
        + temperature
        + temperature_quality
        + dew_point
        + dew_point_quality
        + pressure
        + pressure_quality
        + _TAIL
    )
    assert len(line) == 105 + int(line[:4]), f"fixture is malformed: {len(line)}"
    return line


class TestParseIsdLines:
    def test_keeps_only_synop_records(self) -> None:
        """FM-15 METAR records carry no sea-level pressure, so they cannot
        exercise a detector built on T/P/RH coherence.
        """
        lines = [
            _line(month_day_hour="01010000"),
            _line(month_day_hour="01010030", report_type="FM-15", pressure="99999"),
            _line(month_day_hour="01010300"),
        ]
        records, stats = parse_isd_lines(lines)
        assert [r.report_type for r in records] == [SYNOP_REPORT_TYPE] * 2
        assert stats.other_report_types == 1

    def test_counts_unparseable_lines_rather_than_hiding_them(self) -> None:
        """A dropped line is fine; a silently dropped line is not. §1.1
        forbids a fallback that passes unnoticed, and this is one.
        """
        records, stats = parse_isd_lines([_line(month_day_hour="01010000"), "truncated"])
        assert len(records) == 1
        assert stats.unparseable == 1

    def test_deduplicates_repeated_timestamps_keeping_the_first(self) -> None:
        """Measured as zero at New Delhi 2022, but only for that station-year.
        Two rows at one timestamp would break the append-only observations
        table's `(station_id, observed_at)` uniqueness (ADR-0005) at ingest,
        which is a much worse place to discover it.
        """
        lines = [
            _line(month_day_hour="01010000", temperature="+0056"),
            _line(month_day_hour="01010000", temperature="+0099"),
        ]
        records, stats = parse_isd_lines(lines)
        assert len(records) == 1
        assert records[0].temperature == pytest.approx(5.6)
        assert stats.duplicate_timestamps == 1

    def test_returns_records_in_chronological_order(self) -> None:
        lines = [
            _line(month_day_hour="01010300"),
            _line(month_day_hour="01010000"),
        ]
        records, _ = parse_isd_lines(lines)
        assert [r.time.hour for r in records] == [0, 3]


class TestDecompressIsd:
    def test_reads_a_gzip_payload_into_lines(self) -> None:
        payload = gzip.compress(b"first\nsecond\n")
        assert decompress_isd(payload) == ["first", "second"]

    def test_refuses_a_payload_that_is_not_gzip(self) -> None:
        """The failure this actually prevents: NCEI answers 404 with an HTML
        body, and a naive download writes those bytes to `<station>.gz`.
        Parsing them yields zero records and an empty, plausible-looking file.
        """
        with pytest.raises(ValueError, match="not gzip"):
            decompress_isd(b"<!DOCTYPE html><html>404</html>")


class TestToCanonicalFrame:
    def test_matches_the_meteostat_canonical_columns_plus_the_flags(self) -> None:
        """The five canonical columns are identical to `data_acquisition`'s so
        the same downstream code reads both sources. The quality columns are
        the reason this dataset exists at all (§14.4) and are additive.
        """
        records, _ = parse_isd_lines([_line(month_day_hour="01010000")])
        frame = to_canonical_frame(records, station_id="AWS-001")
        assert frame.columns == [
            "station_id",
            "time",
            "temperature",
            "pressure",
            "humidity",
            "dew_point",
            "temperature_quality",
            "dew_point_quality",
            "pressure_quality",
        ]

    def test_stamps_the_internal_station_id(self) -> None:
        records, _ = parse_isd_lines([_line(month_day_hour="01010000")])
        frame = to_canonical_frame(records, station_id="AWS-001")
        assert frame["station_id"].to_list() == ["AWS-001"]

    def test_time_is_timezone_aware_utc(self) -> None:
        """§6.5: naive datetimes are refused everywhere in this project,
        because India is UTC+05:30 and a wrong guess shifts a reading by five
        and a half hours.
        """
        records, _ = parse_isd_lines([_line(month_day_hour="01010000")])
        frame = to_canonical_frame(records, station_id="AWS-001")
        assert frame.schema["time"] == pl.Datetime(time_unit="us", time_zone="UTC")

    def test_a_missing_value_stays_null_rather_than_becoming_a_sentinel(self) -> None:
        """§10.4 is explicit that one -999 poisons a 24-hour mean. Nulls
        travel; sentinels contaminate.
        """
        records, _ = parse_isd_lines([_line(month_day_hour="01010000", pressure="99999")])
        frame = to_canonical_frame(records, station_id="AWS-001")
        assert frame["pressure"].to_list() == [None]

    def test_preserves_the_raw_quality_character(self) -> None:
        records, _ = parse_isd_lines([_line(month_day_hour="01010000", temperature_quality="2")])
        frame = to_canonical_frame(records, station_id="AWS-001")
        assert frame["temperature_quality"].to_list() == ["2"]

    def test_an_empty_record_list_yields_an_empty_frame_with_the_right_schema(self) -> None:
        """A station with no usable year must still produce a typed frame, or
        the caller's concat fails on a schema mismatch rather than on the
        actual problem.
        """
        frame = to_canonical_frame([], station_id="AWS-001")
        assert frame.height == 0
        assert frame.schema["time"] == pl.Datetime(time_unit="us", time_zone="UTC")


class TestBuildStationFrame:
    def test_concatenates_every_available_year(self) -> None:
        station = STATIONS[0]

        def fetch(usaf: str, wban: str, year: int) -> bytes | None:
            hour = "00" if year == 2021 else "03"
            return gzip.compress(_line(month_day_hour=f"0101{hour}00").encode())

        frame, stats = build_station_frame(station, years=(2021, 2022), fetch_fn=fetch)
        assert frame.height == 2
        assert stats.years_present == (2021, 2022)

    def test_a_missing_station_year_is_skipped_not_fatal(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Srinagar really has no 2021-2023 file. Eight stations do. Aborting
        the run on the ninth would discard the other thirty-two station-years.
        """
        station = STATIONS[0]

        def fetch(usaf: str, wban: str, year: int) -> bytes | None:
            if year == 2021:
                return None
            return gzip.compress(_line(month_day_hour="01010000").encode())

        with caplog.at_level(logging.WARNING):
            frame, stats = build_station_frame(station, years=(2021, 2022), fetch_fn=fetch)

        assert frame.height == 1
        assert stats.years_missing == (2021,)
        assert "2021" in caplog.text

    def test_a_station_with_no_available_year_yields_an_empty_frame(self) -> None:
        station = STATIONS[0]
        frame, stats = build_station_frame(
            station, years=(2021,), fetch_fn=lambda usaf, wban, year: None
        )
        assert frame.height == 0
        assert stats.years_present == ()

    def test_a_corrupt_payload_fails_the_station_rather_than_the_run(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """Loudly, and without writing anything: half a station's years
        silently missing is worse than a station reported as failed.
        """
        station = STATIONS[0]

        def fetch(usaf: str, wban: str, year: int) -> bytes | None:
            return b"<!DOCTYPE html>404"

        with caplog.at_level(logging.ERROR):
            frame, stats = build_station_frame(station, years=(2021,), fetch_fn=fetch)

        assert frame.height == 0
        assert stats.years_failed == (2021,)
        assert "not gzip" in caplog.text


class TestVendoredOutputIsVerifiable:
    def test_the_manifest_entry_names_the_isd_source(self, tmp_path: Path) -> None:
        """`make data-verify` reads `source` back out. Meteostat rows say
        "meteostat"; these must not be mistakable for them.
        """
        import datetime as dt

        from data_acquisition import ManifestEntry, read_manifest, write_manifest

        manifest = tmp_path / "ISD_MANIFEST.json"
        entry = ManifestEntry(
            path="AWS-001.parquet",
            sha256="0" * 64,
            row_count=1,
            source=ISD_SOURCE_NAME,
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 9, 2, tzinfo=dt.UTC),
        )
        write_manifest([entry], manifest)
        assert read_manifest(manifest)[0].source == ISD_SOURCE_NAME
        assert ISD_SOURCE_NAME != "meteostat"
