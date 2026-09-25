"""§12.1 stage 2 -- the supervised root-cause model, and the challenger to the tree.

§12.1: "**Stage 2 (if time): supervised LightGBM multiclass** trained on FaultLab labels
... If the tree wins, ship the tree -- and say that you measured it." Whether this ships
is decided by ADR-0045's protocol against `root_cause.classify`, not here. This module
is only the model that protocol describes.

**Defaults, with one registered departure** (ADR-0045 decision 2). LightGBM runs at its
published defaults, seeded and deterministic, for Channel C's reason: there is no labelled
set to tune against that is not also a benchmark. `class_weight="balanced"` is the single
exception, fixed before any fit, because the protocol's metric weights the nine classes
equally and the classes are anything but equal in FaultLab's suites.

**It never reads which station or which hour** (decision 3). Identity and the raw
timestamp are excluded by construction; the cyclic clock features stay, because the
diurnal cycle is physics rather than schedule.

**It has no `UNKNOWN`.** It is asked only about rows already flagged, and it always
names one of the nine classes. The tree's ability to abstain is the property this model
gives up in exchange for learning from labels.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import numpy as np
import numpy.typing as npt
import polars as pl
from lightgbm import LGBMClassifier

from app.engine.features.reference import REFERENCE_COLUMNS
from app.schemas.common import RootCauseType

__all__ = ["FAULT_CLASSES", "RootCauseModel", "model_columns"]

FloatArray = npt.NDArray[np.float64]

#: The nine classes this model may name: every tree output except `UNKNOWN`.
FAULT_CLASSES: tuple[str, ...] = tuple(
    member.value for member in RootCauseType if member is not RootCauseType.UNKNOWN
)

#: Never inputs, whatever their dtype (ADR-0045 decision 3). Reference columns
#: (ADR-0088) are Channel F's alone: reading them here would change stage 2.
_EXCLUDED: frozenset[str] = frozenset({"station_id", "time", *REFERENCE_COLUMNS})


def model_columns(frame: pl.DataFrame) -> list[str]:
    """The columns the model reads: numeric or boolean, never station identity or time."""
    return [
        name
        for name, dtype in frame.schema.items()
        if name not in _EXCLUDED and (dtype.is_numeric() or dtype == pl.Boolean)
    ]


def _matrix(frame: pl.DataFrame, columns: Sequence[str]) -> FloatArray:
    selected = frame.select(pl.col(name).cast(pl.Float64).fill_nan(None) for name in columns)
    return np.asarray(selected.fill_null(np.nan).to_numpy(), dtype=np.float64)


class RootCauseModel:
    """LightGBM multiclass over the feature frame and the channel evidence."""

    def __init__(self, *, random_state: int = 0) -> None:
        self._random_state = random_state
        self._estimator: Any | None = None
        self._columns: list[str] = []

    def estimator_params(self) -> dict[str, Any]:
        """The estimator's settings: defaults, made deterministic, plus balanced classes."""
        return {
            "random_state": self._random_state,
            "deterministic": True,
            "force_row_wise": True,
            "verbose": -1,
            "class_weight": "balanced",
        }

    def fit(self, frame: pl.DataFrame, labels: Sequence[str]) -> None:
        """Learn from flagged rows and their FaultLab classes, in §12.1's spelling.

        Raises:
            ValueError: If the labels do not match the rows, or any is not one of the
                nine classes -- `UNKNOWN` included, which is an answer, not a class.
        """
        if len(labels) != frame.height:
            raise ValueError(
                f"RootCauseModel: {len(labels)} labels for {frame.height} rows; "
                "every row needs exactly one"
            )
        foreign = sorted({name for name in labels if name not in FAULT_CLASSES})
        if foreign:
            raise ValueError(f"RootCauseModel: not trainable classes: {foreign}")
        columns = model_columns(frame)
        estimator = LGBMClassifier(**self.estimator_params())
        estimator.fit(_matrix(frame, columns), np.asarray(labels, dtype=object))
        self._estimator = estimator
        self._columns = columns

    def predict(self, frame: pl.DataFrame) -> pl.Series:
        """One of the nine classes per row -- never `UNKNOWN`, never null.

        Raises:
            RuntimeError: If `fit` has not been called.
            ValueError: If a column the model was trained on is missing.
        """
        if self._estimator is None:
            raise RuntimeError("RootCauseModel has not been fitted; call fit() first")
        missing = [name for name in self._columns if name not in frame.columns]
        if missing:
            raise ValueError(f"RootCauseModel: frame is missing trained columns {missing}")
        predicted = self._estimator.predict(_matrix(frame, self._columns))
        return pl.Series("root_cause", [str(name) for name in predicted], dtype=pl.String)
