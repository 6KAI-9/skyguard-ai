"""Station-relative context features (ROADMAP §10.3).

Three families that describe an observation against its own station's history
rather than against a constant: the climatology z-score, the run-length state,
and the cross-variable sign product.

**The climatology reference is expanding, not whole-record.** §10.3 asks for a
z-score "against that station's own climatology for that hour-of-day and month
-- not a global threshold". Computed the obvious way -- the mean and standard
deviation of every observation in that (month, hour) cell -- the value being
scored is one of the values forming its own reference, so a gross outlier
inflates the standard deviation it is then divided by and deflates its own
score. On a sealed test set that is straightforward leakage (§14.1), and it
flatters exactly the observations the system exists to catch.

So the reference for row `t` is built from the rows of the same cell that come
strictly *before* `t`. Every score is therefore computable from data `< t`,
which is stronger than §16.2 requires and costs only the head of each cell,
where `MINIMUM_CLIMATOLOGY_SAMPLES` has not yet accumulated and the score is
null. A four-year hourly record gives roughly thirty observations per cell per
year, so the reference is populated within the first month of each cell.

The variance is accumulated as sums and sums of squares, on values shifted by
the cell's first observation. The shift is not a micro-optimisation. Without it
a cell that has recorded exactly 20.0 degC thirty times -- which is what a stuck
sensor looks like -- yields `E[x^2] - E[x]^2` of order 1e-13 instead of zero, and
the square root of that is a denominator near 3e-7. The z-score it produces is
in the millions, from a cell with no spread at all. Clamping at zero cannot
catch it, because the residue is positive; shifting eliminates it, because
identical values centre to exactly 0.0. A unit test pins the case.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from app.engine.features.temporal import FEATURE_VARIABLES

__all__ = [
    "MINIMUM_CLIMATOLOGY_SAMPLES",
    "RESIDUAL_PROXY_WINDOW_HOURS",
    "ClimatologyPrior",
    "add_climatology_z",
    "add_cross_variable",
    "add_run_lengths",
    "climatology_prior",
]

#: Prior observations a (month, hour) cell needs before it will score anything.
#:
#: Ten. Below that the sample standard deviation is dominated by which handful
#: of days happened to come first, and a z-score against it reports that
#: accident rather than the station's climatology. Null instead -- "no
#: climatology yet" is a state every consumer can see and handle, whereas a
#: confident z-score computed from three readings is not distinguishable from a
#: real one.
MINIMUM_CLIMATOLOGY_SAMPLES = 10

#: The trailing window whose median stands in for a model residual until
#: Channel C exists (§10.5, P4).
RESIDUAL_PROXY_WINDOW_HOURS = 24


_MONTH = "__climatology_month"
_HOUR = "__climatology_hour"


@dataclass(frozen=True)
class ClimatologyPrior:
    """One station's earlier record, reduced to running totals per (month, hour) cell.

    **Why it exists.** The reference is expanding, so a row's z depends on every
    earlier reading in its cell -- years of them, for the benchmark. A live
    window of 169 hours holds at most seven per cell, below
    `MINIMUM_CLIMATOLOGY_SAMPLES`, so scored alone every z in it is null and the
    channels that read z fall silent. Serving was a different detector from the
    one measured until the earlier record was carried in (BLOCKERS 2026-09-24).

    Per variable, `cells` holds the cell's anchor (its first observed value),
    the observed count, and the sum and sum of squares of values centred on that
    anchor -- exactly the totals `add_climatology_z` accumulates, so continuing
    from them is the same computation, not an approximation of it.
    """

    cells: pl.DataFrame


def climatology_prior(
    history: pl.DataFrame,
    *,
    variables: tuple[str, ...] = FEATURE_VARIABLES,
) -> ClimatologyPrior:
    """Reduce `history` to the totals `add_climatology_z` would have reached by its end.

    Args:
        history: One station's observations **strictly before** the frame the
            prior will seed, carrying `time` and every column in `variables`.
            Nothing here checks that ordering; `build_features` enforces it,
            because only it knows where the scored frame starts.
        variables: Columns to reduce.
    """
    keyed = history.with_columns(
        pl.col("time").dt.month().alias(_MONTH), pl.col("time").dt.hour().alias(_HOUR)
    )
    totals: list[pl.Expr] = []
    for variable in variables:
        value = pl.col(variable).cast(pl.Float64)
        anchor = value.drop_nulls().first()
        centred = value - anchor
        totals.extend(
            [
                anchor.alias(f"{variable}__anchor"),
                value.is_not_null().sum().cast(pl.Int64).alias(f"{variable}__count"),
                centred.fill_null(0.0).sum().alias(f"{variable}__total"),
                (centred * centred).fill_null(0.0).sum().alias(f"{variable}__squares"),
            ]
        )
    return ClimatologyPrior(cells=keyed.group_by([_MONTH, _HOUR]).agg(totals))


def add_climatology_z(
    frame: pl.DataFrame,
    *,
    variables: tuple[str, ...] = FEATURE_VARIABLES,
    prior: ClimatologyPrior | None = None,
) -> pl.DataFrame:
    """Return `frame` with `{variable}_climatology_z` columns added.

    The score is `(x - mean) / std` over the same station's prior observations
    in the same (month, hour-of-day) cell.

    Args:
        frame: One station's observations, time-ordered, carrying `time`.
        variables: Columns to score.
        prior: The station's record before `frame`, as totals. Without it the
            reference starts empty at the frame's first row, which is right for
            a whole record and wrong for a short live window.

    Returns:
        A new frame. A score is null where the observation is missing, where the
        cell holds fewer than `MINIMUM_CLIMATOLOGY_SAMPLES` prior observations,
        or where those observations have no spread -- the last of which is a
        division by zero, and a station that has read exactly 20.0 degC at 09:00
        for a month is making a statement about the sensor, not about anomaly.
    """
    cell = [pl.col("time").dt.month(), pl.col("time").dt.hour()]

    working = frame
    if prior is not None:
        working = frame.with_columns(
            pl.col("time").dt.month().alias(_MONTH), pl.col("time").dt.hour().alias(_HOUR)
        ).join(prior.cells, on=[_MONTH, _HOUR], how="left", maintain_order="left")

    expressions: list[pl.Expr] = []
    for variable in variables:
        value = pl.col(variable).cast(pl.Float64)
        observed = value.is_not_null()

        # The prior's totals, or an empty start. Zero counts and sums leave the
        # arithmetic below exactly as it was with no prior, so the whole-record
        # path the benchmark measured is unchanged.
        if prior is None:
            prior_anchor: pl.Expr = pl.lit(None, dtype=pl.Float64)
            prior_count: pl.Expr = pl.lit(0, dtype=pl.Int64)
            prior_total: pl.Expr = pl.lit(0.0)
            prior_squares: pl.Expr = pl.lit(0.0)
        else:
            prior_anchor = pl.col(f"{variable}__anchor")
            prior_count = pl.col(f"{variable}__count").fill_null(0)
            prior_total = pl.col(f"{variable}__total").fill_null(0.0)
            prior_squares = pl.col(f"{variable}__squares").fill_null(0.0)

        # Every sum is accumulated on values *shifted by the cell's first
        # observation*. Variance is invariant under that shift, and without it
        # the sum-of-squares form cancels catastrophically: a cell that has read
        # exactly 20.0 degC thirty times gives `E[x^2] - E[x]^2` of order 1e-13
        # rather than zero, whose square root is 3e-7 -- a denominator that
        # turns a rounding error into a z-score of several million. Clamping at
        # zero does not help, because the residue is positive. Shifting does:
        # identical values centre to exactly 0.0, so the variance is exactly 0.0
        # and the score is correctly withheld.
        #
        # The anchor is the first *observed* value in the cell, which lies at or
        # before every row it is used for, so it costs nothing in causality.
        # With a prior it is the prior's anchor, because the prior's totals are
        # centred on it and a sum is only continued on the same centring.
        anchor = pl.coalesce(prior_anchor, value.drop_nulls().first().over(cell))
        centred = value - anchor

        # `shift(1)` after the cumulative sum is what makes the reference
        # strictly prior: row `t` reads the totals as they stood at `t - 1`.
        # Both the accumulation and the shift are taken `over` the cell, so a
        # row's predecessor is the previous observation *in its own cell*, not
        # the previous row of the frame. The prior's totals are added on top.
        count = prior_count + observed.cast(pl.Int64).cum_sum().shift(1).over(cell).fill_null(0)
        total = prior_total + centred.fill_null(0.0).cum_sum().shift(1).over(cell).fill_null(0.0)
        total_squares = prior_squares + (centred * centred).fill_null(0.0).cum_sum().shift(1).over(
            cell
        ).fill_null(0.0)

        mean = total / count
        variance = ((total_squares - count * mean * mean) / (count - 1)).clip(lower_bound=0.0)
        deviation = variance.sqrt()

        expressions.append(
            pl.when((count >= MINIMUM_CLIMATOLOGY_SAMPLES) & (deviation > 0.0) & observed)
            .then((centred - mean) / deviation)
            .otherwise(None)
            .alias(f"{variable}_climatology_z")
        )

    # Computed on `working`, which carries the prior's columns, and returned on
    # `frame`, which does not: the join is an implementation detail, and each
    # (month, hour) key appears once in the prior, so the rows still line up.
    return frame.with_columns(working.select(expressions).get_columns())


def _trailing_run(flag: pl.Expr) -> pl.Expr:
    """Count consecutive true values of `flag` ending at each row; 0 where false.

    The grouping trick -- label runs by the cumulative count of falses, then take
    the position within the label -- puts the *boundary* row in the same group as
    the trues that follow it, so the position over-counts by one. Subtracting one
    fixes every group except the first, which has no boundary row above it
    because no false has yet occurred; that case is corrected explicitly.
    """
    boundaries = (~flag).cum_sum()
    position = pl.int_range(0, pl.len()).over(boundaries)
    return pl.when(~flag).then(0).when(boundaries == 0).then(position + 1).otherwise(position)


def add_run_lengths(
    frame: pl.DataFrame,
    *,
    variables: tuple[str, ...] = FEATURE_VARIABLES,
) -> pl.DataFrame:
    """Return `frame` with §10.3's three run-length states added per variable.

    * `{variable}_identical_run` -- consecutive equal observed values, counting
      the current one. A stuck sensor (§9.1's FROZEN) is this column climbing.
    * `{variable}_missing_run` -- consecutive missing values, zero when the
      current value was observed.
    * `{variable}_same_sign_run_{w}h` -- consecutive same-sign deviations from
      the trailing median. §10.3 says "same-sign residuals"; the model residual
      it means belongs to Channel C, which is P4, so the deviation from the
      station's own trailing median stands in for now and the window is written
      into the column name so the two can never be confused.

    Args:
        frame: One station's observations on a regular hourly grid, already
            carrying `{variable}_rollmedian_{w}h` from `add_rolling`.
        variables: Columns to describe.

    Returns:
        A new frame. The input is not mutated.

    Raises:
        ValueError: If a required trailing-median column is absent. Raised
            rather than silently skipping the column: a feature matrix quietly
            missing a third of its state columns still trains and still scores.
    """
    window = RESIDUAL_PROXY_WINDOW_HOURS
    expressions: list[pl.Expr] = []

    for variable in variables:
        median_column = f"{variable}_rollmedian_{window}h"
        if median_column not in frame.columns:
            raise ValueError(
                f"add_run_lengths needs {median_column!r}, which add_rolling produces; "
                f"run the rolling statistics before the run-length state"
            )

        value = pl.col(variable)
        observed = value.is_not_null()

        # `eq_missing` rather than `==`, whose result is null when either side
        # is null -- and a null continuation flag would silently end every run.
        identical = value.eq_missing(value.shift(1)) & observed
        # `+ 1` because a value is a run of one even when it differs from its
        # predecessor; `_trailing_run` counts continuations, not members.
        expressions.append(
            pl.when(observed)
            .then(_trailing_run(identical) + 1)
            .otherwise(None)
            .alias(f"{variable}_identical_run")
        )

        expressions.append(_trailing_run(~observed).alias(f"{variable}_missing_run"))

        residual = value - pl.col(median_column)
        same_sign = residual.sign().eq_missing(residual.sign().shift(1)) & residual.is_not_null()
        expressions.append(
            pl.when(residual.is_not_null())
            .then(_trailing_run(same_sign) + 1)
            .otherwise(None)
            .alias(f"{variable}_same_sign_run_{window}h")
        )

    return frame.with_columns(expressions)


def add_cross_variable(frame: pl.DataFrame) -> pl.DataFrame:
    """Return `frame` with §10.3's `delta_t_delta_rh_sign` added.

    `sign(dT) * sign(dRH)`, in `{-1, 0, +1}`.

    One air mass warming holds its vapour pressure while its relative humidity
    falls, so the ordinary daytime signature is **negative**. A positive product
    -- warming *and* moistening, or cooling *and* drying, within one hour --
    means either advection of different air or a sensor that has stopped
    tracking the one next to it, and telling those two apart is Channel D's job
    (§10.4). This column is the cheap flag that makes the case worth looking at.

    Args:
        frame: Observations already carrying `temperature_diff_1h` and
            `humidity_diff_1h` from `add_differences`.

    Returns:
        A new frame. The product is null wherever either difference is.

    Raises:
        ValueError: If either difference column is absent.
    """
    required = ("temperature_diff_1h", "humidity_diff_1h")
    absent = [column for column in required if column not in frame.columns]
    if absent:
        raise ValueError(
            f"add_cross_variable needs {absent}, which add_differences produces; "
            f"run the first differences before the cross-variable features"
        )

    return frame.with_columns(
        (pl.col("temperature_diff_1h").sign() * pl.col("humidity_diff_1h").sign()).alias(
            "delta_t_delta_rh_sign"
        )
    )
