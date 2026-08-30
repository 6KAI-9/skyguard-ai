"""Layer-0 QC — hard physical checks before any feature is computed (ROADMAP §10.1).

The architecture diagram in §5 puts this layer immediately after ingestion and
immediately before the feature engine, and is explicit about the contract:
*"Emits QC flag code. Erroneous values do NOT enter feature computation."* Every
function here exists to make that mechanically true rather than a convention
someone has to remember when §10.3's rolling statistics get written.

§10.1's table defines rules for exactly three of the five `QCFlag` codes —
`GOOD` (0), `ERRONEOUS` (3), `MISSING` (9). `INCONSISTENT` (1) and `DOUBTFUL`
(2) are reserved for checks this layer does not run (later evidence channels,
§10.5 onward); nothing here ever produces them, and
``TestEvaluateObservation.test_only_the_three_layer_zero_codes_are_ever_produced``
holds that line.

Two rows in the §10.1 table are checks over a *pair* of observations rather
than one, and their consequences belong to later phases per
`docs/TESTING_MATRIX.md`: heartbeat-gap detection maps to the `COMMUNICATION`
root cause at P6 (§12.1), and rejecting a non-monotonic timestamp is an
ingestion-pipeline concern at P7 (TM-16, TM-17). This module exposes the pure
predicates those layers need — `has_heartbeat_gap`, `is_time_monotonic` — without
performing the classification or the rejection itself.

Reuses `QCFlag` and `Variable` from `app.schemas.common` rather than redefining
them: those are the frozen contract's vocabulary (ADR-0010), and a second
definition here would be exactly the two-sources-of-truth drift a
`PressureReference` duplication in this same package was just found and fixed
for (see the commit that added this docstring). `app.schemas.common` is pure
`StrEnum`/`IntEnum` with no pydantic dependency, so importing it does not pull
the API layer into the engine.

`QCVerdict` below is **not** `app.schemas.inference.QCFlags`, even though the
two are shaped identically. That type is a pydantic `ContractModel` — the
frozen wire format for the whole inference payload, not a QC-layer concept —
and importing it here would make the engine depend on the API's serialisation
layer for no reason: `QCFlag`/`Variable` are enough vocabulary to reuse. The
one-line mapping from `QCVerdict` to `QCFlags` belongs to whichever P7
ingestion/inference code calls this module and builds the API response.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

from app.engine import physics
from app.engine.units import (
    HUMIDITY_RANGE_PERCENT,
    PRESSURE_RANGE_HPA,
    TEMPERATURE_RANGE_CELSIUS,
    ensure_utc,
)
from app.schemas.common import QCFlag, Variable

__all__ = [
    "QCVerdict",
    "evaluate_observation",
    "evaluate_psychrometric",
    "evaluate_range",
    "has_heartbeat_gap",
    "is_time_monotonic",
    "mask_erroneous",
]


@dataclass(frozen=True, slots=True)
class QCVerdict:
    """Layer-0's per-variable verdict for one observation.

    Shaped like `app.schemas.inference.QCFlags` on purpose — same three
    fields, same meaning — but deliberately a separate, framework-free type;
    see the module docstring for why.
    """

    temperature: QCFlag
    pressure: QCFlag
    humidity: QCFlag


#: §10.1's physical bounds, keyed by `Variable`, with each bound's inclusivity.
#: Temperature and pressure are inclusive at both ends; humidity's lower bound
#: is exclusive — RH of exactly zero does not occur at the surface and §10.1
#: classes it as suspect rather than valid. The ranges themselves are read from
#: `units.py` (§6.5) rather than restated, so this module and the unit layer
#: cannot disagree about what a valid reading is.
_RANGES: dict[Variable, tuple[float, float, bool]] = {
    # (lower, upper, lower_is_inclusive)
    Variable.TEMPERATURE: (*TEMPERATURE_RANGE_CELSIUS, True),
    Variable.PRESSURE: (*PRESSURE_RANGE_HPA, True),
    Variable.HUMIDITY: (*HUMIDITY_RANGE_PERCENT, False),
}


def evaluate_range(value: float | None, variable: Variable) -> QCFlag:
    """Apply §10.1's Missing and Physical-range rows to one raw value.

    Missingness is checked before range, matching the table's ordering: a
    `NULL` value has no range to be inside or outside of.

    Args:
        value: The raw reading, or ``None`` if the station did not report it.
        variable: Which of the three measured variables this is.

    Returns:
        ``QCFlag.MISSING`` if ``value`` is ``None``; ``QCFlag.ERRONEOUS`` if it
        falls outside the physical range for ``variable``; ``QCFlag.GOOD``
        otherwise.
    """
    if value is None:
        return QCFlag.MISSING

    lower, upper, lower_inclusive = _RANGES[variable]
    lower_ok = value >= lower if lower_inclusive else value > lower
    if lower_ok and value <= upper:
        return QCFlag.GOOD
    return QCFlag.ERRONEOUS


def evaluate_psychrometric(temperature: float, humidity: float) -> QCFlag:
    """Apply §10.1's Psychrometric row: `Td <= T`, exact, not empirical.

    `ObservedValues` (§15.1) never carries a raw dew point — only T, P, RH — so
    there is no independently-ingested Td for this to disagree with (§6.5: dew
    point is derived, never ingested as truth). What this function actually
    guards against is a corrupted humidity value that is inside §10.1's own
    `0 < RH <= 100` range but outside `physics.py`'s slightly narrower
    numerically-supported domain (`MIN_RELATIVE_HUMIDITY_PERCENT`, ADR-0011) —
    the case that made `physics.dew_point` raise a bare `math domain error`
    before that floor existed. Layer 0 converts that failure into the same
    `ERRONEOUS` verdict a plainly out-of-range value gets, rather than letting
    an exception propagate out of a QC check.

    Callers are expected to have already confirmed both inputs pass
    `evaluate_range` at `QCFlag.GOOD`; this function does not repeat that work.

    Args:
        temperature: Air temperature in degrees Celsius.
        humidity: Relative humidity in per cent.

    Returns:
        ``QCFlag.GOOD`` if the derived dew point is consistent;
        ``QCFlag.ERRONEOUS`` if deriving it fails.
    """
    try:
        physics.dew_point(temperature, humidity)
    except ValueError:
        return QCFlag.ERRONEOUS
    return QCFlag.GOOD


def evaluate_observation(
    *, temperature: float | None, pressure: float | None, humidity: float | None
) -> QCVerdict:
    """Run every §10.1 per-observation check and return the combined verdict.

    The psychrometric cross-check only runs when both temperature and humidity
    are themselves `GOOD` — a variable already flagged `MISSING` or `ERRONEOUS`
    on its own range check says everything that needs saying, and re-deriving a
    dew point from a value already known to be bad would either crash or
    manufacture a second, redundant flag.

    A psychrometric failure is reported on `humidity`, not `temperature`.
    Between the two, humidity is the input that can be numerically invalid in a
    way temperature and pressure cannot (see `evaluate_psychrometric`), so it is
    the more accurate place to attribute the failure. Attribution *by cause*
    rather than by symptom is §12's job (P6) once it exists.

    Args:
        temperature: Raw temperature in degrees Celsius, or ``None``.
        pressure: Raw pressure in hectopascals, or ``None``.
        humidity: Raw relative humidity in per cent, or ``None``.

    Returns:
        The per-variable `QCVerdict`.
    """
    temperature_flag = evaluate_range(temperature, Variable.TEMPERATURE)
    pressure_flag = evaluate_range(pressure, Variable.PRESSURE)
    humidity_flag = evaluate_range(humidity, Variable.HUMIDITY)

    if (
        temperature_flag == QCFlag.GOOD
        and humidity_flag == QCFlag.GOOD
        and temperature is not None
        and humidity is not None
    ):
        humidity_flag = evaluate_psychrometric(temperature, humidity)

    return QCVerdict(temperature=temperature_flag, pressure=pressure_flag, humidity=humidity_flag)


def mask_erroneous(
    *,
    temperature: float | None,
    pressure: float | None,
    humidity: float | None,
    flags: QCVerdict,
) -> dict[str, float | None]:
    """Replace any `ERRONEOUS` or `MISSING` value with `None` (§10.1).

    This is the "mask first, compute second" mandate as code: §10.1 is explicit
    that a single ``-999`` sentinel left unmasked poisons a 24-hour rolling mean
    and cascades false alarms for a day. Every rolling-statistic computation in
    §10.3 must consume this function's output, never the raw values directly.

    `GOOD` values pass through unchanged. `INCONSISTENT` and `DOUBTFUL` would
    also pass through unchanged if produced — they are not this layer's output,
    but a rolling-statistics caller should not have to know that to trust this
    function's behaviour.

    Args:
        temperature: Raw temperature, or ``None``.
        pressure: Raw pressure, or ``None``.
        humidity: Raw humidity, or ``None``.
        flags: The verdict from `evaluate_observation` for this same reading.

    Returns:
        A dict with the same three keys, each value replaced with ``None``
        wherever its flag is `ERRONEOUS` or `MISSING`.
    """
    masked_out = {QCFlag.ERRONEOUS, QCFlag.MISSING}
    return {
        "temperature": None if flags.temperature in masked_out else temperature,
        "pressure": None if flags.pressure in masked_out else pressure,
        "humidity": None if flags.humidity in masked_out else humidity,
    }


def has_heartbeat_gap(
    previous: dt.datetime, current: dt.datetime, *, expected_interval: dt.timedelta
) -> bool:
    """§10.1's Heartbeat row: no observation within 2x the expected interval.

    The comparison is strict (`>`, not `>=`): a gap of exactly twice the
    expected interval is the last one still considered on-schedule, not the
    first one considered late. §10.1's own wording — "no observation within
    2x" — reads as the violation starting just past that point.

    This function only detects the gap. Mapping a detected gap to the
    `COMMUNICATION` root cause (§12.1) is P6 work, filed at TM-09 in
    `docs/TESTING_MATRIX.md`, not here.

    Args:
        previous: The prior observation's timestamp.
        current: This observation's timestamp.
        expected_interval: The station's normal reporting cadence.

    Returns:
        ``True`` if the gap between ``previous`` and ``current`` exceeds twice
        ``expected_interval``.

    Raises:
        ValueError: If either timestamp is naive (§6.5).
    """
    previous = ensure_utc(previous)
    current = ensure_utc(current)
    return (current - previous) > 2 * expected_interval


def is_time_monotonic(previous: dt.datetime, current: dt.datetime) -> bool:
    """§10.1's Time-monotonic row: `t > t_prev`, no duplicates.

    A strict inequality, so a duplicate timestamp (`current == previous`) is
    **not** monotonic — TM-16's case — and neither is an out-of-order one
    (`current < previous`) — TM-17's case.

    Enforcing rejection on a non-monotonic timestamp is an ingestion-pipeline
    concern (P7); this is the predicate that enforcement calls.

    Args:
        previous: The prior observation's timestamp.
        current: This observation's timestamp.

    Returns:
        ``True`` if ``current`` is strictly after ``previous``.

    Raises:
        ValueError: If either timestamp is naive (§6.5).
    """
    previous = ensure_utc(previous)
    current = ensure_utc(current)
    return current > previous
