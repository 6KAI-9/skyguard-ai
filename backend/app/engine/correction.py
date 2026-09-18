"""§13.1's ensemble and §13.2's confidence gate -- correct, or decline to.

§13's title is "**confidence-gated** correction", and the gate is the point. Three
independent estimators are fused by inverse-MSE weighting, an empirical interval is
attached, and the result is auto-corrected **only** when every one of §13.2's
conditions is affirmatively satisfied. Otherwise it goes to manual review.

**Refusal is the default** (ADR-0042 decision 1). §13.2's own emphasis: "ELSE route
to manual_review queue -- **DO NOT auto-correct**." That covers more than the three
named conditions failing: an estimator that could not be computed, an absent health
reading, an interval that could not be formed -- each routes to review. The usual way
this code fails is that missing inputs quietly become zeros and sail through a
threshold comparison; here the auto-correct branch is reached only by satisfying every
condition, never by failing to notice one.

**Two-sided smoothing is a mode, and the safe one is the default** (decision 2).
§13.1: the local baseline "uses *both* sides when correcting historical data;
forecast-only when streaming". A streaming correction that averaged over the following
hours would have used the future, and every §13.4 number computed from it would be
inflated with nothing downstream revealing it. `Smoothing.FORECAST_ONLY` is therefore
the default and two-sidedness must be asked for.

**Weights come from clean val, never from the row being corrected** (decision 3).
Fitting them here would pick whichever estimator best matches the value already
suspected of being wrong -- a circularity that looks like accuracy.

**Raw is never mutated** (§13.3). This returns a correction *beside* the observation
and does not touch the frame it was given.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import numpy.typing as npt
import polars as pl

__all__ = [
    "ESTIMATORS",
    "MAX_INTERVAL_WIDTH",
    "MAX_SPREAD",
    "MEASURED_VARIABLES",
    "CorrectionResult",
    "Decision",
    "Smoothing",
    "correct",
    "local_baseline",
]

FloatArray = npt.NDArray[np.float64]

MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")
ESTIMATORS: tuple[str, ...] = ("temporal", "local", "multivariate")


class Decision(StrEnum):
    """§13.2's two outcomes. There is no third, and no silent partial correction."""

    AUTO_CORRECT = "AUTO_CORRECT"
    MANUAL_REVIEW = "MANUAL_REVIEW"


class Smoothing(StrEnum):
    """§13.1's two regimes for the local baseline.

    `FORECAST_ONLY` is the default because it is the restrictive one: it can be used
    on a stream without looking forward. `TWO_SIDED` is valid only when correcting
    historical data, and must be requested.
    """

    FORECAST_ONLY = "FORECAST_ONLY"
    TWO_SIDED = "TWO_SIDED"


@dataclass(frozen=True)
class CorrectionResult:
    """Every estimator, the fusion, the interval, and the decision that followed.

    The parts are returned as well as the fusion because §13.3 requires a correction
    to be auditable, and "the ensemble said so" is not an audit trail.
    """

    temporal: pl.Series
    local: pl.Series
    multivariate: pl.Series
    fused: pl.Series
    low: pl.Series
    high: pl.Series
    confidence: pl.Series
    decision: pl.Series
    corrected: pl.Series


#: Window for the local baseline, in samples either side. Half a day, matching the
#: span §10.3's rolling features use.
#: <!-- threshold: half the diurnal period, an input, not a measurement -->
_WINDOW = 12

#: The gate's thresholds, **one per variable**, derived on `val` by §13.4's benchmark under
#: ADR-0043 decision 7, and copied by script from `results.derivation` in
#: `benchmarks/results/20260918T154513Z-correction.json`. The rule: the largest spread whose auto-corrected rows are no
#: worse than the best baseline on those rows; the width is the variable's own interval.
#:
#: Re-derived after ADR-0048 finding 3. The first derivation's spread was set by a sign-blind
#: multivariate estimator; with the fitted regression the derived spread limit tightened on
#: every variable. How much it now holds back on `test` is in the results file, not here.
#: <!-- threshold: derived on val, ADR-0043 decision 7 -->
MAX_SPREAD: Mapping[str, float] = {
    "temperature": 11.639168466389762,
    "pressure": 5.068638419349895,
    "humidity": 59.96303528835945,
}

#: <!-- threshold: derived on val, ADR-0043 decision 7 -->
MAX_INTERVAL_WIDTH: Mapping[str, float] = {
    "temperature": 2.6347299505946706,
    "pressure": 2.4272136589862554,
    "humidity": 15.414276843707075,
}

#: Not derivable from an error budget -- §13.4 supplies oracle health (ADR-0043 decision 7),
#: so this stays an input and remains named debt.
#: <!-- threshold: provisional, pending §13.4's error-budget derivation -->
_MIN_SENSOR_HEALTH = 50.0


def _column(frame: pl.DataFrame, name: str) -> FloatArray:
    return np.asarray(frame[name].cast(pl.Float64).to_numpy(), dtype=np.float64)


def _series(name: str, values: Sequence[float | None]) -> pl.Series:
    return pl.Series(name, list(values), dtype=pl.Float64)


def _validate(
    frame: pl.DataFrame,
    variable: str,
    weights: Mapping[str, float],
    residual_quantiles: tuple[float, float],
) -> None:
    if variable not in MEASURED_VARIABLES:
        raise ValueError(
            f"correction.correct: {variable} is not a measured variable; "
            f"expected one of {list(MEASURED_VARIABLES)}"
        )
    missing = [name for name in MEASURED_VARIABLES if name not in frame.columns]
    if missing:
        raise ValueError(f"correction.correct: frame is missing {missing}")
    for name in ESTIMATORS:
        weight = weights.get(name)
        if weight is None or weight <= 0.0:
            raise ValueError(
                f"correction.correct: inverse-MSE weight for {name} must be positive; got {weight}"
            )
    low, high = residual_quantiles
    if low > high:
        raise ValueError(
            "correction.correct: residual quantiles must be ordered low to high; "
            f"got {residual_quantiles}"
        )


def local_baseline(values: FloatArray, smoothing: Smoothing) -> list[float | None]:
    """§13.1's robust local baseline: a rolling median over the surrounding window.

    Median rather than mean for §10.3's stated reason -- the statistic must not be
    dragged by the very excursion being corrected. The window reaches forward only
    under `TWO_SIDED`, which is what makes that mode historical-only.
    """
    out: list[float | None] = []
    for index in range(values.size):
        start = max(0, index - _WINDOW)
        stop = index + _WINDOW + 1 if smoothing is Smoothing.TWO_SIDED else index
        window = values[start:stop]
        usable = window[np.isfinite(window)]
        out.append(float(np.median(usable)) if usable.size else None)
    return out


def correct(
    frame: pl.DataFrame,
    *,
    variable: str,
    temporal: pl.Series,
    multivariate: pl.Series,
    weights: Mapping[str, float],
    residual_quantiles: tuple[float, float],
    health: Mapping[str, float],
    smoothing: Smoothing = Smoothing.FORECAST_ONLY,
    max_spread: float | None = None,
    max_interval_width: float | None = None,
) -> CorrectionResult:
    """§13.1's ensemble and §13.2's gate, per row.

    `temporal` is Channel C's forecast and `multivariate` is §13.1's regression
    estimate (`engine.multivariate`), both supplied by the caller because each needs
    a fitted per-station model (ADR-0048 finding 3). `weights` are inverse-MSE weights measured on clean
    `val`; `residual_quantiles` is the fused estimator's empirical interval from the
    same place. Neither is fitted here (ADR-0042 decision 3).

    `max_spread` and `max_interval_width` default to the shipped per-variable values.
    They are accepted so §13.4 can apply thresholds derived on `val` to `test` through
    this gate rather than a copy of it.
    """
    _validate(frame, variable, weights, residual_quantiles)

    values = _column(frame, variable)
    forecast = [
        None if value is None else float(value) for value in temporal.cast(pl.Float64).to_list()
    ]
    local = local_baseline(values, smoothing)
    regression = [
        None if value is None else float(value) for value in multivariate.cast(pl.Float64).to_list()
    ]

    companions = [name for name in MEASURED_VARIABLES if name != variable]
    companions_sound = all(
        health.get(name) is not None and float(health[name]) >= _MIN_SENSOR_HEALTH
        for name in companions
    )
    spread_limit = MAX_SPREAD[variable] if max_spread is None else max_spread
    width_limit = MAX_INTERVAL_WIDTH[variable] if max_interval_width is None else max_interval_width
    quantile_low, quantile_high = residual_quantiles
    interval_width = quantile_high - quantile_low

    fused: list[float | None] = []
    low: list[float | None] = []
    high: list[float | None] = []
    confidence: list[float | None] = []
    decision: list[str] = []
    corrected: list[float | None] = []

    for index in range(frame.height):
        parts = {
            "temporal": forecast[index],
            "local": local[index],
            "multivariate": regression[index],
        }
        present = {name: value for name, value in parts.items() if value is not None}

        # Every estimator must have spoken. A partial ensemble is not a quorum, and
        # filling the gap with a zero is how a missing input becomes a confident
        # correction (ADR-0042 decision 1).
        if len(present) < len(ESTIMATORS):
            fused.append(None)
            low.append(None)
            high.append(None)
            confidence.append(None)
            decision.append(Decision.MANUAL_REVIEW)
            corrected.append(None)
            continue

        total_weight = sum(weights[name] for name in present)
        estimate = sum(weights[name] * value for name, value in present.items()) / total_weight
        spread = float(max(present.values()) - min(present.values()))

        agreement = 1.0 / (1.0 + spread)
        sharpness = 1.0 / (1.0 + max(interval_width, 0.0))
        score = float(agreement * sharpness * (1.0 if companions_sound else 0.0))

        auto = spread <= spread_limit and interval_width <= width_limit and companions_sound
        fused.append(estimate)
        low.append(estimate + quantile_low)
        high.append(estimate + quantile_high)
        confidence.append(score)
        decision.append(Decision.AUTO_CORRECT if auto else Decision.MANUAL_REVIEW)
        corrected.append(estimate if auto else None)

    return CorrectionResult(
        temporal=_series("temporal", forecast),
        local=_series("local", local),
        multivariate=_series("multivariate", regression),
        fused=_series("fused", fused),
        low=_series("prediction_interval_low", low),
        high=_series("prediction_interval_high", high),
        confidence=_series("correction_confidence", confidence),
        decision=pl.Series("decision", decision, dtype=pl.String),
        corrected=_series("corrected_value", corrected),
    )
