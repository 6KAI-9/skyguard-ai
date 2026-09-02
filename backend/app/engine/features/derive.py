"""Derived thermodynamic columns, vectorised (ROADMAP §10.3, §10.2).

`app.engine.physics` is the authority for `Td`, `e` and `e_s`, and it is
deliberately scalar: pure functions, no dependencies, full coverage. The feature
library needs the same three quantities across 35 000-row frames per station, so
this module carries a Polars expression form of the same algebra.

**Two implementations of one formula is a divergence risk**, and it is managed
rather than ignored: the constants are imported from `physics` rather than
retyped, every branch `physics` guards is reproduced here for the same stated
reason, and `backend/tests/unit/test_features_derive.py` asserts agreement
against the scalar functions across the admissible domain rather than against
numbers written into a test file.

The one behavioural difference is what happens to inadmissible input. `physics`
raises, which is right for a single observation supplied by a caller who can
handle it. A frame has no such caller: the row is one of thirty-five thousand,
and raising would abort a whole station's feature build over one sentinel value
that Layer 0 (§10.1) has already flagged. So inadmissible input derives to
**null** — "not computable" — never to `NaN` or `inf`, which would flow silently
into every downstream rolling window and z-score and surface days later as an
unexplainable model failure.
"""

from __future__ import annotations

import polars as pl

from app.engine.physics import (
    MAGNUS_A,
    MAGNUS_B,
    MAGNUS_C,
    MIN_RELATIVE_HUMIDITY_PERCENT,
)

__all__ = ["DERIVED_COLUMNS", "MEASURED_COLUMNS", "add_derived"]

#: The three measured variables, in the order §2 fixes them.
MEASURED_COLUMNS: tuple[str, ...] = ("temperature", "pressure", "humidity")

#: The derived columns this module adds, in dependency order.
DERIVED_COLUMNS: tuple[str, ...] = (
    "saturation_vapour_pressure",
    "vapour_pressure",
    "dew_point",
    "dew_point_depression",
)


def _admissible_temperature() -> pl.Expr:
    """`T` where `physics._check_temperature` would accept it, else null.

    The pole at `T = -MAGNUS_C` sits in every denominator. Nulling here rather
    than testing for `inf` afterwards keeps the reason attached to the cause.
    """
    return pl.when(pl.col("temperature") > -MAGNUS_C).then(pl.col("temperature")).otherwise(None)


def _admissible_humidity() -> pl.Expr:
    """`RH` where `physics._check_relative_humidity` would accept it, else null."""
    return (
        pl.when(
            (pl.col("humidity") >= MIN_RELATIVE_HUMIDITY_PERCENT) & (pl.col("humidity") <= 100.0)
        )
        .then(pl.col("humidity"))
        .otherwise(None)
    )


def add_derived(frame: pl.DataFrame) -> pl.DataFrame:
    """Return `frame` with §10.3's four derived columns appended.

    The input is never mutated — §16.2's raw-immutability invariant applies at
    this boundary too, and Polars' `with_columns` already returns a new frame.

    Args:
        frame: An observation frame carrying at least `temperature` and
            `humidity` as floats. Rows may hold nulls; the grid is not resampled,
            because every lag and rolling window downstream assumes it is regular.

    Returns:
        A new frame with `saturation_vapour_pressure`, `vapour_pressure`,
        `dew_point` and `dew_point_depression` added. Each is null wherever its
        inputs are missing or outside the domain `physics` accepts, and finite
        everywhere else.
    """
    t = _admissible_temperature()
    rh = _admissible_humidity()

    # es(T) = A * exp(B*T / (C + T)) — the shared temperature-only term.
    gamma_saturated = MAGNUS_B * t / (MAGNUS_C + t)
    es = MAGNUS_A * gamma_saturated.exp()

    # e = es * RH/100, answered directly at saturation. `physics.vapour_pressure`
    # explains why: `es * 100.0 / 100.0` is not guaranteed to round-trip, and one
    # ULP above `es` breaks `e <= es` as a hard inequality.
    e = pl.when(rh == 100.0).then(es).otherwise(es * rh / 100.0)

    # Td: at saturation the algebra collapses to T exactly, and only the algebra
    # does — the two divisions overshoot by one ULP at T = 40, which Layer 0
    # would read as `Td > T`, i.e. erroneous, for ordinary fog and monsoon cloud.
    gamma = (rh / 100.0).log() + gamma_saturated
    td_unsaturated = MAGNUS_C * gamma / (MAGNUS_B - gamma)
    # `min(td, T)` written as a comparison rather than as `pl.min_horizontal`,
    # which *skips* nulls instead of propagating them: with a null `rh`,
    # `min_horizontal(null, T)` returns `T`, so a missing humidity reading would
    # have derived a dew point exactly equal to the temperature — a fabricated
    # saturation, indistinguishable downstream from real fog.
    td = pl.when(rh == 100.0).then(t).when(td_unsaturated > t).then(t).otherwise(td_unsaturated)

    return frame.with_columns(
        es.alias("saturation_vapour_pressure"),
        e.alias("vapour_pressure"),
        td.alias("dew_point"),
        (t - td).alias("dew_point_depression"),
    )
