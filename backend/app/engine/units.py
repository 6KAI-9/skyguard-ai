"""Units, conventions, and the boring things that break demos — ROADMAP §6.5.

§6.5's instruction is unambiguous: *write a single ``units.py`` with the
conversion and validation functions and let nothing else parse a unit*. That is
the contract this module exists to keep. An ingestion parser, a QC check, a
feature expression and an API serialiser that each decide independently what a
tenth of a degree means will agree right up until one of them is edited.

The conventions, from the §6.5 table:

===================  ==========  =============================================
Quantity             Unit        Convention
===================  ==========  =============================================
Timestamp            ISO 8601    UTC, timezone-aware. Store UTC, display IST.
                                 Never store a naive datetime.
Temperature          degC        one decimal
Pressure             hPa         state station or MSL explicitly, everywhere
Relative humidity    %           0 < RH <= 100
Dew point            degC        derived, never ingested as truth
Vapour pressure      hPa         derived
Station ID           string      ``AWS-###`` internally; real WMO/ICAO
                                 identifiers are mapped in the station table
===================  ==========  =============================================

Dew point and vapour pressure are derived and live in ``physics.py``; this
module deliberately does not duplicate them.
"""

from __future__ import annotations

import datetime as dt
import re
from enum import StrEnum
from zoneinfo import ZoneInfo

__all__ = [
    "DISPLAY_TIMEZONE",
    "HUMIDITY_RANGE_PERCENT",
    "KELVIN_OFFSET",
    "METEOSTAT_PRESSURE_REFERENCE",
    "PRESSURE_RANGE_HPA",
    "STATION_ID_PATTERN",
    "TEMPERATURE_RANGE_CELSIUS",
    "PressureReference",
    "ensure_utc",
    "format_station_id",
    "is_valid_station_id",
    "kelvin_to_celsius",
    "parse_iso8601_utc",
    "pascals_to_hpa",
    "tenths_celsius_to_celsius",
    "tenths_hpa_to_hpa",
    "to_display_timezone",
]

# --------------------------------------------------------------------------
# Time
# --------------------------------------------------------------------------

#: Wall-clock zone for presentation only. Storage is always UTC.
#:
#: India is UTC+05:30. The half-hour offset is worth stating because it breaks
#: any code written on the assumption that zones are whole hours, and because
#: getting the sign wrong moves a mid-afternoon temperature peak to mid-morning
#: — which reads as a broken diurnal cycle rather than as a timezone bug.
DISPLAY_TIMEZONE = ZoneInfo("Asia/Kolkata")


def ensure_utc(moment: dt.datetime) -> dt.datetime:
    """Return ``moment`` as a timezone-aware UTC datetime.

    Args:
        moment: A timezone-aware datetime in any zone.

    Returns:
        The same instant, expressed in UTC.

    Raises:
        ValueError: If ``moment`` is naive. §6.5 forbids storing naive
            datetimes, and the reason is that converting one requires guessing
            its zone. A wrong guess shifts an Indian station's record by five
            and a half hours, which is large enough to corrupt every diurnal
            feature in §10.3 and small enough that nobody notices immediately.
    """
    if moment.tzinfo is None or moment.tzinfo.utcoffset(moment) is None:
        raise ValueError(
            f"refusing to convert the naive datetime {moment!r}: its timezone is "
            "unknown and guessing one would silently shift the observation"
        )
    return moment.astimezone(dt.UTC)


def to_display_timezone(moment: dt.datetime) -> dt.datetime:
    """Render a stored UTC instant in IST for display (§6.5).

    The returned value is the same instant, so it compares equal to its UTC
    form; only the wall-clock fields and ``tzinfo`` differ.

    Args:
        moment: A timezone-aware datetime, normally read back from storage.

    Returns:
        The same instant expressed in ``Asia/Kolkata``.

    Raises:
        ValueError: If ``moment`` is naive.
    """
    return ensure_utc(moment).astimezone(DISPLAY_TIMEZONE)


def parse_iso8601_utc(text: str) -> dt.datetime:
    """Parse an ISO 8601 string that carries an explicit offset, as UTC.

    ``Z`` is accepted; Python's ``fromisoformat`` handles it natively from 3.11.

    Args:
        text: An ISO 8601 timestamp including a UTC offset or ``Z``.

    Returns:
        The instant in UTC.

    Raises:
        ValueError: If the string is unparseable, or parses to a naive
            datetime. A source that documents its timestamps as UTC without
            stating an offset in the data is trusted for its documentation, not
            for its bytes — the whole dataset shifting by half a day is a
            failure discovered at P9, not at P1.
    """
    return ensure_utc(dt.datetime.fromisoformat(text))


# --------------------------------------------------------------------------
# Temperature
# --------------------------------------------------------------------------

#: Exact by the SI definition of the degree Celsius, not a measured quantity.
KELVIN_OFFSET = 273.15

#: §10.1 Layer-0 physical range. Held here rather than in the QC module so the
#: unit layer and the QC layer cannot disagree about what a valid reading is.
TEMPERATURE_RANGE_CELSIUS = (-40.0, 60.0)


def kelvin_to_celsius(kelvin: float) -> float:
    """Convert Kelvin to degrees Celsius.

    Reanalysis products report Kelvin — relevant to the optional ERA5
    corroboration channel (§10.6) and to Open-Meteo's archive endpoints.
    """
    return kelvin - KELVIN_OFFSET


def tenths_celsius_to_celsius(tenths: int) -> float:
    """Convert an integer count of tenths of a degree Celsius to degrees.

    NOAA ISD-Lite — source 2 in the §6.1 ladder, the one §6.1 says must not be
    skipped because it carries the real QC flags §14.4 depends on — stores
    temperature this way: ``254`` means 25.4 degC.

    Division is floating point rather than integer, so ``-55`` gives ``-5.5``
    and not a value truncated toward zero.
    """
    return tenths / 10.0


# --------------------------------------------------------------------------
# Pressure
# --------------------------------------------------------------------------

#: §10.1 Layer-0 physical range, in hPa.
PRESSURE_RANGE_HPA = (850.0, 1080.0)


class PressureReference(StrEnum):
    """Whether a pressure reading is station-level or reduced to mean sea level.

    §6.5 requires this to be stated explicitly in every schema and in the
    dataset card, and §6.2 repeats the requirement. The reason is arithmetic
    rather than pedantic: station pressure at 1000 m runs roughly 100 hPa below
    the mean-sea-level value for the same air. That is an order of magnitude
    larger than any weather signal in the record, and it is enough to push a
    perfectly healthy high-altitude station outside
    :data:`PRESSURE_RANGE_HPA` — which the system would report as a sensor
    failure rather than as the unit confusion it actually is.

    The members carry string values because they are persisted and appear in the
    frozen API contract; positional integers would change meaning if a member
    were ever inserted between them.
    """

    STATION = "station"
    MEAN_SEA_LEVEL = "mean_sea_level"


#: What Meteostat's `pres` column actually is. Source 1 in the §6.1 ladder
#: reports **mean-sea-level** pressure, which §6.2 requires the dataset card to
#: state out loud and which a STATE.md carried follow-up tracks.
#:
#: This is a module constant rather than a member of `PressureReference`,
#: because "what Meteostat defaults to" is a fact about a data source, not a
#: kind of pressure reference. Folding it into the enum would mean an
#: `ISD_DEFAULT` and an `OPENMETEO_DEFAULT` joining it as the §6.1 ladder is
#: worked through, turning a two-member taxonomy into a source registry.
METEOSTAT_PRESSURE_REFERENCE = PressureReference.MEAN_SEA_LEVEL


def tenths_hpa_to_hpa(tenths: int) -> float:
    """Convert an integer count of tenths of a hectopascal to hectopascals.

    ISD-Lite's sea-level pressure field: ``10132`` means 1013.2 hPa.
    """
    return tenths / 10.0


def pascals_to_hpa(pascals: float) -> float:
    """Convert pascals to hectopascals.

    Open-Meteo documents `surface_pressure` in hPa, but several NWP products
    emit Pa, and 101325 Pa read as hPa is wrong by a factor of one hundred. That
    lands far outside :data:`PRESSURE_RANGE_HPA`, so it surfaces as an apparent
    sensor failure rather than as a unit error — which is exactly the kind of
    misdiagnosis this module exists to prevent.
    """
    return pascals / 100.0


# --------------------------------------------------------------------------
# Relative humidity
# --------------------------------------------------------------------------

#: §10.1 Layer-0 range. The lower bound is **exclusive** and the upper bound is
#: inclusive: `0 < RH <= 100`. The asymmetry is deliberate — RH of exactly zero
#: does not occur at the surface, so §10.1 classes it as suspect rather than
#: valid. ``physics.py`` enforces a slightly higher floor for its own numerical
#: reasons; see ``MIN_RELATIVE_HUMIDITY_PERCENT`` and ADR-0011.
HUMIDITY_RANGE_PERCENT = (0.0, 100.0)


# --------------------------------------------------------------------------
# Station identifiers
# --------------------------------------------------------------------------

#: §6.5: `AWS-###` internally. Anchored at both ends and uppercase-only, because
#: these strings become dictionary keys and database values — accepting
#: `aws-042` alongside `AWS-042` creates two stations out of one.
#:
#: The digit class is written `[0-9]` and **not** `\d`. Python's `\d` matches any
#: Unicode decimal digit, so `AWS-٤٢٣` in Arabic-Indic numerals satisfied the
#: pattern. That is a parser differential, not a cosmetic nicety: the string
#: passed validation, `int()` read its digits as 423, and it was still not
#: string-equal to `AWS-423` — one station becoming two rows, cache keys that
#: never hit, and a join that silently drops observations. It also meant this
#: validator accepted identifiers `format_station_id` cannot emit, leaving the
#: two halves of one convention disagreeing.
#:
#: `re.ASCII` would fix it too, but as a flag it can be dropped by a refactor
#: without the pattern looking any different. The explicit class cannot.
#:
#: Matching is done with `fullmatch`, which is what actually rejects a trailing
#: newline — `$` alone matches before a final `\n`.
STATION_ID_PATTERN = re.compile(r"^AWS-[0-9]{3}$")

_MIN_STATION_NUMBER = 0
_MAX_STATION_NUMBER = 999


def format_station_id(number: int) -> str:
    """Render an internal station number as the canonical ``AWS-###`` string.

    Args:
        number: The station number, 0 to 999.

    Returns:
        The zero-padded identifier, e.g. ``AWS-042``.

    Raises:
        ValueError: If ``number`` will not fit the three-digit field. Silently
            widening to ``AWS-1000`` would produce identifiers that
            :data:`STATION_ID_PATTERN` then rejects, so the two would disagree
            about what is canonical.
    """
    if not _MIN_STATION_NUMBER <= number <= _MAX_STATION_NUMBER:
        raise ValueError(
            f"station number {number} is outside the range "
            f"{_MIN_STATION_NUMBER}-{_MAX_STATION_NUMBER} that the AWS-### form allows"
        )
    return f"AWS-{number:03d}"


def is_valid_station_id(candidate: str) -> bool:
    """Report whether ``candidate`` is a canonical internal station identifier.

    A real WMO or ICAO identifier is *not* valid here. §6.5 requires those to be
    mapped in the station table rather than used as the internal key, so that
    the internal namespace stays stable when a station's external registration
    changes.
    """
    return STATION_ID_PATTERN.fullmatch(candidate) is not None
