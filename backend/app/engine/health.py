"""§12.3 -- per-variable sensor health, drift, and an outlook that is not a date.

    health = 100 - w1*anomaly - w2*drift - w3*missing - w4*instability

Each penalty is an EWMA over a rolling window, bounded, so health **moves smoothly
and recovers**; the total is clamped to `[0, 100]`. Per **variable**, not per
station -- §12.3's own emphasis, because "a station can have a healthy barometer
and a dying hygrometer", and averaging those produces the least actionable number
the system could emit (ADR-0041 decision 1).

**Theil-Sen, not OLS**, because §12.3 wants an interval: "robust to the outliers
that are, by definition, everywhere in this data, and it yields a confidence
interval for free". The interval is load-bearing rather than decorative -- TM-06
requires the slope's CI to exclude zero before a drift counts as real, and an
estimator without one could not express that at all. Sen's distribution-free
interval is computed here in numpy; scipy is not a dependency of this project and
is not being added for one estimator (decision 2).

**There is no failure date, and the type makes it impossible.** §12.3: "report
*time to threshold under a linear-continuation assumption, with a confidence
interval*, and label it as exactly that. **Never output a predicted failure
date.** You have no failure-history data to validate one, and a MoES judge will
ask what it was validated against." `DegradationOutlook` therefore has no date
field and no way to construct one, and `hours_to_threshold` is `None` whenever the
slope's interval spans zero -- there is no trend to extrapolate, and extrapolating
one anyway is the overclaim the rule exists to stop.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt

# ADR-0057 moved this enum into the contract module. It used to be declared
# here and kept out of `schemas.common` by ADR-0041 decision 5, so that a
# contract change could not arrive as a side effect of an engine item. The
# change was then made on purpose instead: §12.3's three levels are what
# `VariableHealth.degradation_risk` now carries. Re-exported below so every
# existing `from app.engine.health import DegradationRisk` keeps working.
from app.schemas.common import DegradationRisk

__all__ = [
    "MAX_HEALTH",
    "WEIGHTS",
    "DegradationOutlook",
    "DegradationRisk",
    "HealthReport",
    "SlopeEstimate",
    "assess",
    "ewma_penalty",
    "theil_sen",
]

FloatArray = npt.NDArray[np.float64]

#: §12.3's scale. Health is a product-level index in `[0, 100]`, never a
#: scientific standard (§20.1, §12.4).
MAX_HEALTH = 100.0

#: §12.3's four weights. They sum to the full scale, so a sensor that is maximally
#: bad on every term reaches exactly zero rather than an arbitrary floor.
#: <!-- threshold: ROADMAP §12.3's own decomposition, an input, not a measurement -->
WEIGHTS: dict[str, float] = {
    "anomaly": 40.0,
    "drift": 25.0,
    "missing": 20.0,
    "instability": 15.0,
}

#: EWMA half-life in samples. One day of hourly data, so a sensor that misbehaved
#: yesterday still shows it and one that misbehaved last month has recovered.
#: <!-- threshold: the diurnal period of the data, a property of it -->
_HALF_LIFE = 24.0

#: Two-sided level for Sen's interval. The conventional 95%, chosen before any
#: health number existed.
#: <!-- threshold: conventional significance level, an input, not a measurement -->
_Z = 1.96

#: The residual magnitude a sensor is treated as failed at, in the units of the
#: residuals handed in. The outlook reports time to reach it.
#: <!-- threshold: a product choice for the outlook, not a measurement -->
_FAILURE_THRESHOLD = 5.0

#: How many times the median step an increment must reach to count as fully
#: unstable. The penalty measures the **excess** over the typical step, not the
#: step itself: a perfectly regular series has steps equal to its own median and
#: must therefore score zero, or every healthy sensor pays a standing charge for
#: the crime of changing at all. (The first draft did exactly that, and a clean
#: sensor came out below full health -- the same mistake the NOISE rule in
#: `root_cause.py` made, measuring a level where the spec means an excess.)
#: <!-- threshold: a volatility cut point, an input, not a measurement -->
_INSTABILITY_SCALE = 10.0


@dataclass(frozen=True)
class SlopeEstimate:
    """A Theil-Sen slope with Sen's distribution-free interval.

    `significant` is the whole point: `True` only when the interval excludes zero,
    which is what TM-06 requires before a drift is called real.
    """

    slope: float | None
    low: float
    high: float
    significant: bool


@dataclass(frozen=True)
class DegradationOutlook:
    """Time to threshold under linear continuation -- and nothing date-shaped.

    `basis` states the assumption in words, so the number cannot travel without
    it. There is no date field here, by construction rather than by convention.
    """

    hours_to_threshold: float | None
    low: float | None
    high: float | None
    basis: str


@dataclass(frozen=True)
class HealthReport:
    """One variable's health, with every penalty that produced it."""

    health: float
    penalties: dict[str, float]
    drift: SlopeEstimate
    risk: DegradationRisk
    outlook: DegradationOutlook


def ewma_penalty(values: Sequence[float]) -> float:
    """An exponentially weighted mean of a bounded per-sample penalty.

    Recency-weighted so health **recovers**: a run of bad samples followed by a
    long clean stretch decays toward zero, which a cumulative count could never do
    (ADR-0041 decision 3). Clamped to `[0, 1]` so no single term can drive health
    negative on its own.
    """
    if len(values) == 0:
        return 0.0

    decay = 0.5 ** (1.0 / _HALF_LIFE)
    weight = 0.0
    total = 0.0
    for value in values:
        total = decay * total + float(value)
        weight = decay * weight + 1.0
    return float(min(max(total / weight, 0.0), 1.0))


def theil_sen(values: Sequence[float]) -> SlopeEstimate:
    """Median of pairwise slopes, with Sen's order-statistic interval.

    Robust by construction: a handful of gross outliers move a median of pairwise
    slopes hardly at all, while they drag an OLS fit directly. §12.3 names this
    estimator for that reason and for the interval it yields.
    """
    series = np.asarray(list(values), dtype=np.float64)
    usable = np.isfinite(series)
    count = int(usable.sum())
    if count < 3:
        return SlopeEstimate(slope=None, low=0.0, high=0.0, significant=False)

    positions = np.flatnonzero(usable).astype(np.float64)
    observations = series[usable]

    left, right = np.triu_indices(count, k=1)
    run = positions[right] - positions[left]
    rise = observations[right] - observations[left]
    slopes = np.sort(rise[run > 0] / run[run > 0])
    if slopes.size == 0:
        return SlopeEstimate(slope=None, low=0.0, high=0.0, significant=False)

    slope = float(np.median(slopes))

    # Sen's interval: a rank offset either side of the median pairwise slope, from
    # the normal approximation to Kendall's tau variance.
    variance = count * (count - 1) * (2 * count + 5) / 18.0
    offset = _Z * math.sqrt(variance)
    lower_rank = int(max(math.floor((slopes.size - offset) / 2.0), 0))
    upper_rank = int(min(math.ceil((slopes.size + offset) / 2.0), slopes.size - 1))

    low = float(slopes[lower_rank])
    high = float(slopes[upper_rank])
    return SlopeEstimate(slope=slope, low=low, high=high, significant=low > 0.0 or high < 0.0)


def _instability(residuals: FloatArray) -> list[float]:
    """Per-sample volatility: how far each step moves against the series' own scale."""
    finite = residuals[np.isfinite(residuals)]
    if finite.size < 2:
        return []
    steps = np.abs(np.diff(finite))
    scale = float(np.median(steps))
    if scale <= 0.0:
        return [0.0] * int(steps.size)
    excess = (steps / scale) - 1.0
    return [float(min(max(value, 0.0) / (_INSTABILITY_SCALE - 1.0), 1.0)) for value in excess]


def _outlook(drift: SlopeEstimate, current: float) -> DegradationOutlook:
    basis = "linear continuation of the Theil-Sen drift, with a 95% interval"
    if drift.slope is None or not drift.significant or drift.slope == 0.0:
        return DegradationOutlook(None, None, None, basis)

    if abs(current) >= _FAILURE_THRESHOLD:
        return DegradationOutlook(0.0, 0.0, 0.0, basis)

    # Toward the threshold on the side the drift is heading: a residual at +3
    # drifting downward crosses zero and meets -5, not +5 (ADR-0048 finding 1).
    remaining = _FAILURE_THRESHOLD - math.copysign(1.0, drift.slope) * current

    def hours(rate: float) -> float | None:
        return remaining / rate if rate > 0.0 else None

    point = hours(abs(drift.slope))
    if point is None:
        return DegradationOutlook(None, None, None, basis)

    fastest = hours(max(abs(drift.low), abs(drift.high)))
    slowest = hours(min(abs(drift.low), abs(drift.high)))
    return DegradationOutlook(
        hours_to_threshold=point,
        low=fastest if fastest is not None else point,
        high=slowest if slowest is not None else point,
        basis=basis,
    )


def _risk(drift: SlopeEstimate, health: float, anomaly: float) -> DegradationRisk:
    """§12.3: drift slope **and its CI**, anomaly trend, health trajectory.

    A slope whose interval spans zero cannot raise risk however large its point
    estimate -- the same discipline the outlook applies, one level up.
    """
    if drift.significant and health < 60.0:
        return DegradationRisk.HIGH
    if drift.significant or anomaly > 0.5 or health < 50.0:
        return DegradationRisk.MEDIUM
    return DegradationRisk.LOW


def assess(
    *,
    residuals: Sequence[float],
    anomalies: Sequence[bool],
    present: Sequence[bool],
) -> HealthReport:
    """§12.3's index for one variable, with the penalties that produced it."""
    if not (len(residuals) == len(anomalies) == len(present)):
        raise ValueError(
            "health.assess: residuals, anomalies and present must be the same length; "
            f"got {len(residuals)}, {len(anomalies)} and {len(present)}"
        )

    series = np.asarray(list(residuals), dtype=np.float64)
    drift = theil_sen(residuals)

    penalties = {
        "anomaly": ewma_penalty([1.0 if flag else 0.0 for flag in anomalies]),
        "drift": 1.0 if drift.significant else 0.0,
        "missing": ewma_penalty([0.0 if flag else 1.0 for flag in present]),
        "instability": ewma_penalty(_instability(series)),
    }

    deduction = sum(WEIGHTS[name] * value for name, value in penalties.items())
    health = float(min(max(MAX_HEALTH - deduction, 0.0), MAX_HEALTH))

    finite = series[np.isfinite(series)]
    current = float(finite[-1]) if finite.size else 0.0
    return HealthReport(
        health=health,
        penalties=penalties,
        drift=drift,
        risk=_risk(drift, health, penalties["anomaly"]),
        outlook=_outlook(drift, current),
    )
