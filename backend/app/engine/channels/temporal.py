"""Channel C -- temporal residual (ROADMAP §10.5), and §13's primary corrector.

§10.5: per station, per variable, a LightGBM regressor predicting `x(t)` from
lags, rolling and cyclic features; `residual = |x - x^|` normalised by the
station's robust residual scale `sigma_r` from clean validation data. Three
decisions §10.5 does not make are made here, each because the obvious reading
leaks, and ADR-0028 reasons through all three.

**1. No input may contain the hour being predicted.** The feature library is
causal in §16.2's sense -- every column at `t` is computable from data `<= t` --
and that bound *includes* `t`. The raw value, its first difference, the derived
physics, the climatology z and every rolling statistic at `t` all carry `x(t)`,
and a forecaster fed any of them predicts the target by reading it. So the model
sees exactly what §10.5 names and nothing else: the variable's lags, its rolling
statistics **shifted back one hour** (the shift `features/rolling.py` tells a
strictly-prior consumer to apply), and the clock.

**2. Only the variable's own history.** Temperature is predicted from
temperature's past, never from humidity's or from dew point's (a function of
both). §13.1 builds its ensemble from three *independent* estimators and gives
cross-variable reconstruction to the third; putting it here as well would
correlate the first and third and hollow out the inverse-MSE weighting. It also
keeps §12's attribution clean: a humidity fault cannot move temperature's
residual through this model's inputs.

**3. Cross-fitted, because the fit and the scored suites cover the same years.**
Every channel is fitted on `data/raw` (ADR-0022), and FaultLab's suites are built
over that same record. For a percentile that is mild optimism. For a regressor it
is memorisation: a model trained on the clean value of every row it later scores
predicts that clean value back, and the residual on an injected row becomes the
injection itself. So the fitted record is split into `FOLDS` contiguous blocks,
and each block is predicted by a model trained on the others with the
`PURGE_HOURS` after the block also withheld -- those rows' lags and windows reach
into it. Contiguous blocks rather than random folds, because an hourly series is
autocorrelated and a random split leaks through every neighbour (§14.1).
Rows outside the fitted record -- a live stream -- are predicted by one model
fitted on all of it, which saw none of them.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt
import polars as pl
from lightgbm import LGBMRegressor

from app.engine.channels.base import ChannelOutput, combine_max, saturate
from app.engine.channels.statistical import ROBUST_FLOOR, SCALE_PERCENTILE
from app.engine.features import LAG_HOURS, ROLLING_STATISTICS, ROLLING_WINDOWS_HOURS
from app.faultlab.residual_scale import robust_sigma
from app.schemas.common import EvidenceChannel

__all__ = [
    "CYCLIC_COLUMNS",
    "FOLDS",
    "MEASURED_VARIABLES",
    "PURGE_HOURS",
    "FeatureAttribution",
    "TemporalChannel",
    "TemporalReference",
    "VariableModel",
    "model_inputs",
]

#: The three measured variables (§2's locked scope), one regressor each.
MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")

#: The clock, as `features/cyclic.py` encodes it. Defined at every row.
CYCLIC_COLUMNS: tuple[str, ...] = ("hour_sin", "hour_cos", "doy_sin", "doy_cos")

#: Contiguous cross-fitting blocks. The vendored record is four calendar years
#: (§6.2), so a block is roughly a year and every block's model trains on about
#: three complete annual cycles: no held-out season is one its model never saw.
#: A judgement tied to the record's shape, not a tuned number.
FOLDS = 4

#: How far back any model input reaches, in hours. A lag of `n` reads row `t - n`;
#: a rolling window of `w` hours shifted back one hour covers `[t - w, t - 1]`.
#: The deepest reach is therefore the longest window, and a training row closer
#: than that after a held-out block still carries the block in its inputs.
PURGE_HOURS = max(*ROLLING_WINDOWS_HOURS, *LAG_HOURS)

_ONE_HOUR = dt.timedelta(hours=1)

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]


def model_inputs(variable: str) -> tuple[list[str], list[str]]:
    """The lag columns and the (to-be-shifted) rolling columns one model reads."""
    lags = [f"{variable}_lag_{lag}h" for lag in LAG_HOURS]
    rolling = [
        f"{variable}_roll{statistic}_{window}h"
        for statistic in ROLLING_STATISTICS
        for window in ROLLING_WINDOWS_HOURS
    ]
    return lags, rolling


@dataclass(frozen=True)
class VariableModel:
    """One variable's regressors and the scale its residuals are measured in.

    `fold_models[i]` never saw block `i` of the fitted record or the purge after
    it. `sigma_r` is `MAD_TO_SIGMA * MAD` of the out-of-fold residuals on clean
    data -- every row of the record is some model's validation row, which is what
    §10.5's "clean validation data" becomes under cross-fitting. `scale` is the
    clean `SCALE_PERCENTILE` of `|r| / sigma_r`, floored at `ROBUST_FLOOR`.
    """

    fold_models: tuple[Any, ...]
    full_model: Any
    sigma_r: float
    scale: float


@dataclass(frozen=True)
class FeatureAttribution:
    """§11.3's second layer for one variable -- what shaped the **expectation**.

    `contributions[i]` maps each feature to its exact TreeSHAP contribution to the
    predicted value for row `i`, or is `None` where the channel had no prediction
    to explain. `base_value` is the model's expected output before any feature
    moves it, so `sum(contributions) + base_value` reconstructs the prediction.

    **This explains the forecast, not the anomaly** (ADR-0037 decision 3). `s_C`
    is built from the residual, observed minus predicted, so a large `lag_1`
    contribution means "yesterday is why we expected 31.8", never "lag_1 caused
    the anomaly". The two readings are near opposites and only one is true.
    """

    variable: str
    features: tuple[str, ...]
    contributions: tuple[Mapping[str, float] | None, ...]
    base_value: float


@dataclass(frozen=True)
class TemporalReference:
    """Everything `fit` learned from one station's clean record.

    `folds` holds each block as a half-open `[start, end)` interval of UTC
    timestamps, in order, together covering the fitted record without a gap.
    """

    folds: tuple[tuple[dt.datetime, dt.datetime], ...]
    variables: Mapping[str, VariableModel]


class TemporalChannel:
    """`s_C` -- the temporal-residual evidence channel.

    Fitted on one station's **clean** feature frame, then applied. Both steps
    want the output of `features.build_features`.
    """

    def __init__(self, *, random_state: int = 0) -> None:
        # LightGBM's histogram construction and threading are only reproducible
        # when asked to be; PROP-05 needs a fixed input to give identical output.
        self._random_state = random_state
        self._reference: TemporalReference | None = None

    @property
    def channel(self) -> EvidenceChannel:
        return EvidenceChannel.TEMPORAL

    @property
    def reference(self) -> TemporalReference:
        """What `fit` learned. Raises if it has not been called."""
        if self._reference is None:
            raise RuntimeError(
                "TemporalChannel has not been fitted. Call fit() on clean data for "
                "this station first -- a residual with no scale is not a score."
            )
        return self._reference

    # -- fitting ------------------------------------------------------------

    def fit(self, clean: pl.DataFrame) -> None:
        """Cross-fit every variable's regressors and measure its residual scale.

        Raises:
            ValueError: If the frame is not a feature frame, or is too short for
                every block to leave its model something to train on.
        """
        _require_columns(clean)
        folds = _folds(clean["time"])

        variables: dict[str, VariableModel] = {}
        for variable in MEASURED_VARIABLES:
            design = _design(clean, variable)
            target = _values(clean, variable)
            history = _has_history(clean, variable)
            trainable = np.isfinite(target) & history

            fold_models = []
            for start, end in folds:
                keep = trainable & _outside(clean, start, end + dt.timedelta(hours=PURGE_HOURS))
                if not bool(keep.any()):
                    raise ValueError(
                        f"TemporalChannel cannot cross-fit {variable}: with the block "
                        f"[{start}, {end}) and the {PURGE_HOURS} h after it withheld, "
                        f"no clean row is left to train on. The record is too short."
                    )
                fold_models.append(self._regressor().fit(design[keep], target[keep]))
            full_model = self._regressor().fit(design[trainable], target[trainable])

            predicted = _route(tuple(fold_models), full_model, folds, clean, design, history)
            residual = (target - predicted)[trainable & np.isfinite(predicted)]
            sigma = robust_sigma(residual.tolist())
            variables[variable] = VariableModel(
                fold_models=tuple(fold_models),
                full_model=full_model,
                sigma_r=sigma,
                scale=_scale(np.abs(residual) / sigma) if sigma > 0.0 else ROBUST_FLOOR,
            )
        # Replaced wholesale: refitting is how one channel object moves between
        # stations, and a blend of two stations' models describes neither.
        self._reference = TemporalReference(folds=folds, variables=variables)

    def _regressor(self) -> Any:
        """LightGBM at its published defaults, made deterministic.

        Defaults rather than tuned hyperparameters: there is no clean labelled
        set to tune a residual model's capacity against that is not also the
        benchmark, and §1.1 forbids tuning against the benchmark.
        """
        return LGBMRegressor(
            random_state=self._random_state,
            deterministic=True,
            force_row_wise=True,
            verbose=-1,
        )

    # -- applying -----------------------------------------------------------

    def predict(self, frame: pl.DataFrame) -> dict[str, pl.Series]:
        """`x^` per measured variable -- the §13 corrector's temporal estimate.

        Defined wherever the variable's whole lag history was observed, *including*
        rows whose own observation is missing: that is exactly the hour a corrector
        is asked about. `None` where any lag is absent -- so the second hour of a
        gap has no temporal estimate, and §13's other two estimators carry it.
        """
        reference = self.reference
        _require_columns(frame)
        return {
            variable: pl.Series(
                f"{variable}_prediction",
                self._predict_one(frame, variable, reference),
                dtype=pl.Float64,
            ).fill_nan(None)
            for variable in MEASURED_VARIABLES
        }

    def attribute(self, frame: pl.DataFrame) -> dict[str, FeatureAttribution]:
        """§11.3's TreeSHAP layer: which features drove each forecast.

        Exact, via LightGBM's own `pred_contrib`, which returns the contributions
        and a trailing base value. No `shap` dependency is added for something the
        model computes itself (ADR-0037 decision 1).

        **Routed exactly as `predict` routes** (decision 2). Channel C is
        cross-fitted, so a row is predicted by the one model that never trained on
        it; explaining it with a different model would be an exact explanation of a
        prediction that was never made.
        """
        reference = self.reference
        _require_columns(frame)
        return {
            variable: self._attribute_one(frame, variable, reference)
            for variable in reference.variables
        }

    def _attribute_one(
        self, frame: pl.DataFrame, variable: str, reference: TemporalReference
    ) -> FeatureAttribution:
        learned = reference.variables[variable]
        lags, rolling = model_inputs(variable)
        names = (*lags, *rolling, *CYCLIC_COLUMNS)

        design = _design(frame, variable)
        history = _has_history(frame, variable)
        rows: list[Mapping[str, float] | None] = [None] * frame.height
        base: float | None = None

        for model, window in zip(learned.fold_models, reference.folds, strict=True):
            selected = (~_outside(frame, *window)) & history
            base = _attribute_rows(model, design, selected, names, rows, base)

        assigned = np.zeros(frame.height, dtype=np.bool_)
        for window in reference.folds:
            assigned |= ~_outside(frame, *window)
        base = _attribute_rows(learned.full_model, design, (~assigned) & history, names, rows, base)

        return FeatureAttribution(
            variable=variable,
            features=names,
            contributions=tuple(rows),
            base_value=base if base is not None else 0.0,
        )

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        """Score every row, one `s_C` per observation.

        A variable is scored where it was both observed and predicted; the
        observation's score is its most anomalous variable's (`combine_max`).
        """
        reference = self.reference
        _require_columns(frame)

        evidence: dict[str, pl.Series] = {}
        sub_scores: list[pl.Series] = []
        for variable in MEASURED_VARIABLES:
            learned = reference.variables[variable]
            predicted = self._predict_one(frame, variable, reference)
            residual = _values(frame, variable) - predicted
            scored = np.isfinite(residual)

            if learned.sigma_r > 0.0:
                z = np.abs(residual) / learned.sigma_r
            else:
                # A variable that never varied on clean data has no scale to be
                # anomalous against; an infinity here would swamp the fusion.
                z = np.where(scored, 0.0, np.nan)

            evidence[f"{variable}_prediction"] = _series(f"{variable}_prediction", predicted)
            evidence[f"{variable}_residual"] = _series(f"{variable}_residual", residual)
            evidence[f"{variable}_residual_z"] = _series(f"{variable}_residual_z", z)
            sub_scores.append(saturate(evidence[f"{variable}_residual_z"], scale=learned.scale))

        return ChannelOutput(channel=self.channel, score=combine_max(sub_scores), evidence=evidence)

    def _predict_one(
        self, frame: pl.DataFrame, variable: str, reference: TemporalReference
    ) -> FloatArray:
        learned = reference.variables[variable]
        return _route(
            learned.fold_models,
            learned.full_model,
            reference.folds,
            frame,
            _design(frame, variable),
            _has_history(frame, variable),
        )


# ---------------------------------------------------------------------------
# helpers shared by fit and score, so both read the same matrix
# ---------------------------------------------------------------------------


def _require_columns(frame: pl.DataFrame) -> None:
    required = ["time", *CYCLIC_COLUMNS]
    for variable in MEASURED_VARIABLES:
        lags, rolling = model_inputs(variable)
        required.extend([variable, *lags, *rolling])
    missing = [name for name in required if name not in frame.columns]
    if missing:
        raise ValueError(
            f"TemporalChannel needs the feature library's lag, rolling and cyclic "
            f"columns and is missing {missing[:6]}{'...' if len(missing) > 6 else ''}. "
            f"Pass the output of build_features(), not raw observations."
        )


def _design(frame: pl.DataFrame, variable: str) -> FloatArray:
    """The model matrix: own lags, own rolling statistics shifted one hour, clock."""
    lags, rolling = model_inputs(variable)
    selected = frame.select(
        *[pl.col(name).cast(pl.Float64) for name in lags],
        *[pl.col(name).cast(pl.Float64).shift(1) for name in rolling],
        *[pl.col(name).cast(pl.Float64) for name in CYCLIC_COLUMNS],
    )
    return np.asarray(selected.to_numpy(), dtype=np.float64)


def _values(frame: pl.DataFrame, variable: str) -> FloatArray:
    # Cast first: a column null all the way down arrives with polars' `Null`
    # dtype, which does not convert to a float array (the Channel A lesson).
    return np.asarray(frame[variable].cast(pl.Float64).to_numpy(), dtype=np.float64)


def _has_history(frame: pl.DataFrame, variable: str) -> BoolArray:
    """Every lag of the variable was observed.

    Not "any": a row with only some of its lags is still answered by the model,
    but from inputs far thinner than those `sigma_r` was measured on, so its
    residual measures the missing input rather than the value. Measured on a
    bounded-noise fixture, the first handful of hours of a record -- three or four
    lags present -- carried residuals several times the rest, enough to widen the
    station's scale and to alarm on the clean hours after every gap (ADR-0028).
    The rolling columns are deliberately *not* required: LightGBM routes their
    warm-up nulls natively, and requiring them measured no difference.
    """
    lags, _ = model_inputs(variable)
    present = frame.select(pl.all_horizontal(pl.col(name).is_not_null() for name in lags))
    return np.asarray(present.to_series().to_numpy(), dtype=np.bool_)


def _outside(frame: pl.DataFrame, start: dt.datetime, end: dt.datetime) -> BoolArray:
    """Rows whose timestamp falls outside `[start, end)`."""
    mask = frame.select(~((pl.col("time") >= start) & (pl.col("time") < end)))
    return np.asarray(mask.to_series().to_numpy(), dtype=np.bool_)


def _folds(times: pl.Series) -> tuple[tuple[dt.datetime, dt.datetime], ...]:
    """`FOLDS` contiguous, equal-length blocks as half-open timestamp intervals."""
    chunks = np.array_split(np.arange(times.len()), FOLDS)
    if any(chunk.size == 0 for chunk in chunks):
        raise ValueError(
            f"TemporalChannel cannot cross-fit a record of {times.len()} rows into {FOLDS} blocks."
        )
    return tuple((times[int(chunk[0])], times[int(chunk[-1])] + _ONE_HOUR) for chunk in chunks)


def _attribute_rows(
    model: Any,
    design: FloatArray,
    selected: BoolArray,
    names: tuple[str, ...],
    rows: list[Mapping[str, float] | None],
    base: float | None,
) -> float | None:
    """Fill `rows` for the selected rows from one model's exact contributions.

    LightGBM returns `n_features + 1` columns, the last being the base value --
    the model's expected output before any feature moves it. It is constant per
    model, so it is read once and checked to be consistent rather than stored per
    row.
    """
    if not bool(selected.any()):
        return base

    contributions = np.asarray(model.predict(design[selected], pred_contrib=True), dtype=np.float64)
    for position, index in enumerate(np.flatnonzero(selected)):
        rows[int(index)] = dict(zip(names, contributions[position, :-1].tolist(), strict=True))
    return float(contributions[0, -1]) if base is None else base


def _route(
    fold_models: tuple[Any, ...],
    full_model: Any,
    folds: tuple[tuple[dt.datetime, dt.datetime], ...],
    frame: pl.DataFrame,
    design: FloatArray,
    history: BoolArray,
) -> FloatArray:
    """Predict each row with the one model that did not train on it.

    A row inside block `i` of the fitted record goes to `fold_models[i]`; a row
    outside every block was never in any training set, so the model fitted on the
    whole record may answer for it.
    """
    predicted = np.full(frame.height, np.nan, dtype=np.float64)
    unassigned = np.ones(frame.height, dtype=np.bool_)
    for model, (start, end) in zip(fold_models, folds, strict=True):
        inside = ~_outside(frame, start, end)
        rows = inside & history
        if bool(rows.any()):
            predicted[rows] = model.predict(design[rows])
        unassigned &= ~inside
    rest = unassigned & history
    if bool(rest.any()):
        predicted[rest] = full_model.predict(design[rest])
    return predicted


def _scale(z: FloatArray) -> float:
    """The clean `SCALE_PERCENTILE` of `|r| / sigma_r`, floored at `ROBUST_FLOOR`.

    Never empty: `fit` has already refused a record that leaves any model without
    rows, and `robust_sigma` raises on an empty residual set before this is reached.
    """
    return max(float(np.quantile(z, SCALE_PERCENTILE, method="linear")), ROBUST_FLOOR)


def _series(name: str, values: FloatArray) -> pl.Series:
    return pl.Series(name, values, dtype=pl.Float64).fill_nan(None)
