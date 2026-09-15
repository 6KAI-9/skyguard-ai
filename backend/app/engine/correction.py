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
#: `benchmarks/results/20260915T194502Z-correction.json`. The rule: the largest spread whose auto-corrected rows are no
#: worse than the best baseline on those rows; the width is the variable's own interval.
#:
#: **The spread limit does little work, and that is a measured finding, not a slip.** Spread
#: is max minus min over the three estimators, so the weakest -- the multivariate one, which
#: the inverse-MSE weights all but silence -- sets it. It says little about whether the
#: fused value is right, and the budget is met at a spread that admits almost every row the
#: ensemble answers on `test` (ADR-0044).
#: <!-- threshold: derived on val, ADR-0043 decision 7 -->
MAX_SPREAD: Mapping[str, float] = {
    "temperature": 32.83339931148132,
    "pressure": 10.180681818181483,
    "humidity": 72.34070746747044,
}

#: <!-- threshold: derived on val, ADR-0043 decision 7 -->
MAX_INTERVAL_WIDTH: Mapping[str, float] = {
    "temperature": 2.845071473817138,
    "pressure": 2.219635395905237,
    "humidity": 17.038972397030467,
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


def _multivariate(
    frame: pl.DataFrame, variable: str, values: FloatArray, smoothing: Smoothing
) -> list[float | None]:
    """§13.1's third estimator: reconstruct the suspect variable from the others.

    "Powerful precisely because a single-sensor fault leaves the others intact." The
    suspect variable's own recent level sets the offset and the companions' movement
    since then supplies the change, so a fault in the suspect cannot feed itself.
    """
    companions = [name for name in MEASURED_VARIABLES if name != variable]
    companion_values = {name: _column(frame, name) for name in companions}
    anchor = local_baseline(values, smoothing)

    out: list[float | None] = []
    for index in range(values.size):
        base = anchor[index]
        if base is None:
            out.append(None)
            continue

        # The companions' movement is measured in *their* typical variation and
        # applied in the suspect's own -- "the others moved a tenth of their usual
        # swing, so expect this one to move a tenth of its usual swing". Adding a
        # dimensionless shift straight onto a value in degrees is a unit error, and
        # it displaced a calm record by more than a degree before a test caught it.
        own = values[max(0, index - _WINDOW) : index]
        own_usable = own[np.isfinite(own)]
        if own_usable.size == 0:
            out.append(None)
            continue
        own_reference = float(np.median(own_usable))
        own_spread = float(np.median(np.abs(own_usable - own_reference)))

        shifts: list[float] = []
        for name in companions:
            column = companion_values[name]
            history = column[max(0, index - _WINDOW) : index]
            usable = history[np.isfinite(history)]
            current = column[index]
            if usable.size == 0 or not np.isfinite(current):
                continue
            reference = float(np.median(usable))
            spread = float(np.median(np.abs(usable - reference)))
            shifts.append(0.0 if spread <= 0.0 else (float(current) - reference) / spread)

        if not shifts:
            out.append(None)
            continue
        out.append(base + float(np.mean(shifts)) * own_spread)
    return out


def correct(
    frame: pl.DataFrame,
    *,
    variable: str,
    temporal: pl.Series,
    weights: Mapping[str, float],
    residual_quantiles: tuple[float, float],
    health: Mapping[str, float],
    smoothing: Smoothing = Smoothing.FORECAST_ONLY,
    max_spread: float | None = None,
    max_interval_width: float | None = None,
) -> CorrectionResult:
    """§13.1's ensemble and §13.2's gate, per row.

    `temporal` is Channel C's forecast, supplied by the caller because it needs a
    fitted per-station model. `weights` are inverse-MSE weights measured on clean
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
    multivariate = _multivariate(frame, variable, values, smoothing)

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
            "multivariate": multivariate[index],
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
        multivariate=_series("multivariate", multivariate),
        fused=_series("fused", fused),
        low=_series("prediction_interval_low", low),
        high=_series("prediction_interval_high", high),
        confidence=_series("correction_confidence", confidence),
        decision=pl.Series("decision", decision, dtype=pl.String),
        corrected=_series("corrected_value", corrected),
    )
