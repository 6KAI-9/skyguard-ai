"""§13.1's third estimator: regress the suspect variable on the other two.

"**Multivariate conditional estimate** -- regress the suspect variable on the other
two plus lags. Powerful precisely because a single-sensor fault leaves the others
intact." ADR-0048 finding 3 is why this is a *fitted* regression. The first version
averaged the companions' signed shifts as if all of them moved with the suspect.
Humidity moves against temperature, so that estimator pulled temperature the wrong
way, and on a real record its hourly change correlated negatively with the truth. A
least-squares fit learns the sign and the size instead of assuming them.

The regression is on **deviations from a trailing median**, over the window the
local baseline uses:

    x(t) - median(x[t-W, t))  ~  b0 + sum_c b_c * (c(t) - median(c[t-W, t)))

The anchor never contains the current value, so a fault in the suspect cannot feed
its own estimate. The features are trailing whatever the smoothing mode, so the
estimator is the same in both modes (ADR-0048 finding 3, point 5).

Fitted per station and per variable **on the clean record**, as Channel C is, and
never on a suite. Numpy's least squares; no dependency is added.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import polars as pl

from app.engine.correction import MEASURED_VARIABLES, Smoothing, local_baseline

__all__ = ["MultivariateModel", "estimate", "fit_multivariate"]

FloatArray = npt.NDArray[np.float64]

#: The fewest complete rows a fit may use: two days of hourly data, far above the
#: three coefficients, so a fit is never an exact interpolation of a handful of rows.
#: <!-- threshold: a sufficiency floor, an input, not a measurement -->
_MIN_ROWS = 48


@dataclass(frozen=True)
class MultivariateModel:
    """One station's fitted regression for one variable."""

    variable: str
    companions: tuple[str, ...]
    intercept: float
    coefficients: tuple[float, ...]


def _column(frame: pl.DataFrame, name: str) -> FloatArray:
    return np.asarray(frame[name].cast(pl.Float64).to_numpy(), dtype=np.float64)


def _anchor(values: FloatArray) -> FloatArray:
    """The median of the window before each row -- never including the row itself."""
    trailing = local_baseline(values, Smoothing.FORECAST_ONLY)
    return np.array([np.nan if value is None else value for value in trailing], dtype=np.float64)


def _companions(variable: str) -> tuple[str, ...]:
    if variable not in MEASURED_VARIABLES:
        raise ValueError(
            f"multivariate: {variable} is not a measured variable; "
            f"expected one of {list(MEASURED_VARIABLES)}"
        )
    return tuple(name for name in MEASURED_VARIABLES if name != variable)


def _design(frame: pl.DataFrame, companions: tuple[str, ...]) -> FloatArray:
    deviations = []
    for name in companions:
        values = _column(frame, name)
        deviations.append(values - _anchor(values))
    return np.column_stack([np.ones(frame.height), *deviations])


def fit_multivariate(frame: pl.DataFrame, variable: str) -> MultivariateModel:
    """Least squares on the rows where the target and every feature exist."""
    companions = _companions(variable)
    values = _column(frame, variable)
    target = values - _anchor(values)
    design = _design(frame, companions)

    usable = np.isfinite(target) & np.all(np.isfinite(design), axis=1)
    count = int(usable.sum())
    if count < _MIN_ROWS:
        raise ValueError(
            f"multivariate: {variable} has {count} complete rows to fit on; "
            f"at least {_MIN_ROWS} are required"
        )

    solution, *_ = np.linalg.lstsq(design[usable], target[usable], rcond=None)
    return MultivariateModel(
        variable=variable,
        companions=companions,
        intercept=float(solution[0]),
        coefficients=tuple(float(value) for value in solution[1:]),
    )


def estimate(model: MultivariateModel, frame: pl.DataFrame) -> pl.Series:
    """The suspect's trailing median plus the deviation its companions imply.

    Null wherever the anchor or any companion's deviation cannot be formed, which
    routes the row to manual review downstream (ADR-0042 decision 1). The suspect's
    own current value is never read, so the hole being corrected may be empty.
    """
    anchor = _anchor(_column(frame, model.variable))
    design = _design(frame, model.companions)
    weights = np.array([model.intercept, *model.coefficients], dtype=np.float64)
    guess = anchor + design @ weights
    out = [float(value) if np.isfinite(value) else None for value in guess]
    return pl.Series("multivariate", out, dtype=pl.Float64)
