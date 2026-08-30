"""Unit tests for the derived physics (ROADMAP §10.2).

Every expected value here is either an exact identity that follows from the
Alduchov--Eskridge (1996) formula algebraically, or a number hand-computed from
the published coefficients. None of them was copied out of this module's own
output -- ROADMAP §1.1 forbids that, and a constant lifted from actual output
only proves the code agrees with itself.

The formula, verbatim from ROADMAP §10.2::

    e_s(T) = 6.112 * exp( 17.625*T / (243.04 + T) )     [hPa]
    e      = e_s(T) * RH/100                            [hPa]
    gamma  = ln(RH/100) + 17.625*T / (243.04 + T)
    T_d    = 243.04*gamma / (17.625 - gamma)            [degC]
"""

from __future__ import annotations

import itertools
import math

import pytest

from app.engine.physics import (
    MAGNUS_A,
    MAGNUS_B,
    MAGNUS_C,
    MIN_RELATIVE_HUMIDITY_PERCENT,
    dew_point,
    dew_point_depression,
    saturation_vapour_pressure,
    vapour_pressure,
)


class TestCoefficients:
    """The coefficients are the published Alduchov--Eskridge (1996) set.

    ROADMAP §10.2 chose them over classical Magnus--Tetens (17.27 / 237.7)
    deliberately. Pinning them here means a silent edit to the constants breaks
    a test that names the paper, rather than quietly shifting every dew point in
    the system by a tenth of a degree.
    """

    def test_coefficients_are_alduchov_eskridge_1996(self) -> None:
        assert MAGNUS_A == 6.112
        assert MAGNUS_B == 17.625
        assert MAGNUS_C == 243.04


class TestSaturationVapourPressure:
    def test_at_zero_celsius_equals_the_leading_coefficient(self) -> None:
        """e_s(0) = 6.112 * exp(0) = 6.112 exactly. An identity, not a fit."""
        assert saturation_vapour_pressure(0.0) == pytest.approx(6.112, abs=1e-12)

    def test_at_twenty_celsius_matches_the_hand_computed_value(self) -> None:
        """Hand-computed: 17.625*20/263.04 = 1.34010036...,
        exp(that) = 3.8194..., x 6.112 = 23.3443 hPa.

        Cross-check: Wexler's accurate formulation gives 23.388 hPa at 20 degC,
        so this sits 0.19% low -- inside the <0.4% error Alduchov--Eskridge
        claim for their approximation. A value far from 23.34 means the formula
        is wrong, not merely imprecise.
        """
        assert saturation_vapour_pressure(20.0) == pytest.approx(23.3443, abs=5e-4)

    def test_is_strictly_increasing_in_temperature(self) -> None:
        temps = [-40.0, -20.0, -5.0, 0.0, 5.0, 20.0, 35.0, 50.0, 60.0]
        values = [saturation_vapour_pressure(t) for t in temps]
        assert all(b > a for a, b in itertools.pairwise(values))

    def test_is_positive_across_the_whole_physical_range(self) -> None:
        """QC layer 0 admits -40 <= T <= 60 (§10.1). e_s must be usable there."""
        assert all(saturation_vapour_pressure(float(t)) > 0.0 for t in range(-40, 61))


class TestVapourPressure:
    def test_at_saturation_equals_saturation_vapour_pressure(self) -> None:
        """RH = 100 per cent means e = e_s by definition."""
        for t in (-10.0, 0.0, 15.0, 30.0):
            assert vapour_pressure(t, 100.0) == pytest.approx(
                saturation_vapour_pressure(t), rel=1e-12
            )

    def test_scales_linearly_with_relative_humidity(self) -> None:
        """e = e_s * RH/100, so halving RH halves e, whatever T is."""
        assert vapour_pressure(25.0, 50.0) == pytest.approx(
            0.5 * saturation_vapour_pressure(25.0), rel=1e-12
        )

    def test_at_saturation_is_bit_identical_to_saturation_vapour_pressure(self) -> None:
        """`hypothesis` found `vapour_pressure(33.5, 100.0)` one ULP above
        `saturation_vapour_pressure(33.5)` — a genuine violation of `e <= e_s`,
        not a tolerance artefact.

        The formula is `e_s(T) * RH/100`. At `RH = 100` that is
        `e_s(T) * 100.0 / 100.0`: multiplying by 100.0 and dividing by 100.0 is
        not guaranteed to round-trip exactly in binary floating point, even
        though multiplying by `1.0` directly is. Saturation is therefore
        answered directly rather than through the general formula, the same
        treatment `dew_point` already gets at `RH = 100` and for the same
        reason: the property `e <= e_s` must hold as `<=`, not "within a
        tolerance of `<=`".
        """
        assert vapour_pressure(33.5, 100.0) == saturation_vapour_pressure(33.5)

    def test_rejects_relative_humidity_at_or_below_zero(self) -> None:
        """§6.5 and §10.1: 0 < RH <= 100. RH = 0 is physically implausible at
        the surface and is treated as suspect, not as a valid input.
        """
        with pytest.raises(ValueError, match="relative humidity"):
            vapour_pressure(20.0, 0.0)

    def test_rejects_relative_humidity_above_one_hundred(self) -> None:
        with pytest.raises(ValueError, match="relative humidity"):
            vapour_pressure(20.0, 100.1)


class TestDewPoint:
    def test_equals_air_temperature_exactly_at_saturation(self) -> None:
        """The invariant ROADMAP §10.2 states: Td <= T, equality iff RH = 100.

        This is provable, not empirical. At RH = 100, ln(1) = 0, so
        gamma = B*T/(C+T) and Td = C*gamma/(B - gamma) reduces to T. An
        implementation that fails this has the algebra wrong.
        """
        for t in (-20.0, -0.5, 0.0, 12.3, 45.0):
            assert dew_point(t, 100.0) == t

    def test_equality_at_saturation_is_exact_not_merely_close(self) -> None:
        """ROADMAP §10.2 states equality at ``RH = 100`` as an invariant, so it
        must hold as ``==``, not as "within a tolerance".

        ``hypothesis`` produced ``T = 1.275390625``, where evaluating the two
        divisions in binary returns ``1.2753906249999998`` — an *under*shoot of
        one ULP, which the ``min()`` clamp does not catch because it only guards
        the other direction. The algebra proves the answer is exactly ``T``, so
        the implementation returns exactly ``T`` rather than a rounding of it.
        """
        assert dew_point(1.275390625, 100.0) == 1.275390625

    def test_at_twenty_celsius_and_fifty_percent_matches_hand_computation(self) -> None:
        """Hand-computed::

            gamma = ln(0.5) + 1.34010036
                  = -0.69314718 + 1.34010036 = 0.64695318
            Td    = 243.04*0.64695318 / (17.625 - 0.64695318)
                  = 157.23550 / 16.97804682 = 9.26111 degC

        Cross-check: the textbook dew point for 20 degC at 50 per cent RH is
        about 9.3 degC.
        """
        assert dew_point(20.0, 50.0) == pytest.approx(9.26111, abs=5e-5)

    def test_is_below_air_temperature_whenever_air_is_unsaturated(self) -> None:
        for t in (-15.0, 0.0, 22.0, 55.0):
            for rh in (1.0, 25.0, 60.0, 99.9):
                assert dew_point(t, rh) < t

    def test_never_exceeds_air_temperature_even_at_exact_saturation(self) -> None:
        """``Td <= T`` must hold as a hard inequality, not merely to within
        float tolerance.

        This is not pedantry about the last bit. Layer-0 QC (§10.1) flags
        ``Td > T`` as **erroneous** -- flag ``3``, the value is excluded from
        every rolling statistic. The algebra collapses to ``Td == T`` at
        saturation, but evaluating it in binary floating point overshoots by an
        ULP at some temperatures. Saturated air is not exotic: fog and monsoon
        cloud sit at RH = 100 for hours. Left uncorrected, this manufactures
        erroneous flags on the most ordinary humid data in the record.
        """
        for t in (-30.0, -12.5, 0.0, 17.3, 28.0, 40.0, 55.0, 60.0):
            assert dew_point(t, 100.0) <= t

    def test_is_strictly_increasing_in_relative_humidity(self) -> None:
        values = [dew_point(20.0, rh) for rh in (10.0, 30.0, 50.0, 80.0, 100.0)]
        assert all(b > a for a, b in itertools.pairwise(values))

    def test_inverts_vapour_pressure(self) -> None:
        """Td is the temperature at which the actual vapour pressure would be
        the saturation vapour pressure, so e_s(Td) must equal e(T, RH). This
        ties the two functions together -- they cannot drift apart silently.
        """
        for t, rh in ((5.0, 40.0), (30.0, 85.0), (-10.0, 70.0)):
            assert saturation_vapour_pressure(dew_point(t, rh)) == pytest.approx(
                vapour_pressure(t, rh), rel=1e-9
            )

    def test_rejects_relative_humidity_at_or_below_zero(self) -> None:
        """ln(0) is -inf; guarding is the difference between a clear error and a
        NaN that travels silently into a feature vector.
        """
        with pytest.raises(ValueError, match="relative humidity"):
            dew_point(20.0, 0.0)

    def test_rejects_relative_humidity_above_one_hundred(self) -> None:
        with pytest.raises(ValueError, match="relative humidity"):
            dew_point(20.0, 101.0)


class TestDewPointDepression:
    def test_is_the_difference_between_air_and_dew_point_temperature(self) -> None:
        assert dew_point_depression(20.0, 50.0) == pytest.approx(
            20.0 - dew_point(20.0, 50.0), rel=1e-12
        )

    def test_is_zero_at_saturation(self) -> None:
        assert dew_point_depression(18.0, 100.0) == pytest.approx(0.0, abs=1e-9)

    def test_is_never_negative_for_valid_humidity(self) -> None:
        assert all(
            dew_point_depression(t, rh) >= 0.0
            for t in (-30.0, 0.0, 40.0)
            for rh in (1.0, 50.0, 100.0)
        )


class TestHumidityFloor:
    """The admissible humidity domain has a floor, and it is enforced.

    ``hypothesis`` found the reason: ``RH = 5e-324``, the smallest positive
    double, satisfies ``0 < RH`` and so passed the original guard — but
    ``RH/100`` then underflows to exactly ``0.0`` and ``math.log(0.0)`` raises a
    bare ``math domain error`` naming neither the argument nor the module. The
    declared domain and the supported domain disagreed.

    ``MIN_RELATIVE_HUMIDITY_PERCENT`` closes the gap. It is not a physics claim
    — it is three orders of magnitude below the finest resolution any AWS
    reports, so it cannot reject a real observation — it is the point below
    which IEEE-754 doubles stop being able to represent the intermediate
    quantities. Anything under it is a corrupt reading, which is QC layer 0's
    business (flag ``3``), not the physics module's.
    """

    def test_the_floor_is_far_below_any_instrument_resolution(self) -> None:
        """Guards against the floor being raised into the range of real data.

        AWS humidity sensors report to about 0.1 per cent at best; the driest
        surface air on record is around 1 per cent. A floor at or above 0.01
        would start refusing observations that an instrument could genuinely
        produce, turning a numerical guard into a silent data filter.
        """
        assert 0.0 < MIN_RELATIVE_HUMIDITY_PERCENT <= 0.001

    def test_accepts_relative_humidity_exactly_at_the_floor(self) -> None:
        """TM-18's principle: test *at* the bound, not near it."""
        assert math.isfinite(dew_point(20.0, MIN_RELATIVE_HUMIDITY_PERCENT))
        assert vapour_pressure(20.0, MIN_RELATIVE_HUMIDITY_PERCENT) > 0.0

    def test_rejects_the_smallest_positive_double(self) -> None:
        """The exact falsifying example hypothesis produced.

        The failure to prevent is not "it raises" — it already raised. It is
        raising ``math domain error``, which sends whoever reads the traceback
        looking for a bug in ``math.log`` rather than at the humidity value that
        actually caused it.
        """
        with pytest.raises(ValueError, match="relative humidity"):
            dew_point(0.0, 5e-324)
        with pytest.raises(ValueError, match="relative humidity"):
            vapour_pressure(0.0, 5e-324)

    def test_rejects_humidity_just_below_the_floor(self) -> None:
        with pytest.raises(ValueError, match="relative humidity"):
            dew_point(20.0, MIN_RELATIVE_HUMIDITY_PERCENT * 0.5)


class TestNumericalRobustness:
    def test_handles_the_coldest_admissible_temperature(self) -> None:
        """-40 degC is the QC lower bound (§10.1); the functions must be defined
        there rather than raising or returning NaN.
        """
        assert math.isfinite(saturation_vapour_pressure(-40.0))
        assert math.isfinite(dew_point(-40.0, 30.0))

    def test_handles_the_hottest_admissible_temperature(self) -> None:
        assert math.isfinite(saturation_vapour_pressure(60.0))
        assert math.isfinite(dew_point(60.0, 30.0))

    def test_rejects_a_temperature_at_the_formula_singularity(self) -> None:
        """The denominator C + T vanishes at T = -243.04 degC. That is far below
        any admissible observation, but a NaN escaping into a feature column is
        the kind of failure that surfaces on Day 17, so it is refused here.
        """
        with pytest.raises(ValueError, match="temperature"):
            saturation_vapour_pressure(-MAGNUS_C)
