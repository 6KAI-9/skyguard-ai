"""Per-row leaf helpers: the pieces of an answer that depend on nothing else.

Everything here takes plain values and returns plain values. Nothing in this
module knows what a `Detection` is, which is what lets `scoring` import it
without the import running back the other way.

Names here are public inside the package. A leading underscore on a function
another module calls is a lie about where it is used, so the underscores these
carried while they lived in one file are dropped rather than kept as
decoration (§8's module split, ADR-0059 §5).
"""

from __future__ import annotations

from app.engine.physics import (
    MIN_RELATIVE_HUMIDITY_PERCENT,
    dew_point,
    saturation_vapour_pressure,
    vapour_pressure,
)
from app.schemas.common import GuardVerdict

#: Where a §11.2 guard term stops arguing for weather and starts arguing for a
#: sensor. A display cut only: it selects which term names appear in the
#: payload's `reasons`, and moves no score, no flag and no metric.
#: <!-- threshold: a display cut point, an input, not a measurement -->
TERM_IS_AGAINST_WEATHER = 0.5

#: How each §11.2 term reads when it argues *against* this being real weather.
#: Phrased negatively because that is what a reason is — §15.1's own examples
#: are "isolated_sample" and "no_cross_variable_corroboration", not the terms
#: that were satisfied.
TERM_REASONS = {
    "coherence": "incoherent_with_companions",
    "persistence": "isolated_sample",
    "rate": "implausible_rate_of_change",
    "corroboration": "no_cross_variable_corroboration",
}


def guard_verdict(*, flagged: bool, rescued: bool) -> GuardVerdict:
    """§11.2's call, defined so that each member means something checkable.

    `SENSOR_FAULT` is §15.1's own example value and is what a flagged row gets.
    `GENUINE_EXTREME` is reserved for rows the guard actually **rescued** — the
    fusion alone would have flagged them and the damping pulled them back under
    the same operating point. Anything else is `INDETERMINATE`, which is the
    honest answer for an ordinary calm row: the guard exists to adjudicate
    excursions, and it has said nothing about a reading that was never in
    question.

    Calling every unflagged row `GENUINE_EXTREME` would be the tempting
    alternative and it would be false for almost all of them.
    """
    if flagged:
        return GuardVerdict.SENSOR_FAULT
    return GuardVerdict.GENUINE_EXTREME if rescued else GuardVerdict.INDETERMINATE


def guard_reasons(terms: dict[str, float | None]) -> tuple[str, ...]:
    """Which §11.2 terms argue against this being real weather.

    Named in a fixed order rather than dictionary order, so two identical rows
    cannot produce two different payloads.
    """
    return tuple(
        reason
        for name, reason in TERM_REASONS.items()
        if (value := terms.get(name)) is not None and value < TERM_IS_AGAINST_WEATHER
    )


def derive(observed: dict[str, float | None]) -> dict[str, float | None]:
    """§2's derived three, or `None` where an input was missing.

    Computed from the raw reading rather than read off the feature frame, so what
    the payload shows is what the physics module says about the numbers in that
    same payload.
    """
    temperature = observed["temperature"]
    humidity = observed["humidity"]
    if temperature is None:
        return {"dew_point": None, "vapour_pressure": None, "saturation_vapour_pressure": None}

    e_s = saturation_vapour_pressure(temperature)
    # Outside the physics module's domain -- a humidity above saturation, which
    # only a faulty sensor reports -- there is no dew point and no vapour
    # pressure to state. Null, as for a missing humidity: Layer 0 has already
    # flagged the reading ERRONEOUS, and a number here would be the formula
    # extrapolated past where it means anything.
    if humidity is None or not MIN_RELATIVE_HUMIDITY_PERCENT <= humidity <= 100.0:
        return {"dew_point": None, "vapour_pressure": None, "saturation_vapour_pressure": e_s}

    return {
        "dew_point": dew_point(temperature, humidity),
        "vapour_pressure": vapour_pressure(temperature, humidity),
        "saturation_vapour_pressure": e_s,
    }


def cell_value(cell: object) -> float | None:
    """One polars cell as a float, preserving `None` rather than coercing it to zero."""
    return None if cell is None else float(cell)  # type: ignore[arg-type]
