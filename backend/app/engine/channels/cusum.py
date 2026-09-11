"""CUSUM on whitened climatology residuals -- Channel E's step-change view (§10.5).

Kept apart from `persistence.py` because it is the one view in Channel E that
needs a fitted model of its own input, and because the channel module crossed
the 400-line cap when that model arrived (ADR-0029). The design, the defect it
replaced, and its stated price are in `whitened_cusum`'s docstring and ADR-0029.
"""

from __future__ import annotations

import math

import numpy as np
import polars as pl

__all__ = [
    "CUSUM_DECISION_INTERVAL",
    "CUSUM_SLACK",
    "fit_whitening",
    "whitened_cusum",
]

#: CUSUM's two published constants (Page, 1954; standard SPC practice).
#:
#: The slack `k` is set to half the shift the chart is tuned to detect, and the
#: chart is tuned to a one-sigma shift, so `k = 0.5`. The decision interval
#: `h = 5` is the classic companion choice. Both are conventions with a
#: literature behind them, not values fitted to this dataset -- §1.1 forbids the
#: latter. They are stated for an in-control input of mean zero, unit variance
#: and **no autocorrelation**, which is why the chart runs on whitened residuals
#: (`whitened_cusum`) rather than on the raw value.
#:
#: `h` is used here as the *floor* under the fitted scale rather than as a hard
#: alarm threshold: this channel emits graded evidence, and the operating point
#: is chosen on `val` by the benchmark runner (ADR-0018 §1).
CUSUM_SLACK = 0.5
CUSUM_DECISION_INTERVAL = 5.0


def fit_whitening(z: pl.Series) -> tuple[float, float, float]:
    """The clean z's mean, AR(1) coefficient and innovation standard deviation.

    The coefficient is the least-squares slope of `z_t - mean` on `z_{t-1} - mean`
    over consecutive observed pairs, and the innovation spread is the standard
    deviation of what that slope leaves. Standard deviation rather than MAD,
    deliberately: CUSUM's published constants are stated in units of a standard
    deviation, and the clean record is the one frame guaranteed to contain no
    faults, so it is the right place to accept a non-robust estimator.

    Returns `(mean, 0.0, 0.0)` -- a silent chart -- when there are too few pairs to
    estimate a spread, or when the lagged values never varied.
    """
    values = np.asarray(z.cast(pl.Float64).to_numpy(), dtype=np.float64)
    observed = values[np.isfinite(values)]
    if observed.size == 0:
        return 0.0, 0.0, 0.0
    mean = float(observed.mean())

    previous, current = values[:-1], values[1:]
    paired = np.isfinite(previous) & np.isfinite(current)
    lagged = previous[paired] - mean
    following = current[paired] - mean
    denominator = float(np.dot(lagged, lagged))
    if lagged.size < 2 or denominator <= 0.0:
        return mean, 0.0, 0.0

    ar = float(np.dot(lagged, following)) / denominator
    innovations = following - ar * lagged
    sigma = float(np.std(innovations, ddof=1))
    return mean, ar, sigma if math.isfinite(sigma) else 0.0


def whitened_cusum(z: pl.Series, *, mean: float, ar: float, sigma: float) -> pl.Series:
    """The two-sided tabular CUSUM of whitened climatology residuals, `max(S+, S-)`.

    What this sees that a threshold does not: a **step that never comes back**.
    The deviations share a sign and the running sum grows, where a single spike
    is bled away by the slack subtracted at every step -- which is why this view
    sits beside Channel A's rather than duplicating it.

    **Why the input is `u_t = ((z_t - mean) - ar·(z_{t-1} - mean)) / sigma`, and
    not the raw value.** CUSUM's `k` and `h` are stated for an in-control input of
    mean zero, unit variance and no autocorrelation. The raw value has none of
    those: standardised against the whole clean record it tracks the season, and
    months on one side of a four-year mean accumulated into the hundreds on clean
    data (ADR-0029). The station's climatology z removes the season and the
    diurnal cycle, but weather anomalies persist for days, so z is strongly
    autocorrelated and still accumulated without bound. Whitening it as an AR(1)
    process -- the standard residual control chart for autocorrelated data --
    gives the input the chart's constants assume. **The price, stated:** a
    sustained step of `d` in z shifts the whitened residual only by
    `(1 - ar)·d / sigma`, so on a persistent station the chart sees the *onset* of
    a large step far more readily than a small offset's persistence.

    A row whose z, or whose predecessor's z, is missing cannot be whitened. It
    neither updates the statistic nor resets it -- a shift is still in progress
    while the sensor is silent -- and the carried value is emitted.

    `sigma <= 0` makes the view silent: a clean z that never varied supplies no
    scale against which a shift could be called large.
    """
    length = z.len()
    if not math.isfinite(sigma) or sigma <= 0.0:
        return pl.Series("cusum", [None] * length, dtype=pl.Float64)

    values = np.asarray(z.cast(pl.Float64).to_numpy(), dtype=np.float64)
    statistic = np.zeros(length, dtype=np.float64)

    positive = 0.0
    negative = 0.0
    for index in range(1, length):
        innovation = ((values[index] - mean) - ar * (values[index - 1] - mean)) / sigma
        if math.isfinite(innovation):
            positive = max(0.0, positive + innovation - CUSUM_SLACK)
            negative = max(0.0, negative - innovation - CUSUM_SLACK)
        statistic[index] = max(positive, negative)

    return pl.Series("cusum", statistic, dtype=pl.Float64)


# ---------------------------------------------------------------------------
# fitting helpers
