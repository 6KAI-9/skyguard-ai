"""Unit tests for the vectorised derived-physics columns (ROADMAP §10.3).

`engine/physics.py` is the authority for Td, e and e_s, and it is scalar. The
feature library needs the same three quantities over 35 000-row frames, so it
carries a Polars expression form of the same algebra. Two implementations of one
formula is a divergence risk, and these tests are what makes the divergence
loud: every assertion here compares the vectorised column against the scalar
function rather than against a number typed into this file.

The one exception is `test_matches_a_hand_computation_at_twenty_and_fifty`,
which pins the vectorised path to arithmetic done by hand — so a mistake copied
faithfully into *both* implementations still fails.
"""

from __future__ import annotations

import datetime as dt
import math

import polars as pl
import pytest

from app.engine import physics
from app.engine.features.derive import add_derived

UTC = dt.UTC

# Relative tolerance for "the two implementations compute the same formula".
#
# Not zero, and it cannot be. `math.exp` and `math.log` come from the platform's
# libm; Polars evaluates `Expr.exp()` and `Expr.log()` through its own kernels.
# Correctly-rounded results from two implementations may still differ in the last
# place, and the error compounds through the two divisions in the dew-point
# expression. Observed worst case across this domain is about 2 ULP.
#
# 1e-13 is roughly fifty times the double-precision epsilon and about twelve
# orders of magnitude tighter than any transcription error could hide in: a
# swapped Magnus coefficient moves the result in the third decimal place, a
# wrong operator ordering in the sixth. Exact equality is asserted separately,
# and only where it is actually available -- `TestTheInvariantsPhysicsGuards`
# pins the `RH = 100` branch, which is a branch and not arithmetic.
AGREEMENT_TOLERANCE = 1e-13

# The companion absolute floor, in the unit of the quantity being compared
# (degrees Celsius, or hPa).
#
# A relative tolerance alone is the wrong instrument near zero. At T = 0 degC and
# RH = 99.99 %, `gamma = ln(0.9999) + 0` is about -1e-4 and the dew point works
# out near -0.00138 degC: the leading digits cancel, so a last-place difference
# in `log` lands in the *twelfth* significant figure of a number whose magnitude
# is a thousandth of a degree. The disagreement is 1.5e-15 degC in absolute
# terms -- physically nothing -- but 1.1e-12 in relative terms.
#
# 1e-9 degC is nine orders of magnitude below the 0.1 degC an AWS thermometer
# resolves, so nothing this floor admits could ever be a real disagreement.
# `pytest.approx` passes a comparison that satisfies *either* bound, which is
# what is wanted: relative where the quantity is large, absolute where it cancels.
AGREEMENT_ABSOLUTE_FLOOR = 1e-9


def _frame(rows: list[tuple[float | None, float | None]]) -> pl.DataFrame:
    """Build a minimal hourly observation frame from (temperature, humidity)."""
    start = dt.datetime(2024, 1, 1, tzinfo=UTC)
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * len(rows),
            "time": [start + dt.timedelta(hours=i) for i in range(len(rows))],
            "temperature": [t for t, _ in rows],
            "pressure": [1013.0] * len(rows),
            "humidity": [rh for _, rh in rows],
        }
    )


class TestAgreementWithTheScalarModule:
    def test_dew_point_matches_the_scalar_module_across_the_admissible_range(self) -> None:
        rows = [
            (t, rh)
            for t in (-40.0, -10.0, 0.0, 12.5, 20.0, 33.5, 45.0, 55.0)
            for rh in (0.5, 12.0, 50.0, 78.3, 99.99, 100.0)
        ]
        out = add_derived(_frame(rows))
        for (t, rh), got in zip(rows, out["dew_point"], strict=True):
            assert got == pytest.approx(
                physics.dew_point(t, rh), rel=AGREEMENT_TOLERANCE, abs=AGREEMENT_ABSOLUTE_FLOOR
            )

    def test_vapour_pressure_matches_the_scalar_module_across_the_admissible_range(self) -> None:
        rows = [
            (t, rh)
            for t in (-40.0, -10.0, 0.0, 12.5, 20.0, 33.5, 45.0, 55.0)
            for rh in (0.5, 12.0, 50.0, 78.3, 99.99, 100.0)
        ]
        out = add_derived(_frame(rows))
        for (t, rh), got in zip(rows, out["vapour_pressure"], strict=True):
            assert got == pytest.approx(
                physics.vapour_pressure(t, rh),
                rel=AGREEMENT_TOLERANCE,
                abs=AGREEMENT_ABSOLUTE_FLOOR,
            )

    def test_saturation_vapour_pressure_matches_the_scalar_module(self) -> None:
        rows = [(t, 50.0) for t in (-40.0, -10.0, 0.0, 12.5, 20.0, 33.5, 45.0, 55.0)]
        out = add_derived(_frame(rows))
        for (t, _), got in zip(rows, out["saturation_vapour_pressure"], strict=True):
            assert got == pytest.approx(
                physics.saturation_vapour_pressure(t),
                rel=AGREEMENT_TOLERANCE,
                abs=AGREEMENT_ABSOLUTE_FLOOR,
            )

    def test_dew_point_depression_matches_the_scalar_module(self) -> None:
        rows = [(20.0, 50.0), (33.5, 100.0), (-5.0, 80.0)]
        out = add_derived(_frame(rows))
        for (t, rh), got in zip(rows, out["dew_point_depression"], strict=True):
            assert got == pytest.approx(
                physics.dew_point_depression(t, rh),
                rel=AGREEMENT_TOLERANCE,
                abs=AGREEMENT_ABSOLUTE_FLOOR,
            )


class TestTheInvariantsPhysicsGuards:
    def test_dew_point_equals_temperature_exactly_at_saturation(self) -> None:
        """The §10.2 equality case, which is where the scalar module needed a guard.

        `min(C*gamma/(B-gamma), T)` overshoots by one ULP at T = 40; the same
        overshoot in the vectorised path would make Layer 0 (§10.1) call fog and
        monsoon cloud erroneous. Equality here has to be exact, not approximate.
        """
        rows = [(t, 100.0) for t in (-30.0, 0.0, 1.275390625, 20.0, 40.0, 50.0)]
        out = add_derived(_frame(rows))
        for (t, _), got in zip(rows, out["dew_point"], strict=True):
            assert got == t

    def test_vapour_pressure_never_exceeds_saturation(self) -> None:
        rows = [
            (t, rh)
            for t in (-20.0, 0.0, 15.0, 33.5, 40.0, 52.0)
            for rh in (1.0, 50.0, 99.999, 100.0)
        ]
        out = add_derived(_frame(rows))
        for e, es in zip(out["vapour_pressure"], out["saturation_vapour_pressure"], strict=True):
            assert e <= es

    def test_dew_point_never_exceeds_temperature(self) -> None:
        rows = [
            (t, rh) for t in (-20.0, 0.0, 15.0, 40.0, 52.0) for rh in (1.0, 50.0, 99.999, 100.0)
        ]
        out = add_derived(_frame(rows))
        for (t, _), got in zip(rows, out["dew_point"], strict=True):
            assert got <= t


class TestHandComputation:
    def test_matches_a_hand_computation_at_twenty_and_fifty(self) -> None:
        """T = 20 degC, RH = 50 %, computed here from the Magnus coefficients.

        Independent of both implementations: `math.exp` and `math.log` are the
        standard library's, and the arithmetic is written out rather than called.
        """
        es = 6.112 * math.exp(17.625 * 20.0 / (243.04 + 20.0))
        e = es * 0.5
        gamma = math.log(0.5) + 17.625 * 20.0 / (243.04 + 20.0)
        td = 243.04 * gamma / (17.625 - gamma)

        out = add_derived(_frame([(20.0, 50.0)]))

        assert out["saturation_vapour_pressure"][0] == pytest.approx(es, abs=1e-12)
        assert out["vapour_pressure"][0] == pytest.approx(e, abs=1e-12)
        assert out["dew_point"][0] == pytest.approx(td, abs=1e-12)
        assert out["dew_point_depression"][0] == pytest.approx(20.0 - td, abs=1e-12)


class TestMissingness:
    def test_a_missing_input_yields_missing_derived_values_and_never_raises(self) -> None:
        """Layer 0 leaves nulls in place (§10.1); the feature library must too.

        The scalar module raises on inadmissible input. Vectorised, there is no
        row to raise about — a null propagates, and the alternative (dropping the
        row) would silently break the regular hourly grid every rolling window
        and lag depends on.
        """
        out = add_derived(_frame([(20.0, 50.0), (None, 50.0), (20.0, None), (None, None)]))

        assert out["dew_point"][0] is not None
        assert out["dew_point"][1] is None
        assert out["dew_point"][2] is None
        assert out["dew_point"][3] is None
        assert out["saturation_vapour_pressure"][2] is not None
        assert out["saturation_vapour_pressure"][1] is None


class TestFrameContract:
    def test_the_input_frame_is_never_mutated(self) -> None:
        """§16.2's raw-immutability invariant, at the feature boundary."""
        frame = _frame([(20.0, 50.0), (21.0, 55.0)])
        before = frame.clone()

        add_derived(frame)

        assert frame.equals(before)
        assert "dew_point" not in frame.columns

    def test_the_original_columns_survive_unchanged(self) -> None:
        frame = _frame([(20.0, 50.0), (21.0, 55.0)])

        out = add_derived(frame)

        for column in frame.columns:
            assert out[column].to_list() == frame[column].to_list()


class TestInadmissibleInput:
    """Values the scalar module refuses must become null, never NaN or inf.

    `physics.py` raises `ValueError` outside its domain — at or below the Magnus
    pole (-243.04 degC) and for RH outside `(0, 100]`. Vectorised there is
    nothing to raise, and the arithmetic does not fail loudly: `ln(0)` is `-inf`
    and `C + T = 0` divides to `inf`, both of which would flow silently into
    every rolling mean and z-score downstream. Layer 0 (§10.1) should have
    masked such a row already, so this is defence in depth — but a feature
    library that turns bad input into `inf` rather than into "unknown" is a
    §1.1 silent failure.
    """

    def test_a_temperature_at_or_below_the_magnus_pole_derives_to_null(self) -> None:
        out = add_derived(_frame([(-physics.MAGNUS_C, 50.0), (-300.0, 50.0), (20.0, 50.0)]))

        assert out["saturation_vapour_pressure"][0] is None
        assert out["saturation_vapour_pressure"][1] is None
        assert out["dew_point"][0] is None
        assert out["dew_point"][1] is None
        assert out["saturation_vapour_pressure"][2] is not None

    def test_humidity_outside_the_admissible_range_derives_to_null(self) -> None:
        out = add_derived(_frame([(20.0, 0.0), (20.0, 100.5), (20.0, -3.0), (20.0, 50.0)]))

        for index in (0, 1, 2):
            assert out["vapour_pressure"][index] is None
            assert out["dew_point"][index] is None
        assert out["vapour_pressure"][3] is not None

    def test_saturation_vapour_pressure_ignores_humidity_entirely(self) -> None:
        """e_s is a function of temperature alone, so a bad RH must not void it."""
        out = add_derived(_frame([(20.0, 400.0)]))

        assert out["saturation_vapour_pressure"][0] == pytest.approx(
            physics.saturation_vapour_pressure(20.0),
            rel=AGREEMENT_TOLERANCE,
            abs=AGREEMENT_ABSOLUTE_FLOOR,
        )
        assert out["vapour_pressure"][0] is None

    def test_no_derived_column_ever_holds_a_nan_or_an_infinity(self) -> None:
        rows = [
            (-243.04, 50.0),
            (-243.05, 50.0),
            (-1000.0, 0.0),
            (20.0, 0.0),
            (20.0, 1e9),
            (None, None),
            (20.0, 50.0),
        ]
        out = add_derived(_frame(rows))

        for column in (
            "dew_point",
            "vapour_pressure",
            "saturation_vapour_pressure",
            "dew_point_depression",
        ):
            for value in out[column]:
                if value is not None:
                    assert math.isfinite(value), f"{column} held a non-finite value"
