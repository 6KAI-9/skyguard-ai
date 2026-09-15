"""§13.4's correction benchmark -- the baselines, the mask, and how a hole is scored.

§13.4: "Beating MICE and KNN by measurement is a far stronger claim than using them."
That claim is only worth making against baselines given their fair chance, so the
protocol is **ADR-0043**, fixed before the first number existed, and this module is
where its decisions become code rather than intentions.

**Everyone gets the same hole** (decision 2). `mask_labels` blanks every labelled cell,
and every method -- the ensemble included -- is asked to fill it from the same
surrounding record. KNN and MICE are imputers; letting the ensemble see the faulted
reading they are denied would compare two different questions.

**Abstaining is not winning** (decision 4). A method can return nothing for a row, and
one scored only on the rows it chose to answer can win by declining the hard ones.
`score_cell` reports each method's answer rate, and the ranking uses only rows every
method answered.

**The gate is derived, not eyeballed** (decision 7). §13.2: thresholds are "chosen on
val by fixing an acceptable correction error budget". `derive_spread_threshold` is that
rule executed by code: the largest spread whose auto-corrected rows are no worse than
the best baseline on those same rows.
"""

from __future__ import annotations

import datetime as dt
import logging
import warnings
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import polars as pl
from sklearn.exceptions import ConvergenceWarning
from sklearn.experimental import enable_iterative_imputer  # noqa: F401  (registers the class)
from sklearn.impute import IterativeImputer, KNNImputer

from app.engine.correction import MEASURED_VARIABLES, Smoothing, local_baseline
from app.engine.features.cyclic import add_cyclic_time
from app.eval.harness import BENCHMARK_SEED

__all__ = [
    "CellScore",
    "MethodScore",
    "carry_forward",
    "clean_probe_rows",
    "derive_spread_threshold",
    "interpolate",
    "interval_coverage",
    "inverse_mse_weights",
    "knn_impute",
    "mask_labels",
    "mice_impute",
    "residual_quantiles",
    "rolling_median",
    "score_cell",
]

logger = logging.getLogger(__name__)

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]
IntArray = npt.NDArray[np.int64]

#: The imputers' clock features: hour of day and day of year, as sine and cosine.
_CYCLIC_COLUMNS: tuple[str, ...] = ("hour_sin", "hour_cos", "doy_sin", "doy_cos")

#: A clean probe is kept this far from any label either side -- the reach of the
#: longest lag Channel C reads, which also covers the ±12 h local window.
#: <!-- threshold: max(LAG_HOURS), an input, not a measurement -->
PROBE_REACH_HOURS = 24

#: One clean row in this many is masked to measure the estimators on `val`. Larger
#: than twice the reach, so no probe sits in another's lags or local window.
#: <!-- threshold: 2 * PROBE_REACH_HOURS + 1, an input, not a measurement -->
PROBE_STRIDE = 49

#: The fewest auto-corrected rows a threshold may rest on. An input, not a
#: measurement: it stops a single lucky row from setting the gate (ADR-0043 decision 7).
#: <!-- threshold: registered input, ADR-0043 decision 7 -->
MIN_GATE_ROWS = 30

#: The prediction interval's nominal coverage (§13.4's "90% PI").
#: <!-- threshold: nominal level named by ROADMAP §13.4 -->
INTERVAL_LEVEL = 0.90


# -- the mask ------------------------------------------------------------------


def mask_labels(
    frame: pl.DataFrame, labels: pl.DataFrame
) -> tuple[pl.DataFrame, dict[str, BoolArray]]:
    """Blank every labelled cell; return the masked frame and which cells were blanked.

    `t_end` is inclusive, as everywhere FaultLab labels are read (`eval/metrics.py`). A
    label with no `variable` -- a communication outage -- masks all three. The input
    frame is not modified.
    """
    times = frame["time"]
    cells = {variable: np.zeros(frame.height, dtype=np.bool_) for variable in MEASURED_VARIABLES}
    for row in labels.iter_rows(named=True):
        window = ((times >= row["t_start"]) & (times <= row["t_end"])).to_numpy()
        targets = MEASURED_VARIABLES if row["variable"] is None else (row["variable"],)
        for variable in targets:
            cells[variable] |= window

    masked = frame.with_columns(
        pl.when(pl.Series(cells[variable])).then(None).otherwise(pl.col(variable)).alias(variable)
        for variable in MEASURED_VARIABLES
    )
    return masked, cells


def clean_probe_rows(
    times: pl.Series,
    labels: pl.DataFrame,
    *,
    stride: int = PROBE_STRIDE,
    reach_hours: int = PROBE_REACH_HOURS,
) -> IntArray:
    """Every `stride`-th row that lies more than `reach_hours` from any label.

    These are the rows masked on `val` to measure the estimators' weights and the
    interval (ADR-0043 decision 7) -- clean, so the truth is the observation, and far
    enough from a fault that no estimator reads a faulted neighbour.
    """
    candidates = np.arange(0, times.len(), stride, dtype=np.int64)
    blocked = np.zeros(times.len(), dtype=np.bool_)
    reach = dt.timedelta(hours=reach_hours)
    for row in labels.iter_rows(named=True):
        blocked |= ((times >= row["t_start"] - reach) & (times <= row["t_end"] + reach)).to_numpy()
    return candidates[~blocked[candidates]]


# -- the simple baselines ------------------------------------------------------


def carry_forward(frame: pl.DataFrame, variable: str) -> pl.Series:
    """The last observed value; nothing before the first one."""
    return frame[variable].cast(pl.Float64).forward_fill().rename(variable)


def interpolate(frame: pl.DataFrame, variable: str) -> pl.Series:
    """Linear in time between the nearest observed values either side; no extrapolation."""
    return frame.select(pl.col(variable).cast(pl.Float64).interpolate_by("time")).to_series()


def rolling_median(frame: pl.DataFrame, variable: str) -> pl.Series:
    """The median of observed values within ±12 h -- the ensemble's own `local` estimator.

    Reused rather than reimplemented, so this row measures exactly what the ensemble's
    other two estimators add and cannot drift from it.
    """
    values = frame[variable].cast(pl.Float64).fill_null(np.nan).to_numpy()
    return pl.Series(variable, local_baseline(values, Smoothing.TWO_SIDED), dtype=pl.Float64)


# -- the imputers --------------------------------------------------------------


def _standardised_design(frame: pl.DataFrame) -> tuple[FloatArray, FloatArray, FloatArray]:
    """The imputers' matrix, each column standardised on its observed values.

    `KNNImputer`'s distance is unscaled, so on raw columns each feature's say is set by
    the units it happens to be recorded in: the clock columns, spanning ±1, would be all
    but ignored, and the same weather in pascals would choose different neighbours than
    in hectopascals. Standardising gives every column equal standing -- the neutral
    choice, not a tuned one (ADR-0043 decision 2 and its correction).
    """
    clock = add_cyclic_time(frame.select("time"))
    columns = [
        *(
            frame[variable].cast(pl.Float64).fill_null(np.nan).to_numpy()
            for variable in MEASURED_VARIABLES
        ),
        *(clock[name].cast(pl.Float64).to_numpy() for name in _CYCLIC_COLUMNS),
    ]
    matrix = np.column_stack(columns).astype(np.float64)

    observed = np.isfinite(matrix)
    for index, variable in enumerate(MEASURED_VARIABLES):
        if not bool(observed[:, index].any()):
            raise ValueError(
                f"imputation: {variable} has no observed value in this frame; there is "
                "nothing to impute it from"
            )
    centre = np.array([float(np.mean(col[np.isfinite(col)])) for col in matrix.T])
    scale = np.array([float(np.std(col[np.isfinite(col)])) for col in matrix.T])
    scale[scale <= 0.0] = 1.0
    return (matrix - centre) / scale, centre, scale


def _restore(
    frame: pl.DataFrame, imputed: FloatArray, centre: FloatArray, scale: FloatArray
) -> dict[str, pl.Series]:
    """Undo the standardisation; observed cells come back exactly as they were."""
    out: dict[str, pl.Series] = {}
    for index, variable in enumerate(MEASURED_VARIABLES):
        original = frame[variable].cast(pl.Float64).fill_null(np.nan).to_numpy()
        restored = imputed[:, index] * scale[index] + centre[index]
        values = np.where(np.isfinite(original), original, restored)
        out[variable] = pl.Series(variable, values, dtype=pl.Float64)
    return out


def knn_impute(frame: pl.DataFrame) -> dict[str, pl.Series]:
    """`sklearn`'s `KNNImputer` at its defaults, on one station's masked record."""
    design, centre, scale = _standardised_design(frame)
    imputed = np.asarray(KNNImputer().fit_transform(design), dtype=np.float64)
    return _restore(frame, imputed, centre, scale)


def mice_impute(frame: pl.DataFrame) -> dict[str, pl.Series]:
    """`sklearn`'s `IterativeImputer` at its defaults, seeded, on one station's record.

    Its default iteration cap is part of the method as §13.4 names it, so stopping
    there is not an error. It is logged rather than raised, because a baseline that
    crashes the benchmark cannot be beaten.
    """
    design, centre, scale = _standardised_design(frame)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ConvergenceWarning)
        imputed = np.asarray(
            IterativeImputer(random_state=BENCHMARK_SEED).fit_transform(design),
            dtype=np.float64,
        )
    unconverged = [w for w in caught if issubclass(w.category, ConvergenceWarning)]
    if unconverged:
        logger.info("MICE stopped at its default iteration cap before converging")
    for other in caught:
        if not issubclass(other.category, ConvergenceWarning):
            warnings.warn_explicit(other.message, other.category, other.filename, other.lineno)
    return _restore(frame, imputed, centre, scale)


# -- scoring -------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class MethodScore:
    """One method in one cell. `None` means there was nothing to measure, never zero."""

    answered: int
    answer_rate: float | None
    mae: float | None
    rmse: float | None
    common_mae: float | None
    common_rmse: float | None


@dataclass(frozen=True, slots=True)
class CellScore:
    """One fault type and severity band: its rows, its common rows, and every method."""

    rows: int
    common_rows: int
    methods: dict[str, MethodScore]


def _errors(
    truth: FloatArray, estimate: FloatArray, selected: BoolArray
) -> tuple[float | None, float | None]:
    if not bool(selected.any()):
        return None, None
    difference = estimate[selected] - truth[selected]
    return float(np.mean(np.abs(difference))), float(np.sqrt(np.mean(difference**2)))


def score_cell(truth: FloatArray, estimates: Mapping[str, FloatArray]) -> CellScore:
    """MAE and RMSE per method, over its own answers and over the common rows.

    Rows with no truth -- a real gap in the source record -- are not scored. A method
    that answered nothing has no error, which is not the same as no error.
    """
    scored = np.isfinite(truth)
    common = scored.copy()
    for estimate in estimates.values():
        common &= np.isfinite(estimate)

    rows = int(scored.sum())
    methods: dict[str, MethodScore] = {}
    for name, estimate in estimates.items():
        answered = scored & np.isfinite(estimate)
        mae, rmse = _errors(truth, estimate, answered)
        common_mae, common_rmse = _errors(truth, estimate, common)
        methods[name] = MethodScore(
            answered=int(answered.sum()),
            answer_rate=None if rows == 0 else float(answered.sum()) / rows,
            mae=mae,
            rmse=rmse,
            common_mae=common_mae,
            common_rmse=common_rmse,
        )
    return CellScore(rows=rows, common_rows=int(common.sum()), methods=methods)


def interval_coverage(truth: FloatArray, low: FloatArray, high: FloatArray) -> float | None:
    """The fraction of rows with an interval whose truth lies inside it."""
    valid = np.isfinite(truth) & np.isfinite(low) & np.isfinite(high)
    if not bool(valid.any()):
        return None
    inside = (low[valid] <= truth[valid]) & (truth[valid] <= high[valid])
    return float(np.mean(inside))


# -- the val derivation --------------------------------------------------------


def inverse_mse_weights(errors: Mapping[str, FloatArray]) -> dict[str, float]:
    """§13.1's weights, `1 / MSE` per estimator, from errors measured on clean `val`."""
    weights: dict[str, float] = {}
    for name, error in errors.items():
        finite = error[np.isfinite(error)]
        mse = float(np.mean(finite**2)) if finite.size else 0.0
        if mse <= 0.0:
            raise ValueError(
                f"imputation: estimator {name} has no measurable error on the probes "
                f"({finite.size} finite); an inverse-MSE weight needs one"
            )
        weights[name] = 1.0 / mse
    return weights


def residual_quantiles(residuals: FloatArray, level: float = INTERVAL_LEVEL) -> tuple[float, float]:
    """The central `level` of the fused estimator's residuals: the interval's offsets."""
    finite = residuals[np.isfinite(residuals)]
    if finite.size == 0:
        raise ValueError("imputation: no finite residuals to take quantiles of")
    tail = (1.0 - level) / 2.0
    return float(np.quantile(finite, tail)), float(np.quantile(finite, 1.0 - tail))


def derive_spread_threshold(
    spread: FloatArray,
    fused_error: FloatArray,
    baseline_errors: Mapping[str, FloatArray],
    *,
    min_rows: int = MIN_GATE_ROWS,
) -> float | None:
    """ADR-0043 decision 7: the largest spread the error budget allows, or `None`.

    Arguments are per row, errors absolute. Candidates are the distinct spreads the
    ensemble actually produced, scanned from the largest down, so the first that
    qualifies is the answer -- a larger threshold can pass even where a smaller one
    failed. It qualifies when at least `min_rows` rows fall under it and their mean
    error is no worse than the **best** baseline's on those same rows. A baseline that
    did not answer every one of them cannot bound them and is left out.
    """
    answered = np.isfinite(spread) & np.isfinite(fused_error)
    for tau in np.unique(spread[answered])[::-1]:
        selected = answered & (spread <= tau)
        if int(selected.sum()) < min_rows:
            continue
        budgets = [
            float(np.mean(error[selected]))
            for error in baseline_errors.values()
            if bool(np.isfinite(error[selected]).all())
        ]
        if budgets and float(np.mean(fused_error[selected])) <= min(budgets):
            return float(tau)
    return None
