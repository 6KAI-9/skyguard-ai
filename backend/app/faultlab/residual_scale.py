"""`sigma_r` — the station's own unpredictability, which every fault scales by.

§9.1 refuses arbitrary constants: a spike is `k * sigma_r`, not "+8 degrees",
because eight degrees is a gross fault at Srinagar in January and an ordinary
afternoon at Ahmedabad. `sigma_r` is what makes a severity band mean the same
thing at every station.

**The ordering problem, and how it is resolved.** §9.1 defines `sigma_r` as the
MAD-based robust scale of a station's *temporal-model* residuals on clean data.
The temporal model is P3; FaultLab is P2. Rather than invert the phase order or
invent a constant, injection takes `sigma_r` as an argument and never computes
it, and this module supplies a model-free estimate good enough to parameterise
P2's suites. At P3 the LightGBM residuals replace it without an injector
changing. ADR-0015 records the decision and what has to happen at P3.

**Why the second difference.** A temporal model predicts level and local trend;
what it leaves behind is the part it could not predict. First differences of an
hourly weather series are dominated by the diurnal cycle — a real, highly
predictable signal — so `MAD(dx)` would overstate `sigma_r` badly and inflate
every injected fault, making the whole benchmark easier and the numbers a lie.
The second difference annihilates any locally linear component and leaves the
noise. For `x = s + e` with `s` locally linear and `e` iid of scale `sigma`,
`Var(d2x) = 6 * sigma**2`, which is where the `sqrt(6)` divisor comes from.

**Its known bias, stated rather than hidden.** A smooth cycle is not locally
linear, so it is not annihilated entirely. For a sinusoid of amplitude `A`
sampled `n` times per cycle the estimator returns
`MAD_TO_SIGMA * sin(pi/4) * 2A(1 - cos(2*pi/n)) / sqrt(6)` — about 2.9 per cent
of amplitude for a 24-sample daily cycle, against roughly 19 per cent for the
first-difference alternative.

That residual is an **over**-estimate of `sigma_r`, and over-estimating is the
dangerous direction, not the safe one: larger `sigma_r` means larger injected
faults, which are easier to detect, which flatters every metric — the same way
§9.2 says an inflated base rate does. The magnitude is not negligible either.
A 10 degC diurnal swing contributes about 0.29 degC of apparent noise, which is
the same order as a real temperature sensor's actual noise, so `sigma_r` for
temperature may be up to roughly twice its true value here.

The consequence is bounded and known: a P2 fault labelled "mild" is a larger
excursion than `k = 3` against true model residuals would give, so it is
*easier* to catch than its band name implies. P3 must re-derive `sigma_r` from real model
residuals and **re-generate the suites**, not merely re-point a constant.
ADR-0015 carries that as a required P3 action rather than an optional one.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence

__all__ = [
    "MAD_TO_SIGMA",
    "MINIMUM_SAMPLES",
    "mad",
    "residual_scale",
    "robust_sigma",
]

#: `1 / Phi^-1(0.75)`, the constant making MAD a consistent estimator of the
#: standard deviation for normally distributed data. Published, not tuned. The
#: unit tests re-derive it from `NormalDist` so a transcription slip fails.
MAD_TO_SIGMA = 1.482602218505602

#: Below this many usable second differences the estimate is noise about noise.
#: Chosen as a day and a half of hourly observations: long enough to span a full
#: diurnal cycle plus margin, short enough that a station with gaps still
#: qualifies. This is a judgement, not a measurement.
MINIMUM_SAMPLES = 36

#: `sqrt(Var(d2x) / Var(e))` for iid `e`: differencing twice sums four
#: independent terms with coefficients `1, -2, 1`, giving `1 + 4 + 1 = 6`.
_SECOND_DIFFERENCE_INFLATION = 6.0**0.5


def mad(values: Sequence[float]) -> float:
    """Median absolute deviation from the median.

    Raw MAD, without the normal-consistency factor — `robust_sigma` applies
    that. Kept separate so the two are testable independently and neither
    silently absorbs the other's constant.
    """
    if not values:
        raise ValueError("median absolute deviation is undefined for an empty series")
    centre = statistics.median(values)
    return statistics.median([abs(value - centre) for value in values])


def robust_sigma(values: Sequence[float]) -> float:
    """MAD rescaled to be comparable with a standard deviation.

    Robust where the standard deviation is not: this is computed on data that
    may already contain the genuine sensor faults §14.4 exists to find, and one
    real -999 sentinel would dominate a standard deviation entirely.
    """
    return MAD_TO_SIGMA * mad(values)


def residual_scale(
    values: Sequence[float | None],
    *,
    allow_degenerate: bool = True,
) -> float:
    """Estimate `sigma_r` from a series, without a temporal model.

    Args:
        values: The station's observations for one variable, in time order.
            Nulls are skipped rather than read as zero — a null treated as 0.0
            reads as an enormous excursion and would inflate `sigma_r` for the
            whole station.
        allow_degenerate: When ``False``, a series with no variation raises
            instead of answering zero. Scenario building passes ``False``: a
            `sigma_r` of zero makes every injected magnitude `k * sigma_r` zero
            too, which is a suite of faults that change nothing and score
            perfect recall against a detector that does nothing.

    Returns:
        The robust scale of the series' second differences, corrected for the
        inflation differencing introduces.

    Raises:
        ValueError: If too few usable samples remain, or if the scale is
            degenerate and `allow_degenerate` is ``False``.

    Note:
        A null does not merely drop one second difference — it invalidates
        every window spanning it. Windows are formed only from three
        consecutive non-null observations, so a gap costs the windows touching
        it and nothing else.
    """
    second_differences = [
        values[i] - 2.0 * values[i + 1] + values[i + 2]
        for i in range(len(values) - 2)
        if values[i] is not None and values[i + 1] is not None and values[i + 2] is not None
    ]

    if len(second_differences) < MINIMUM_SAMPLES:
        raise ValueError(
            f"need at least {MINIMUM_SAMPLES} usable second differences to estimate "
            f"sigma_r; this series yields {len(second_differences)}"
        )

    scale = robust_sigma(second_differences) / _SECOND_DIFFERENCE_INFLATION

    if not allow_degenerate and scale <= 0.0:
        raise ValueError(
            "sigma_r is degenerate (zero): this series has no variation, so every "
            "magnitude scaled by it would be zero and the injected faults would "
            "change nothing"
        )
    return scale
