"""Unit tests for the units and conventions module (ROADMAP §6.5).

§6.5 is the "boring things that break demos" section, and its instruction is
blunt: *write a single units.py with the conversion and validation functions and
let nothing else parse a unit*. These tests pin the conventions in that table so
that a later module cannot quietly adopt a different one.

Every conversion factor here is a definition, not a measurement: a tenth is a
tenth, and the Kelvin offset is exact by the SI definition of the degree
Celsius. There is nothing to copy out of program output.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.engine.units import (
    DISPLAY_TIMEZONE,
    HUMIDITY_RANGE_PERCENT,
    KELVIN_OFFSET,
    METEOSTAT_PRESSURE_REFERENCE,
    PRESSURE_RANGE_HPA,
    TEMPERATURE_RANGE_CELSIUS,
    PressureReference,
    ensure_utc,
    format_station_id,
    is_valid_station_id,
    kelvin_to_celsius,
    parse_iso8601_utc,
    pascals_to_hpa,
    tenths_celsius_to_celsius,
    tenths_hpa_to_hpa,
    to_display_timezone,
)


class TestTimestamps:
    """§6.5: ISO 8601, UTC, timezone-aware. Store UTC, display IST, never store
    a naive datetime.

    This is the single most demo-destroying convention in the table. India is
    UTC+05:30, so getting it wrong shifts every reading by five and a half hours
    — enough to move a mid-afternoon temperature peak to mid-morning and make
    the diurnal cycle look broken.
    """

    def test_rejects_a_naive_datetime(self) -> None:
        """A naive datetime carries no timezone, so converting it requires a
        guess. §6.5 forbids guessing; the carried follow-up in STATE.md notes
        that `sqlite3.register_adapter` refuses them outright for the same
        reason. Raising is the whole point.
        """
        with pytest.raises(ValueError, match="naive"):
            ensure_utc(dt.datetime(2026, 8, 30, 12, 0, 0))  # noqa: DTZ001

    def test_passes_through_a_datetime_already_in_utc(self) -> None:
        aware = dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=dt.UTC)
        assert ensure_utc(aware) == aware

    def test_converts_an_offset_datetime_to_utc(self) -> None:
        """12:00 IST is 06:30 UTC. IST is UTC+05:30 — a half-hour offset, which
        is exactly the kind of zone that breaks code written assuming whole
        hours.
        """
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        converted = ensure_utc(dt.datetime(2026, 8, 30, 12, 0, 0, tzinfo=ist))
        assert converted == dt.datetime(2026, 8, 30, 6, 30, 0, tzinfo=dt.UTC)
        assert converted.tzinfo is dt.UTC

    def test_display_timezone_is_asia_kolkata(self) -> None:
        assert str(DISPLAY_TIMEZONE) == "Asia/Kolkata"

    def test_renders_utc_for_display_in_indian_standard_time(self) -> None:
        """06:30 UTC displays as 12:00 IST. The inverse of the case above, so a
        round trip through storage and display returns the wall clock a station
        operator would recognise.
        """
        stored = dt.datetime(2026, 8, 30, 6, 30, 0, tzinfo=dt.UTC)
        displayed = to_display_timezone(stored)
        assert (displayed.hour, displayed.minute) == (12, 0)
        assert displayed == stored

    def test_parses_an_iso8601_string_with_an_explicit_offset(self) -> None:
        assert parse_iso8601_utc("2026-08-30T12:00:00+05:30") == dt.datetime(
            2026, 8, 30, 6, 30, 0, tzinfo=dt.UTC
        )

    def test_parses_the_zulu_suffix(self) -> None:
        """`Z` is valid ISO 8601 and is what most APIs emit."""
        assert parse_iso8601_utc("2026-08-30T06:30:00Z") == dt.datetime(
            2026, 8, 30, 6, 30, 0, tzinfo=dt.UTC
        )

    def test_refuses_an_iso8601_string_carrying_no_offset(self) -> None:
        """A timestamp without an offset is ambiguous. Meteostat and ISD both
        document UTC, but *documented* UTC and *stated* UTC are different
        things, and assuming one for the other is how a whole dataset ends up
        silently shifted.
        """
        with pytest.raises(ValueError, match="naive"):
            parse_iso8601_utc("2026-08-30T12:00:00")


class TestTemperatureConversions:
    def test_kelvin_offset_is_the_exact_si_definition(self) -> None:
        assert KELVIN_OFFSET == 273.15

    def test_converts_kelvin_to_celsius(self) -> None:
        """Reanalysis products (§10.6, ERA5 via Open-Meteo) report Kelvin.
        273.15 K is 0 degC by definition.
        """
        assert kelvin_to_celsius(273.15) == pytest.approx(0.0, abs=1e-12)
        assert kelvin_to_celsius(300.0) == pytest.approx(26.85, abs=1e-12)

    def test_converts_tenths_of_a_degree_to_degrees(self) -> None:
        """NOAA ISD-Lite reports temperature in tenths of a degree Celsius as an
        integer — 254 means 25.4 degC. Source 2 in the §6.1 ladder, and the one
        §6.1 says must not be skipped.
        """
        assert tenths_celsius_to_celsius(254) == pytest.approx(25.4, abs=1e-12)

    def test_converts_negative_tenths_without_sign_error(self) -> None:
        """Integer division truncates toward zero in some languages and toward
        negative infinity in others. -55 tenths must be -5.5 degC, not -5.6 or
        -5.4. High-altitude Indian stations do report sub-zero temperatures.
        """
        assert tenths_celsius_to_celsius(-55) == pytest.approx(-5.5, abs=1e-12)


class TestPressureConversions:
    def test_converts_tenths_of_a_hectopascal(self) -> None:
        """ISD-Lite reports sea-level pressure in tenths of a hPa: 10132 is
        1013.2 hPa.
        """
        assert tenths_hpa_to_hpa(10132) == pytest.approx(1013.2, abs=1e-12)

    def test_converts_pascals_to_hectopascals(self) -> None:
        """Open-Meteo's `surface_pressure` is documented in hPa, but several
        NWP products emit Pa, and 101325 Pa read as hPa is off by a factor of
        one hundred — which lands outside the QC range and would look like a
        sensor failure rather than a unit error.
        """
        assert pascals_to_hpa(101325.0) == pytest.approx(1013.25, abs=1e-12)


class TestPressureReference:
    """§6.5 demands the station/MSL distinction be stated explicitly, in every
    schema and in the dataset card. It is not cosmetic: station pressure at
    1000 m altitude runs roughly 100 hPa below mean-sea-level pressure — larger
    than any weather signal in the record, and enough to put a perfectly
    healthy high-altitude station outside the QC range if the two are
    conflated.

    The type itself is not tested here. It belongs to `app.schemas.common` —
    frozen onto the wire by the Day-2 contract (ADR-0010) as `STATION` / `MSL`,
    before this constant existed to need one. An earlier version of this module
    defined a second, incompatible `PressureReference` (`station` /
    `mean_sea_level`, lowercase) rather than importing the one that already
    existed; that duplicate is what these tests used to check. What is left to
    verify here is narrower and specific to `units.py`'s own job: that it
    re-exports the real thing rather than a copy, and that its one fact about a
    data source points at the right member.
    """

    def test_reexports_the_frozen_contracts_enum_rather_than_a_copy(self) -> None:
        """Importing `PressureReference` from `app.engine.units` must yield the
        exact object `app.schemas.common` defines — not a same-named type with
        different values, which is the defect this replaced.
        """
        from app.schemas.common import PressureReference as ContractPressureReference

        assert PressureReference is ContractPressureReference

    def test_meteostat_default_is_documented_as_mean_sea_level(self) -> None:
        """A STATE.md carried follow-up and §6.2 both call this out: Meteostat
        reports MSL. Pinning it here means the dataset card cannot claim
        otherwise without this test failing.
        """
        assert METEOSTAT_PRESSURE_REFERENCE is PressureReference.MSL


class TestPhysicalRanges:
    """The §10.1 Layer-0 bounds, held here so the QC layer and the unit layer
    cannot disagree about what a valid reading is.
    """

    def test_temperature_range_matches_qc_layer_zero(self) -> None:
        assert TEMPERATURE_RANGE_CELSIUS == (-40.0, 60.0)

    def test_pressure_range_matches_qc_layer_zero(self) -> None:
        assert PRESSURE_RANGE_HPA == (850.0, 1080.0)

    def test_humidity_range_is_open_below_and_closed_above(self) -> None:
        """§10.1 writes it as `0 < RH <= 100`. The lower bound is exclusive, and
        that asymmetry is the point — RH of exactly zero is treated as suspect,
        not as valid.
        """
        assert HUMIDITY_RANGE_PERCENT == (0.0, 100.0)


class TestStationIdentifiers:
    """§6.5: `AWS-###` internally, with real WMO/ICAO identifiers mapped in the
    station table rather than used as the internal key.
    """

    def test_formats_an_integer_as_a_zero_padded_identifier(self) -> None:
        assert format_station_id(42) == "AWS-042"

    def test_pads_to_three_digits_at_the_low_end(self) -> None:
        assert format_station_id(7) == "AWS-007"

    def test_accepts_a_well_formed_identifier(self) -> None:
        assert is_valid_station_id("AWS-042")

    def test_rejects_a_lowercase_prefix(self) -> None:
        """Station identifiers become dictionary keys and database values.
        Accepting both cases means `aws-042` and `AWS-042` become two stations.
        """
        assert not is_valid_station_id("aws-042")

    def test_rejects_a_raw_wmo_identifier(self) -> None:
        """A WMO number is exactly the thing §6.5 says must be mapped rather
        than used directly.
        """
        assert not is_valid_station_id("42182")

    def test_rejects_an_identifier_with_too_few_digits(self) -> None:
        assert not is_valid_station_id("AWS-42")

    # `ruff` RUF001 flags the fullwidth digits below as confusable with ASCII.
    # It is right, and being confusable is the entire point — these are the
    # characters that slipped past `\d`. The rule is suppressed on that one line
    # rather than repo-wide, so it keeps protecting every other file, where a
    # lookalike digit really would be a mistake.
    @pytest.mark.parametrize(
        ("script", "candidate"),
        [
            ("arabic-indic", "AWS-٤٢٣"),
            ("devanagari", "AWS-०१२"),
            ("fullwidth", "AWS-０４２"),  # noqa: RUF001
        ],
    )
    def test_rejects_non_ascii_decimal_digits(self, script: str, candidate: str) -> None:
        """A parser differential, and the reason `[0-9]` is written out rather
        than `\\d`.

        Python's `\\d` matches **any** Unicode decimal digit, so `AWS-٤٢٣` in
        Arabic-Indic numerals satisfies `^AWS-\\d{3}$`. That single fact splits
        the system three ways: the string passes validation, `int()` parses its
        digits as 423, and yet it is not string-equal to `AWS-423`. The result
        is two rows in `stations` for one station, cache keys that never hit,
        and a join that silently drops observations.

        It also puts the two halves of this module in disagreement:
        `format_station_id` can only ever emit ASCII, so the validator was
        accepting identifiers the formatter cannot produce.
        """
        assert not is_valid_station_id(candidate)

    def test_rejects_a_trailing_newline(self) -> None:
        """`$` matches before a final newline in Python, so `re.match` on this
        pattern would accept `"AWS-042\\n"`. `fullmatch` is what actually closes
        that, and this test is here so a later switch to `match` fails loudly
        rather than silently admitting whitespace-terminated identifiers.
        """
        assert not is_valid_station_id("AWS-042\n")

    def test_every_formatted_identifier_validates(self) -> None:
        """The formatter and the validator must agree across the whole range.

        They are the two halves of one convention (§6.5); if either drifts, one
        module writes identifiers another rejects.
        """
        assert all(is_valid_station_id(format_station_id(n)) for n in range(0, 1000))

    def test_rejects_a_number_outside_the_three_digit_range(self) -> None:
        with pytest.raises(ValueError, match="station number"):
            format_station_id(1000)

    def test_rejects_a_negative_station_number(self) -> None:
        with pytest.raises(ValueError, match="station number"):
            format_station_id(-1)
