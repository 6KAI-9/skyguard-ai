"""Derived thermodynamic quantities — ROADMAP §10.2.

Pure functions over scalars. No imports beyond the standard library, no state,
no I/O. Everything downstream (the synthetic generator §6.4, the feature library
§10.3, Channel D coherence §10.4) derives its humidity physics from here, so
this module is held to 100 per cent coverage by ``make cov-physics``.

**Saturation vapour pressure uses the Alduchov--Eskridge (1996) coefficients**
(6.112 / 17.625 / 243.04), not the classical Magnus--Tetens pair
(6.112 / 17.27 / 237.7). ROADMAP §10.2 requires this: over the range an AWS
actually reports, AE96 holds under 0.4 per cent error against Wexler's reference
formulation, where Magnus--Tetens drifts several times that at the cold end. A
tenth of a degree of dew-point bias is not academic here — ``Td <= T`` is a hard
Layer-0 QC rule (§10.1), so a biased dew point manufactures QC flags on data
that is fine.

The three constants are exported because the Polars feature expressions (§10.3)
must compute the same quantities column-wise. They reference these names rather
than re-spelling the numbers, so there is exactly one place in the system where
the coefficients live.

Units, per §6.5: temperature in degrees Celsius, pressure in hectopascals,
relative humidity in per cent on ``0 < RH <= 100``.
"""

from __future__ import annotations

import math

__all__ = [
    "MAGNUS_A",
    "MAGNUS_B",
    "MAGNUS_C",
    "MIN_RELATIVE_HUMIDITY_PERCENT",
    "dew_point",
    "dew_point_depression",
    "saturation_vapour_pressure",
    "vapour_pressure",
]

# Alduchov, O. A., and R. E. Eskridge, 1996: Improved Magnus form approximation
# of saturation vapor pressure. J. Appl. Meteor., 35, 601-609.
MAGNUS_A = 6.112  # hPa, saturation vapour pressure at 0 degC
MAGNUS_B = 17.625  # dimensionless
MAGNUS_C = 243.04  # degC

# The lower edge of the supported humidity domain, in per cent.
#
# §10.1 bounds relative humidity as `0 < RH <= 100`, but that open lower bound
# is a statement about physics, not about IEEE-754. A property test found the
# gap: `RH = 5e-324`, the smallest positive double, satisfies `0 < RH` and yet
# `RH/100` underflows to exactly zero, so `ln(RH/100)` raises `math domain
# error` — an exception naming neither this module nor the offending value.
#
# This floor is not a physical claim and must never be read as one. AWS humidity
# sensors resolve to about 0.1 per cent, and the driest surface air on record is
# near 1 per cent, so 0.001 per cent sits three orders of magnitude below
# anything an instrument can report: it cannot reject a real observation. It is
# simply the point below which the intermediate quantities stop being
# representable. A value beneath it is a corrupt reading, and classifying
# corrupt readings is QC layer 0's job (flag `3`), not this module's.
MIN_RELATIVE_HUMIDITY_PERCENT = 1e-3


def _check_temperature(t_celsius: float) -> None:
    """Refuse a temperature at the formula's pole.

    ``MAGNUS_C + T`` appears in every denominator and vanishes at
    ``T = -243.04 degC``. No admissible observation is anywhere near it — QC
    layer 0 bounds temperature to ``[-40, 60]`` (§10.1) — but a sentinel value
    such as ``-999`` that slipped past ingestion would otherwise produce a NaN
    that travels silently into a feature column and surfaces days later as an
    unexplainable model failure. Fail loudly at the boundary instead.
    """
    if t_celsius <= -MAGNUS_C:
        raise ValueError(
            f"temperature {t_celsius} degC is at or below the Magnus pole "
            f"(-{MAGNUS_C} degC); no physically admissible observation reaches it"
        )


def _check_relative_humidity(rh_percent: float) -> None:
    """Enforce ``0 < RH <= 100`` (§6.5, §10.1).

    The lower bound is ``MIN_RELATIVE_HUMIDITY_PERCENT`` rather than a literal
    zero. §10.1's ``0 < RH`` is a meteorological statement — relative humidity
    of exactly zero does not occur at the surface — but taken literally as a
    float comparison it admits denormals that make ``ln(RH/100)`` diverge or
    underflow. See the constant's own note for why the chosen floor cannot
    exclude a real observation.
    """
    if not MIN_RELATIVE_HUMIDITY_PERCENT <= rh_percent <= 100.0:
        raise ValueError(
            f"relative humidity {rh_percent} per cent is outside the admissible "
            f"range {MIN_RELATIVE_HUMIDITY_PERCENT} <= RH <= 100"
        )


def _gamma_saturated(t_celsius: float) -> float:
    """The temperature-only term ``B*T / (C + T)`` shared by both formulae."""
    return MAGNUS_B * t_celsius / (MAGNUS_C + t_celsius)


def saturation_vapour_pressure(t_celsius: float) -> float:
    """Saturation vapour pressure over liquid water, in hPa.

    ``e_s(T) = 6.112 * exp( 17.625*T / (243.04 + T) )``

    At ``T = 0`` this is exactly ``MAGNUS_A``, which is what the coefficient
    means.

    Args:
        t_celsius: Air temperature in degrees Celsius.

    Returns:
        Saturation vapour pressure in hectopascals. Always strictly positive.

    Raises:
        ValueError: If the temperature sits at or below the Magnus pole.
    """
    _check_temperature(t_celsius)
    return MAGNUS_A * math.exp(_gamma_saturated(t_celsius))


def vapour_pressure(t_celsius: float, rh_percent: float) -> float:
    """Actual vapour pressure, in hPa.

    ``e = e_s(T) * RH/100``

    This is the air-mass property the synthetic generator treats as primitive
    (§6.4) and the quantity Channel D reasons over (§10.4), because unlike RH it
    does not swing simply because the air warmed up.

    At ``RH = 100`` the formula reads ``e_s(T) * 100.0 / 100.0``, and that
    round trip is not guaranteed to return ``e_s(T)`` bit-for-bit — multiplying
    by ``100.0`` and dividing by ``100.0`` can round differently from
    multiplying by ``1.0`` directly. ``hypothesis`` found the case:
    ``vapour_pressure(33.5, 100.0)`` came back one ULP above
    ``saturation_vapour_pressure(33.5)``, which breaks ``e <= e_s`` as a hard
    inequality rather than as something merely close. Saturation is therefore
    answered directly, the same treatment ``dew_point`` already gets at
    ``RH = 100`` and for the same reason.

    Args:
        t_celsius: Air temperature in degrees Celsius.
        rh_percent: Relative humidity in per cent, ``0 < RH <= 100``.

    Returns:
        Actual vapour pressure in hectopascals. Never above the saturation
        value at the same temperature.

    Raises:
        ValueError: If the temperature or the relative humidity is inadmissible.
    """
    _check_relative_humidity(rh_percent)
    es = saturation_vapour_pressure(t_celsius)
    if rh_percent == 100.0:
        return es
    return es * rh_percent / 100.0


def dew_point(t_celsius: float, rh_percent: float) -> float:
    """Dew-point temperature, in degrees Celsius.

    ``gamma = ln(RH/100) + 17.625*T / (243.04 + T)``
    ``T_d   = 243.04*gamma / (17.625 - gamma)``

    The invariant ``Td <= T``, with equality exactly at ``RH = 100``, is
    algebraic rather than empirical: at saturation ``ln(1) = 0``, so
    ``gamma = B*T/(C+T)`` and the expression collapses to ``T``.

    In binary floating point it does not quite collapse, and it misses in *both*
    directions. At ``T = 40`` the two divisions return ``40.000000000000007``,
    an overshoot of one unit in the last place; at ``T = 1.275390625`` they
    return ``1.2753906249999998``, an undershoot of one. Neither is a rounding
    curiosity here. The overshoot trips Layer-0 QC (§10.1), which treats
    ``Td > T`` as **erroneous**, flag ``3``, and drops the observation from
    every rolling statistic — and fog and monsoon cloud hold RH at 100 for hours
    at a time, so it would condemn the most ordinary humid data in the record.
    The undershoot is milder but makes the invariant §10.2 states as "equality
    iff RH = 100" quietly untrue.

    Saturation is therefore answered from the algebra, which gives ``T`` exactly,
    instead of from a rounding of it. Below saturation the computed value still
    passes through ``min(..., T)``, because float error near ``RH = 99.99`` can
    push a legitimately-just-below value over the line.

    Neither guard can disguise a wrong formula:
    ``test_at_twenty_celsius_and_fifty_percent_matches_hand_computation`` and
    ``test_inverts_vapour_pressure`` both pin the unsaturated branch, which they
    never touch.

    Args:
        t_celsius: Air temperature in degrees Celsius.
        rh_percent: Relative humidity in per cent, ``0 < RH <= 100``.

    Returns:
        Dew-point temperature in degrees Celsius, never above ``t_celsius``.

    Raises:
        ValueError: If the temperature or the relative humidity is inadmissible.
    """
    _check_temperature(t_celsius)
    _check_relative_humidity(rh_percent)
    if rh_percent == 100.0:
        return t_celsius
    gamma = math.log(rh_percent / 100.0) + _gamma_saturated(t_celsius)
    return min(MAGNUS_C * gamma / (MAGNUS_B - gamma), t_celsius)


def dew_point_depression(t_celsius: float, rh_percent: float) -> float:
    """``T - Td``, in kelvin-equivalent degrees Celsius.

    A cross-variable feature in its own right (§10.3) and the most direct
    reading of how far the air is from saturation. Zero at saturation, and never
    negative for admissible humidity.

    Args:
        t_celsius: Air temperature in degrees Celsius.
        rh_percent: Relative humidity in per cent, ``0 < RH <= 100``.

    Returns:
        The dew-point depression in degrees.

    Raises:
        ValueError: If the temperature or the relative humidity is inadmissible.
    """
    return t_celsius - dew_point(t_celsius, rh_percent)
