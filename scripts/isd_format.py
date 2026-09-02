"""How NOAA spells one observation — the ISD record format, and nothing else.

Split out of `isd_acquisition.py` when that module crossed the 400-line rule
(§8). The division is by responsibility: this module knows the *format* (field
positions, sentinels, quality codes, how a line becomes a record); its sibling
knows the *vendoring* (which stations, which years, where the bytes come from,
what gets written).

§6.1 calls source 2 "NOAA ISD / ISD-Lite" and says it must not be skipped,
because it "ships per-observation QC flags." Only one of those two products
does. **ISD-Lite is a derived, flag-free subset**; the per-observation quality
codes live in the full ISD mandatory data section, one for air temperature,
one for dew point, one for sea-level pressure. This project therefore reads
full ISD. **ADR-0014** records the finding and the switch.

**Field positions come from NOAA's own published specification** (*Federal
Climate Complex Data Documentation for Integrated Surface Data*, NCEI), not
reverse-engineered from an example line: POS 88-92 air temperature, 93 its
quality code, 94-98 dew point, 99 its quality code, 100-104 sea-level
pressure, 105 its quality code. Each of the three carries SCALING FACTOR 10,
which is why this module reuses `units.tenths_celsius_to_celsius` /
`units.tenths_hpa_to_hpa` (§6.5) rather than open-coding a division by ten.
"""

from __future__ import annotations

import datetime as dt
import gzip
import logging
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

# `scripts/` is on pythonpath for tests; for direct invocation the backend must
# be importable too, since parsing derives humidity through the engine's
# physics module. Same preamble, and same reason, as `data_acquisition.py`.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.engine.physics import saturation_vapour_pressure  # noqa: E402
from app.engine.units import (  # noqa: E402
    tenths_celsius_to_celsius,
    tenths_hpa_to_hpa,
)

logger = logging.getLogger(__name__)

__all__ = [
    "FLAGGED_QUALITIES",
    "MANDATORY_SECTION_LENGTH",
    "MISSING_PRESSURE",
    "MISSING_SIGNED",
    "QUALITY_CODES",
    "SYNOP_REPORT_TYPE",
    "ISDQuality",
    "ISDRecord",
    "ParseStats",
    "decompress_isd",
    "parse_isd_line",
    "parse_isd_lines",
    "quality_of",
]

#: Length of the ISD mandatory data section. POS 1-4 of every record is
#: TOTAL-VARIABLE-CHARACTERS — the count of characters *after* this section —
#: so a well-formed line satisfies `len(line) == 105 + int(line[:4])`.
MANDATORY_SECTION_LENGTH = 105

#: GEOPHYSICAL-REPORT-TYPE for a SYNOP: "report of surface observation from a
#: fixed land station". The only report type this project vendors, and the
#: reason is measured rather than stylistic. New Delhi's 2022 file holds
#: 20,006 records: 17,123 FM-15 (METAR, the aviation routine report) and 2,883
#: FM-12. **Every one of those 17,123 METAR records carries a missing
#: sea-level pressure.** SkyGuard's premise is thermodynamic coherence between
#: T, P and RH (§4, §10.4), so a pressure-free record cannot exercise the
#: detector §14.4 is validating. FM-12 alone gives a clean 3-hourly series
#: with all three variables and all three quality codes.
SYNOP_REPORT_TYPE = "FM-12"

# --------------------------------------------------------------------------
# Field slices. NOAA's POS values are 1-indexed and inclusive; these are the
# equivalent Python half-open slices, written once so no reader has to redo
# the off-by-one in their head at each use site.
# --------------------------------------------------------------------------
_DATE = slice(15, 23)  # POS 16-23, YYYYMMDD
_TIME = slice(23, 27)  # POS 24-27, HHMM
_REPORT_TYPE = slice(41, 46)  # POS 42-46
_TEMPERATURE = slice(87, 92)  # POS 88-92, signed, tenths degC
_TEMPERATURE_QUALITY = 92  # POS 93
_DEW_POINT = slice(93, 98)  # POS 94-98, signed, tenths degC
_DEW_POINT_QUALITY = 98  # POS 99
_PRESSURE = slice(99, 104)  # POS 100-104, unsigned, tenths hPa
_PRESSURE_QUALITY = 104  # POS 105

#: NOAA's documented missing sentinels. The signed fields spell it `+9999`;
#: the unsigned pressure field spells it `99999`. They are different strings
#: and must not be conflated — `+9999` is not a valid pressure field and
#: `99999` is not a valid temperature field.
MISSING_SIGNED = "+9999"
MISSING_PRESSURE = "99999"


class ISDQuality(StrEnum):
    """NOAA's per-observation verdict.

    **Deliberately not `app.schemas.common.QCFlag`.** That enum is SkyGuard's
    own Layer-0 verdict. §14.4's entire value comes from comparing the two
    independent judgements against each other; giving them one shared type
    would quietly assert they mean the same thing and make the comparison
    circular. They are kept apart on purpose.
    """

    PASSED_GROSS = "passed_gross_limits"
    PASSED_ALL = "passed_all_checks"
    SUSPECT = "suspect"
    ERRONEOUS = "erroneous"
    PASSED_IF_PRESENT = "passed_gross_limits_if_present"
    ACCEPTED_AS_GOOD = "flagged_but_accepted"
    INSERTED = "inserted_by_validator"
    REPLACED = "replaced_by_validator"
    UNKNOWN = "unknown"


#: The complete documented domain, transcribed from the format document's
#: `AIR-TEMPERATURE-OBSERVATION air temperature quality code` DOM block. The
#: "data originate from an NCEI data source" variants (4-7) carry the same
#: verdict as their plain counterparts (0-3); that distinction is provenance,
#: not quality, and §14.4 cares about the verdict.
QUALITY_CODES: Mapping[str, ISDQuality] = {
    "0": ISDQuality.PASSED_GROSS,
    "1": ISDQuality.PASSED_ALL,
    "2": ISDQuality.SUSPECT,
    "3": ISDQuality.ERRONEOUS,
    "4": ISDQuality.PASSED_GROSS,
    "5": ISDQuality.PASSED_ALL,
    "6": ISDQuality.SUSPECT,
    "7": ISDQuality.ERRONEOUS,
    "9": ISDQuality.PASSED_IF_PRESENT,
    "A": ISDQuality.ACCEPTED_AS_GOOD,
    "C": ISDQuality.ACCEPTED_AS_GOOD,
    "I": ISDQuality.INSERTED,
    "M": ISDQuality.REPLACED,
    "P": ISDQuality.REPLACED,
    "R": ISDQuality.REPLACED,
    "U": ISDQuality.REPLACED,
}

#: The two verdicts meaning "an operational system judged this observation
#: bad" — the real labels §14.4 evaluates SkyGuard against.
FLAGGED_QUALITIES = frozenset({ISDQuality.SUSPECT, ISDQuality.ERRONEOUS})


def quality_of(code: str) -> ISDQuality:
    """Interpret one NOAA quality-code character.

    An undocumented character answers `UNKNOWN` rather than raising: a single
    unrecognised byte must not abort a bulk acquisition of dozens of
    station-years. Nothing is lost by being lenient — the raw character is
    what gets stored, so an audit can always recover what NOAA actually wrote.
    """
    return QUALITY_CODES.get(code, ISDQuality.UNKNOWN)


@dataclass(frozen=True, slots=True)
class ISDRecord:
    """One parsed ISD mandatory-section record.

    Quality codes are the raw single characters NOAA wrote, not integers: the
    documented domain includes `A`, `C`, `I`, `M`, `P`, `R` and `U` alongside
    the digits, so `int(code)` would raise part-way through a real file.
    `quality_of` turns a character into its meaning when meaning is wanted.
    """

    time: dt.datetime
    report_type: str
    temperature: float | None
    temperature_quality: str
    dew_point: float | None
    dew_point_quality: str
    pressure: float | None
    pressure_quality: str
    humidity: float | None


@dataclass(frozen=True, slots=True)
class ParseStats:
    """What a parse discarded, and why.

    Every count here is a line that did *not* become a record. §1.1 forbids a
    fallback that passes unnoticed; this is how the caller reports one.
    """

    kept: int
    other_report_types: int
    unparseable: int
    duplicate_timestamps: int


def _parse_optional_tenths(
    field: str, *, missing: str, to_units: Callable[[int], float]
) -> float | None:
    """Parse one scaled integer field, or `None` if NOAA marked it missing.

    Raises `ValueError` on a field that is neither the missing sentinel nor an
    integer — a corrupted field is a parse failure, not a silent gap.
    """
    if field == missing:
        return None
    return to_units(int(field))


def parse_isd_line(line: str) -> ISDRecord | None:
    """Parse one ISD record's mandatory data section.

    Returns `None` for a line that cannot be parsed — too short, or holding a
    field that is neither a value nor NOAA's missing sentinel. Refusing one
    line rather than raising is deliberate: real bulk files occasionally end
    in a partial record from an interrupted write, and one bad line must not
    abort the other twenty thousand. `parse_isd_lines` counts the refusals, so
    "dropped" never means "unnoticed".

    Relative humidity is **derived**, not read — ISD carries no RH element. It
    is computed as `100 * e_s(Td) / e_s(T)` through the engine's own
    `saturation_vapour_pressure`, so acquisition and engine cannot disagree
    about what saturation means. A temperature or dew point outside the
    physics module's admissible domain leaves `humidity` as `None` while
    preserving the raw values: §1.1 forbids acquisition repairing raw data,
    and classifying an impossible reading is Layer-0 QC's job, not this
    module's.
    """
    if len(line) < MANDATORY_SECTION_LENGTH:
        return None

    try:
        moment = dt.datetime.strptime(line[_DATE] + line[_TIME], "%Y%m%d%H%M").replace(
            tzinfo=dt.UTC
        )
        temperature = _parse_optional_tenths(
            line[_TEMPERATURE], missing=MISSING_SIGNED, to_units=tenths_celsius_to_celsius
        )
        dew_point = _parse_optional_tenths(
            line[_DEW_POINT], missing=MISSING_SIGNED, to_units=tenths_celsius_to_celsius
        )
        pressure = _parse_optional_tenths(
            line[_PRESSURE], missing=MISSING_PRESSURE, to_units=tenths_hpa_to_hpa
        )
    except ValueError:
        return None

    humidity: float | None = None
    if temperature is not None and dew_point is not None:
        try:
            humidity = (
                100.0
                * saturation_vapour_pressure(dew_point)
                / saturation_vapour_pressure(temperature)
            )
        except ValueError:
            humidity = None

    return ISDRecord(
        time=moment,
        report_type=line[_REPORT_TYPE],
        temperature=temperature,
        temperature_quality=line[_TEMPERATURE_QUALITY],
        dew_point=dew_point,
        dew_point_quality=line[_DEW_POINT_QUALITY],
        pressure=pressure,
        pressure_quality=line[_PRESSURE_QUALITY],
        humidity=humidity,
    )


def parse_isd_lines(
    lines: Iterable[str], *, report_type: str = SYNOP_REPORT_TYPE
) -> tuple[list[ISDRecord], ParseStats]:
    """Parse a whole file's lines into chronologically ordered records.

    Keeps only `report_type` (see `SYNOP_REPORT_TYPE` for the measurement
    behind that default) and keeps only the **first** record at any given
    timestamp. The duplicate rule is not cosmetic: the observations table
    enforces `(station_id, observed_at)` uniqueness in the database (ADR-0005),
    so a duplicate that survives to ingest fails much later and much less
    legibly than one dropped and counted here.
    """
    kept: dict[dt.datetime, ISDRecord] = {}
    other_report_types = 0
    unparseable = 0
    duplicate_timestamps = 0

    for line in lines:
        record = parse_isd_line(line)
        if record is None:
            unparseable += 1
            continue
        if record.report_type != report_type:
            other_report_types += 1
            continue
        if record.time in kept:
            duplicate_timestamps += 1
            continue
        kept[record.time] = record

    records = [kept[moment] for moment in sorted(kept)]
    return records, ParseStats(
        kept=len(records),
        other_report_types=other_report_types,
        unparseable=unparseable,
        duplicate_timestamps=duplicate_timestamps,
    )


def decompress_isd(payload: bytes) -> list[str]:
    """Decompress one downloaded ISD bulk file into its lines.

    Raises `ValueError` on a payload that is not gzip. That is the specific
    failure this guards: NCEI answers a missing station-year with a 404 whose
    body is HTML, and a naive download writes those bytes to `<station>.gz`.
    Parsed as data they yield zero records and a plausible-looking empty file
    — §1.1's "never let a fallback pass unnoticed" in its most literal form.
    """
    try:
        text = gzip.decompress(payload).decode("utf-8", errors="replace")
    except (gzip.BadGzipFile, OSError) as exc:
        raise ValueError(
            f"downloaded payload is not gzip ({len(payload)} bytes); "
            "NCEI answers a missing station-year with an HTML 404 body"
        ) from exc
    return text.splitlines()
