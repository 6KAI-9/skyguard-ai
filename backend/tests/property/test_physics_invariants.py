"""Property-based tests for the derived physics (ROADMAP §16.2).

The unit tests in ``backend/tests/unit/engine/test_physics.py`` pin specific
hand-computed values. These do something different: they assert the invariants
that must hold across the *whole* admissible input domain, and let ``hypothesis``
hunt for the input that breaks them.

The domain is the one QC layer 0 admits (§10.1) — ``-40 <= T <= 60`` degC and
``0 < RH <= 100`` per cent — because a physics function is never legitimately
called outside it. Values beyond that raise, and the unit tests cover the
raising. The humidity lower bound is taken from
``MIN_RELATIVE_HUMIDITY_PERCENT`` rather than written as a literal; the comment
on that strategy explains why the distinction is not pedantic.

CLAUDE.md lists ``Td <= T`` under "testing invariants" as a standing property of
the system, not of one function. This file is where that claim is enforced.
"""

from __future__ import annotations

import math

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.physics import (
    MIN_RELATIVE_HUMIDITY_PERCENT,
    dew_point,
    dew_point_depression,
    saturation_vapour_pressure,
    vapour_pressure,
)

# The QC layer-0 admissible ranges (§10.1). `allow_nan` and `allow_infinity` are
# off: those are ingestion failures, refused before physics is ever reached.
TEMPERATURE = st.floats(min_value=-40.0, max_value=60.0, allow_nan=False, allow_infinity=False)
# The humidity bound is `MIN_RELATIVE_HUMIDITY_PERCENT`, read from the module
# rather than written here, so the strategy explores exactly the domain the
# module enforces and the two cannot drift apart.
#
# The first run of this file used a literal `0.0` with `exclude_min=True`, and
# hypothesis immediately produced `RH = 5e-324` — which satisfied the guard as
# it then stood and made `ln(RH/100)` raise `math domain error`. That was a real
# defect and was fixed in the module by introducing this floor; the strategy
# tracks the fix rather than papering over it. `test_rejects_the_smallest_
# positive_double` in the unit suite keeps the falsifying example itself pinned.
RELATIVE_HUMIDITY = st.floats(
    min_value=MIN_RELATIVE_HUMIDITY_PERCENT,
    max_value=100.0,
    allow_nan=False,
    allow_infinity=False,
)


@given(t=TEMPERATURE, rh=RELATIVE_HUMIDITY)
def test_dew_point_never_exceeds_air_temperature(t: float, rh: float) -> None:
    """``Td <= T``, everywhere. The invariant named in CLAUDE.md.

    Layer-0 QC treats a violation as erroneous (flag ``3``) and drops the
    observation from every rolling statistic, so a single input where the
    physics itself breaks the rule would fabricate QC failures on good data.
    """
    assert dew_point(t, rh) <= t


@given(t=TEMPERATURE)
def test_dew_point_equals_air_temperature_at_saturation(t: float) -> None:
    """The equality half of the invariant: ``Td == T`` exactly when ``RH = 100``."""
    assert dew_point(t, 100.0) == t


@given(t=TEMPERATURE, rh=RELATIVE_HUMIDITY)
def test_actual_vapour_pressure_never_exceeds_saturation(t: float, rh: float) -> None:
    """``e <= e_s``. Air cannot hold more vapour than saturation allows."""
    assert vapour_pressure(t, rh) <= saturation_vapour_pressure(t)


@given(t=TEMPERATURE, rh=RELATIVE_HUMIDITY)
def test_every_derived_quantity_is_finite_and_positive_where_it_must_be(
    t: float, rh: float
) -> None:
    """No NaN, no infinity, and both vapour pressures strictly positive.

    A NaN here does not announce itself — it propagates into a rolling median,
    poisons a feature column, and surfaces as an inexplicable model failure days
    later. Refusing it at the source is cheaper than finding it at P4.
    """
    es = saturation_vapour_pressure(t)
    e = vapour_pressure(t, rh)
    td = dew_point(t, rh)
    assert math.isfinite(es) and es > 0.0
    assert math.isfinite(e) and e > 0.0
    assert math.isfinite(td)


@given(t=TEMPERATURE, rh=RELATIVE_HUMIDITY)
def test_dew_point_depression_is_never_negative(t: float, rh: float) -> None:
    """The same invariant read as a feature (§10.3): ``T - Td >= 0``."""
    assert dew_point_depression(t, rh) >= 0.0


@given(t=TEMPERATURE, rh=RELATIVE_HUMIDITY)
def test_dew_point_inverts_vapour_pressure(t: float, rh: float) -> None:
    """``e_s(Td) == e(T, RH)`` — the definition of dew point.

    This is the property that ties the three functions into one consistent
    system. If someone later "optimises" one of them with a different
    approximation, this fails even though each function still looks reasonable
    in isolation.

    The tolerance is relative, not absolute, because ``e_s`` spans roughly
    0.19 hPa at -40 degC to 200 hPa at 60 degC — three orders of magnitude, so a
    fixed absolute tolerance would be simultaneously far too loose at the cold
    end and too tight at the warm one. The clamp at saturation shifts ``Td`` by
    at most an ULP, well inside this.
    """
    assert saturation_vapour_pressure(dew_point(t, rh)) == pytest.approx(
        vapour_pressure(t, rh), rel=1e-9
    )


@given(
    t_low=TEMPERATURE,
    delta=st.floats(min_value=0.01, max_value=100.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=200)
def test_saturation_vapour_pressure_is_monotonic_in_temperature(t_low: float, delta: float) -> None:
    """Warmer air saturates at a higher vapour pressure. Always.

    Monotonicity is what makes ``e_s`` invertible, which is what makes dew point
    well defined at all. Generating the pair as ``(t, t + delta)`` rather than
    two independent draws means every example actually exercises the property
    instead of being discarded when the draws happen to be ordered the wrong way.
    """
    t_high = min(t_low + delta, 60.0)
    if t_high <= t_low:
        return
    assert saturation_vapour_pressure(t_high) > saturation_vapour_pressure(t_low)
