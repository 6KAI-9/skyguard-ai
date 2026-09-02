"""Trailing rolling statistics (ROADMAP §10.3).

Six statistics -- mean, std, **median, MAD**, min, max -- over 3, 6, 24 and 168
hours. §10.3 states the preference for the robust pair and its reason in one
sentence: "mean and std are themselves corrupted by the anomaly you're trying to
detect". Both pairs are emitted anyway, because the ablation table (§14.3) is
what decides which earn their place, not a preference stated up front.

Two policies, both of which change what the numbers mean, so both are stated
here rather than left to the reader of a call site:

**The window is trailing and inclusive of `t`** -- it spans `(t - w, t]`. Every
value is therefore computable from data at or before `t`, satisfying §16.2's
leakage invariant. Inclusive rather than strictly prior because Channel A
(§10.5) scores `x_t` against this window, and a robust statistic is barely moved
by the one point being scored; a channel that wants a strictly prior reference
can shift the column by one.

**A partial window is null, not an estimate.** Two separate conditions:

* the window must have *fully elapsed* -- the first `w - 1` rows of a record are
  null, because a 168-hour statistic computed from six hours of record is not a
  168-hour statistic;
* within an elapsed window at least `minimum_samples(w)` values must have been
  *observed* -- a MISSING fault (§9.1) blanks values without removing rows, and
  a MAD taken over the three survivors of a 168-hour window would be a
  denominator with no support under it.

Null means "unknown", which every downstream consumer can see and handle. An
estimate from four points means "known", which none of them can distinguish
from the real thing.
"""

from __future__ import annotations

import math

import numpy as np
import polars as pl

from app.engine.features.temporal import FEATURE_VARIABLES

__all__ = [
    "MINIMUM_WINDOW_COVERAGE",
    "ROLLING_STATISTICS",
    "ROLLING_WINDOWS_HOURS",
    "add_rolling",
    "minimum_samples",
]

#: Window lengths in hours, exactly as §10.3 lists them.
ROLLING_WINDOWS_HOURS: tuple[int, ...] = (3, 6, 24, 168)

#: The six statistics §10.3 names, in the order it names them.
ROLLING_STATISTICS: tuple[str, ...] = ("mean", "std", "median", "mad", "min", "max")

#: The fraction of an elapsed window that must be observed for a statistic to be
#: computed at all. Three quarters: high enough that the statistic still
#: describes the window it is named after, low enough that an ordinary
#: instrument outage does not blank a whole week of features.
MINIMUM_WINDOW_COVERAGE = 0.75


def minimum_samples(window: int) -> int:
    """The observed-value count a window of `window` hours needs.

    Args:
        window: Window length in hours.

    Returns:
        `ceil(MINIMUM_WINDOW_COVERAGE * window)`, floored at two -- one point has
        no dispersion to measure, so a std or a MAD over a single survivor would
        be zero, which reads as "perfectly steady" rather than as "unknown".
    """
    return max(2, math.ceil(MINIMUM_WINDOW_COVERAGE * window))


def _elapsed_only(expr: pl.Expr, window: int) -> pl.Expr:
    """Null the first `window - 1` rows, where the window has not fully elapsed."""
    return pl.when(pl.int_range(0, pl.len()) >= window - 1).then(expr).otherwise(None)


def _rolling_mad(values: np.ndarray, window: int) -> np.ndarray:
    """Exact median absolute deviation over a trailing window.

    `median(|x_i - median(window)|)` for `x_i` in the window -- the true
    two-pass definition, not the cheaper "rolling median of deviations from a
    trailing median" that is often substituted for it. Polars has no rolling
    kernel for a statistic that needs its own first pass, so the windows are
    materialised as a strided view; the widest case (168 hours over four years
    of hourly data) is 47 MB and about a third of a second.

    Args:
        values: The variable as a float array, missing values as `NaN`.
        window: Window length in hours.

    Returns:
        An array of the same length, `NaN` where the statistic is not defined.
    """
    length = values.size
    result = np.full(length, np.nan)
    if length < window:
        return result

    padded = np.concatenate([np.full(window - 1, np.nan), values])
    windows = np.lib.stride_tricks.sliding_window_view(padded, window)

    observed = np.count_nonzero(~np.isnan(windows), axis=1)
    computable = observed >= minimum_samples(window)
    # The window must also have fully elapsed. Without this the head would slip
    # through whenever the coverage floor is below the window length.
    computable[: window - 1] = False
    if not computable.any():
        return result

    # Only fully-computable windows are handed to `nanmedian`, so it never sees
    # an all-NaN slice -- which would be correct but would emit a RuntimeWarning,
    # and `filterwarnings = ["error"]` turns that into a test failure.
    selected = windows[computable]
    medians = np.nanmedian(selected, axis=1)
    result[computable] = np.nanmedian(np.abs(selected - medians[:, None]), axis=1)
    return result


def add_rolling(
    frame: pl.DataFrame,
    *,
    variables: tuple[str, ...] = FEATURE_VARIABLES,
    windows: tuple[int, ...] = ROLLING_WINDOWS_HOURS,
) -> pl.DataFrame:
    """Return `frame` with `{variable}_roll{statistic}_{window}h` columns added.

    Args:
        frame: One station's observations on a validated hourly grid
            (`temporal.require_regular_hourly_grid`). The row order *is* the
            time order; that is what makes a row-count window a time window.
        variables: Columns to summarise.
        windows: Window lengths in hours.

    Returns:
        A new frame. The input is not mutated.
    """
    expressions: list[pl.Expr] = []
    for variable in variables:
        column = pl.col(variable).cast(pl.Float64)
        for window in windows:
            floor = minimum_samples(window)
            for statistic, rolled in (
                ("mean", column.rolling_mean(window, min_samples=floor)),
                ("std", column.rolling_std(window, min_samples=floor)),
                ("median", column.rolling_median(window, min_samples=floor)),
                ("min", column.rolling_min(window, min_samples=floor)),
                ("max", column.rolling_max(window, min_samples=floor)),
            ):
                expressions.append(
                    _elapsed_only(rolled, window).alias(f"{variable}_roll{statistic}_{window}h")
                )

    out = frame.with_columns(expressions)

    mad_columns: list[pl.Series] = []
    for variable in variables:
        values = frame[variable].cast(pl.Float64).to_numpy()
        for window in windows:
            mad_columns.append(
                pl.Series(f"{variable}_rollmad_{window}h", _rolling_mad(values, window))
            )

    return out.with_columns(mad_columns).with_columns(
        pl.col(series.name).fill_nan(None) for series in mad_columns
    )
