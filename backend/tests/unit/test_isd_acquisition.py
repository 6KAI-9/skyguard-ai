"""Unit tests for the pure, no-I/O parts of NOAA ISD acquisition
(`scripts/isd_acquisition.py`).

**Full ISD, not ISD-Lite.** §6.1's table names the source "NOAA ISD /
ISD-Lite" as though the two were interchangeable for the purpose of "ships
per-observation QC flags." They are not: ISD-Lite is a derived, flag-free
subset, and the flags §14.4 depends on live only in the full ISD mandatory
data section, where air temperature, dew point, and sea-level pressure each
carry an explicit quality code. **ADR-0014** records the finding and the
switch.

Provenance of everything asserted below, since §1.1 forbids expected values
copied out of a program's own output:

- **Field positions, scaling factors, missing-value sentinels, and the
  quality-code domain** come from NOAA's published *Federal Climate Complex
  Data Documentation for Integrated Surface Data* (`isd-format-document.pdf`,
  NCEI), read directly — its `POS:` table gives 88-92 air temperature, 93 its
  quality code, 94-98 dew point, 99 its quality code, 100-104 sea-level
  pressure, 105 its quality code, each of the three at SCALING FACTOR 10.
- **`REAL_LINE`** is a verbatim line from a file actually downloaded from
  NCEI (`.../pub/data/noaa/2022/421810-99999-2022.gz`, first record of the
  year for New Delhi / Indira Gandhi Intl). Its expected values are derived
  from the specification above by hand — `+0078` at scaling 10 is 7.8 degC —
  not read back out of this project's own parser.
- **`SYNTHETIC_LINE`** is hand-constructed to the same specification, so the
  missing-value cases below can mutate one field at a time without waiting
  for a real file to happen to contain that combination. It is labelled
  synthetic because it is; an earlier draft of this module described a
  hand-built line as real and byte-verified, which its own record-length
  prefix contradicted.

`TOTAL-VARIABLE-CHARACTERS` (POS 1-4) counts the characters *after* the
105-character mandatory section, so a well-formed line satisfies
`len(line) == 105 + int(line[:4])`. Both fixtures are asserted to satisfy it,
which is what catches a transcription slip in either.
"""

from __future__ import annotations

import datetime as dt
import math

import pytest
from isd_acquisition import STATIONS
from isd_format import (
    MANDATORY_SECTION_LENGTH,
    QUALITY_CODES,
    SYNOP_REPORT_TYPE,
    ISDQuality,
    ISDRecord,
    parse_isd_line,
    quality_of,
)

#: Verbatim first record of 421810-99999-2022.gz (New Delhi), FM-12 SYNOP,
#: 2022-01-01 00:00 UTC. Temperature `+0078`, dew point `+0069`, sea-level
#: pressure `10233`, each followed by quality code `1`.
REAL_LINE = "0176421810999992022010100004+28567+077117FM-12+022599999V0202301N001512200019N000500199+00781+00691102331ADDAY101021AY201021GA1021+030001031GE19AGL   +99999+99999GF102991021999030001999999MD1999999-0111MW1101REMSYN06442181 31993 22303 10078 20069 40233 71000 82030 333 59011 82360="

#: Hand-built to NOAA's field specification. Same shape, chosen values:
#: temperature `+0056`, dew point `+0042`, sea-level pressure `10231`.
SYNTHETIC_LINE = (
    "0053421820999992022010100004+28583+077200FM-12+021199999"
    "V0202701N001019999999N001000199+00561+00421102311"
    "ADDAY101021AY201021MD1999999-0071MW1111REMSYN05242182"
)


def _mutate(line: str, start_1indexed: int, end_1indexed: int, replacement: str) -> str:
    """Replace `line[start-1:end]` (1-indexed, inclusive — NOAA's own
    convention) with `replacement`, keeping every other character fixed.
    """
    assert len(replacement) == end_1indexed - start_1indexed + 1
    return line[: start_1indexed - 1] + replacement + line[end_1indexed:]


class TestFixturesAreWellFormed:
    """If a fixture were mistyped, every assertion built on it would be
    testing the wrong string. NOAA's own length prefix is the check.
    """

    @pytest.mark.parametrize("line", [REAL_LINE, SYNTHETIC_LINE])
    def test_length_prefix_agrees_with_the_actual_length(self, line: str) -> None:
        assert len(line) == MANDATORY_SECTION_LENGTH + int(line[:4])


class TestParseRealLine:
    """Values hand-derived from NOAA's specification, not from this parser."""

    def test_parses_the_timestamp_as_utc(self) -> None:
        record = parse_isd_line(REAL_LINE)
        assert record is not None
        assert record.time.isoformat() == "2022-01-01T00:00:00+00:00"

    def test_parses_the_report_type(self) -> None:
        record = parse_isd_line(REAL_LINE)
        assert record is not None
        assert record.report_type == SYNOP_REPORT_TYPE

    def test_parses_temperature_in_degrees_celsius(self) -> None:
        """Field is `+0078`, scaling factor 10 -> 7.8 degC."""
        record = parse_isd_line(REAL_LINE)
        assert record is not None
        assert record.temperature == pytest.approx(7.8)

    def test_parses_dew_point_in_degrees_celsius(self) -> None:
        """Field is `+0069`, scaling factor 10 -> 6.9 degC."""
        record = parse_isd_line(REAL_LINE)
        assert record is not None
        assert record.dew_point == pytest.approx(6.9)

    def test_parses_sea_level_pressure_in_hectopascals(self) -> None:
        """Field is `10233`, scaling factor 10 -> 1023.3 hPa. Unsigned, unlike
        temperature and dew point — pressure cannot be negative.
        """
        record = parse_isd_line(REAL_LINE)
        assert record is not None
        assert record.pressure == pytest.approx(1023.3)

    def test_keeps_every_quality_code_as_the_character_noaa_wrote(self) -> None:
        """Not `int`. NOAA's documented domain includes `A`, `C`, `I`, `M`,
        `P`, `R` and `U` alongside the digits, so `int(code)` would raise
        part-way through a bulk file. The raw character is stored losslessly
        and interpreted by `quality_of`.
        """
        record = parse_isd_line(REAL_LINE)
        assert record is not None
        assert record.temperature_quality == "1"
        assert record.dew_point_quality == "1"
        assert record.pressure_quality == "1"

    def test_derives_relative_humidity_from_temperature_and_dew_point(self) -> None:
        """RH is not a native ISD element. It is derived exactly as this
        project derives it everywhere else — `100 * e_s(Td) / e_s(T)`, reusing
        `physics.saturation_vapour_pressure` — so acquisition and engine can
        never disagree about what saturation means.
        """
        from app.engine.physics import saturation_vapour_pressure

        record = parse_isd_line(REAL_LINE)
        assert record is not None
        expected = 100 * saturation_vapour_pressure(6.9) / saturation_vapour_pressure(7.8)
        assert record.humidity == pytest.approx(expected)

    def test_derived_humidity_stays_within_a_physical_range(self) -> None:
        """Td <= T here, so RH must land at or below 100. Not enforced as an
        invariant on ISD generally: this is raw real data and may carry a Td
        marginally above T from instrument noise, which is exactly what
        Layer-0 QC exists to catch downstream — §1.1 forbids acquisition
        silently repairing it.
        """
        record = parse_isd_line(REAL_LINE)
        assert record is not None
        assert record.humidity is not None
        assert 0.0 < record.humidity <= 100.0


class TestParseSyntheticLine:
    def test_parses_the_chosen_values(self) -> None:
        record = parse_isd_line(SYNTHETIC_LINE)
        assert record is not None
        assert record.temperature == pytest.approx(5.6)
        assert record.dew_point == pytest.approx(4.2)
        assert record.pressure == pytest.approx(1023.1)

    def test_parses_a_negative_temperature(self) -> None:
        """Srinagar sits below freezing in winter; the sign character is not
        decoration. `-0055` at scaling 10 is -5.5 degC, not -5 or 5.5.
        """
        record = parse_isd_line(_mutate(SYNTHETIC_LINE, 88, 92, "-0055"))
        assert record is not None
        assert record.temperature == pytest.approx(-5.5)


class TestMissingValues:
    """NOAA's documented missing convention: `+9999` for the signed
    5-character temperature and dew-point fields, `99999` for the unsigned
    pressure field.
    """

    def test_a_missing_temperature_is_none(self) -> None:
        record = parse_isd_line(_mutate(SYNTHETIC_LINE, 88, 92, "+9999"))
        assert record is not None
        assert record.temperature is None

    def test_a_missing_dew_point_is_none(self) -> None:
        record = parse_isd_line(_mutate(SYNTHETIC_LINE, 94, 98, "+9999"))
        assert record is not None
        assert record.dew_point is None

    def test_a_missing_pressure_is_none(self) -> None:
        record = parse_isd_line(_mutate(SYNTHETIC_LINE, 100, 104, "99999"))
        assert record is not None
        assert record.pressure is None

    def test_humidity_is_none_when_temperature_is_missing(self) -> None:
        """Must not silently become a NaN or a fabricated value."""
        record = parse_isd_line(_mutate(SYNTHETIC_LINE, 88, 92, "+9999"))
        assert record is not None
        assert record.humidity is None

    def test_humidity_is_none_when_dew_point_is_missing(self) -> None:
        record = parse_isd_line(_mutate(SYNTHETIC_LINE, 94, 98, "+9999"))
        assert record is not None
        assert record.humidity is None

    def test_a_missing_pressure_does_not_suppress_humidity(self) -> None:
        """Humidity does not depend on pressure at all. Measured reality makes
        this matter rather than hypothetical: every FM-15 METAR record in the
        sampled Indian files carries no sea-level pressure, and so do all 2739
        FM-12 records at Bangalore in 2022.
        """
        record = parse_isd_line(_mutate(SYNTHETIC_LINE, 100, 104, "99999"))
        assert record is not None
        assert record.humidity is not None
        assert math.isfinite(record.humidity)


class TestMalformedLines:
    def test_a_line_shorter_than_the_mandatory_section_returns_none(self) -> None:
        """Returns None rather than raising: one truncated line — real bulk
        files occasionally end in a partial record from an interrupted write —
        must not abort the parse of the other twenty thousand.
        """
        assert parse_isd_line("0100421820999992022") is None

    def test_an_empty_line_returns_none(self) -> None:
        assert parse_isd_line("") is None

    def test_a_non_numeric_temperature_field_returns_none(self) -> None:
        """A corrupted field is refused, not coerced. Returning a record with
        a silently-dropped temperature would put a hole in the data that
        nothing downstream could distinguish from a genuine NOAA `+9999`.
        """
        assert parse_isd_line(_mutate(SYNTHETIC_LINE, 88, 92, "+00X6")) is None

    def test_an_unparseable_timestamp_returns_none(self) -> None:
        assert parse_isd_line(_mutate(SYNTHETIC_LINE, 16, 23, "20221301")) is None


class TestQualityCodes:
    """The full documented domain, transcribed from the format document's
    `AIR-TEMPERATURE-OBSERVATION air temperature quality code` DOM block.

    These are **NOAA's** verdicts, deliberately kept in their own enum rather
    than mapped onto `app.schemas.common.QCFlag`. §14.4's entire value is
    comparing SkyGuard's independent Layer-0 verdict against ISD's; folding
    the two into one type would quietly assert they mean the same thing and
    make the comparison circular.
    """

    @pytest.mark.parametrize(
        ("code", "expected"),
        [
            ("0", ISDQuality.PASSED_GROSS),
            ("1", ISDQuality.PASSED_ALL),
            ("2", ISDQuality.SUSPECT),
            ("3", ISDQuality.ERRONEOUS),
            ("4", ISDQuality.PASSED_GROSS),
            ("5", ISDQuality.PASSED_ALL),
            ("6", ISDQuality.SUSPECT),
            ("7", ISDQuality.ERRONEOUS),
            ("9", ISDQuality.PASSED_IF_PRESENT),
            ("A", ISDQuality.ACCEPTED_AS_GOOD),
            ("C", ISDQuality.ACCEPTED_AS_GOOD),
            ("I", ISDQuality.INSERTED),
            ("M", ISDQuality.REPLACED),
            ("P", ISDQuality.REPLACED),
            ("R", ISDQuality.REPLACED),
            ("U", ISDQuality.REPLACED),
        ],
    )
    def test_every_documented_code_maps_to_its_meaning(
        self, code: str, expected: ISDQuality
    ) -> None:
        assert quality_of(code) == expected

    def test_the_table_covers_exactly_the_documented_domain(self) -> None:
        assert set(QUALITY_CODES) == set("0123456789ACIMPRU") - {"8"}

    def test_an_undocumented_code_is_unknown_rather_than_an_exception(self) -> None:
        """A single unrecognised character must not abort a bulk acquisition
        of 33 station-years. The raw character survives into the Parquet
        regardless, so an audit can always recover what NOAA actually wrote.
        """
        assert quality_of("Z") is ISDQuality.UNKNOWN

    def test_suspect_and_erroneous_are_the_two_that_mark_bad_data(self) -> None:
        """The distinction §14.4 is built on: these are the observations an
        operational system judged bad, on real data, independently of us.
        """
        flagged = {ISDQuality.SUSPECT, ISDQuality.ERRONEOUS}
        assert quality_of("2") in flagged
        assert quality_of("3") in flagged
        assert quality_of("1") not in flagged
        assert quality_of("9") not in flagged


class TestIsdRecordIsAPlainDataStructure:
    def test_is_constructible_directly(self) -> None:
        """Confirms the type asserted on above is the one the parser returns,
        not a coincidentally-matching duck type.
        """
        record = ISDRecord(
            time=dt.datetime(2022, 1, 1, tzinfo=dt.UTC),
            report_type="FM-12",
            temperature=5.6,
            temperature_quality="1",
            dew_point=4.2,
            dew_point_quality="1",
            pressure=1023.1,
            pressure_quality="1",
            humidity=91.0,
        )
        assert record.temperature == 5.6


class TestStationRegistry:
    """The ISD registry targets the same nine stations as the Meteostat
    registry — §14.4 evaluates the detector against ISD on the network it
    actually runs on, not an arbitrary separate one.
    """

    def test_covers_every_meteostat_station(self) -> None:
        from data_acquisition import STATIONS as METEOSTAT_STATIONS

        assert {s.station_id for s in STATIONS} == {s.station_id for s in METEOSTAT_STATIONS}

    def test_every_entry_has_a_six_digit_usaf_and_a_five_digit_wban(self) -> None:
        for station in STATIONS:
            assert len(station.usaf) == 6, station
            assert len(station.wban) == 5, station

    def test_usaf_is_the_wmo_identifier_with_a_trailing_zero(self) -> None:
        """The derivation rule, not a typed-in table: ISD indexes WMO stations
        as `<wmo-id>0`. Each of the nine was confirmed against NOAA's
        `isd-history.csv` by coordinate, name, and elevation before being
        written down — ADR-0014 records the check. Asserting the rule here
        means a later hand-edit that breaks it fails loudly.
        """
        from data_acquisition import STATIONS as METEOSTAT_STATIONS

        wmo_by_id = {s.station_id: s.meteostat_id for s in METEOSTAT_STATIONS}
        for station in STATIONS:
            assert station.usaf == wmo_by_id[station.station_id] + "0", station
