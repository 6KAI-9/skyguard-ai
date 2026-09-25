"""The Polars feature library (ROADMAP §10.3).

Split across modules by responsibility rather than kept as one `features.py`,
because §10.3 asks for six unrelated families of feature and CLAUDE.md caps a
module at 400 lines:

* `derive` -- `physics.py` re-expressed as Polars expressions;
* `temporal` -- lags, first differences, the WMO pressure tendency, and the
  hourly-grid precondition every other module relies on;
* `rolling` -- the six trailing statistics over four windows;
* `cyclic` -- the daily and annual circle;
* `context` -- the station-relative climatology z-score, run-length state, and
  the cross-variable sign product.

`build_features` composes them in the only order that works: derived physics
before anything that lags or averages it, the rolling median before the
run-length state that measures deviations from it, and the first differences
before the cross-variable product built out of them. Each module raises rather
than silently skipping a column when its input is absent, so a wrong order is a
failure and not a quietly smaller feature matrix.

Every column the library produces at time `t` is computable from data at or
before `t`. That is asserted end-to-end by
`backend/tests/property/test_no_leakage.py` (PROP-02) rather than argued here.
"""

from __future__ import annotations

import polars as pl

from app.engine.features.context import (
    MINIMUM_CLIMATOLOGY_SAMPLES,
    add_climatology_z,
    add_cross_variable,
    add_run_lengths,
    climatology_prior,
)
from app.engine.features.cyclic import add_cyclic_time
from app.engine.features.derive import DERIVED_COLUMNS, MEASURED_COLUMNS, add_derived
from app.engine.features.reference import REFERENCE_COLUMN, REFERENCE_COLUMNS, with_reanalysis
from app.engine.features.rolling import (
    ROLLING_STATISTICS,
    ROLLING_WINDOWS_HOURS,
    add_rolling,
    minimum_samples,
)
from app.engine.features.temporal import (
    DIFFERENCED_VARIABLES,
    FEATURE_VARIABLES,
    LAG_HOURS,
    add_differences,
    add_lags,
    add_pressure_tendency,
    require_regular_hourly_grid,
)

__all__ = [
    "DERIVED_COLUMNS",
    "DIFFERENCED_VARIABLES",
    "FEATURE_VARIABLES",
    "IDENTITY_COLUMNS",
    "LAG_HOURS",
    "MEASURED_COLUMNS",
    "MINIMUM_CLIMATOLOGY_SAMPLES",
    "REFERENCE_COLUMN",
    "REFERENCE_COLUMNS",
    "ROLLING_STATISTICS",
    "ROLLING_WINDOWS_HOURS",
    "add_climatology_z",
    "add_cross_variable",
    "add_cyclic_time",
    "add_derived",
    "add_differences",
    "add_lags",
    "add_pressure_tendency",
    "add_rolling",
    "add_run_lengths",
    "build_features",
    "feature_columns",
    "minimum_samples",
    "require_regular_hourly_grid",
    "with_reanalysis",
]

#: Columns that identify an observation rather than describe it. Everything else
#: `build_features` returns is a feature, including the raw measurements, which
#: are features in their own right (§10.3's first line).
IDENTITY_COLUMNS: tuple[str, ...] = ("station_id", "time")


def build_features(
    observations: pl.DataFrame, *, history: pl.DataFrame | None = None
) -> pl.DataFrame:
    """Return one station's observations with the whole §10.3 library attached.

    Args:
        observations: One station's observations on a regular hourly grid,
            carrying `station_id`, `time`, `temperature`, `pressure` and
            `humidity`. Nulls are expected and preserved; rows are never
            dropped, resampled or reordered, because the benchmark joins its
            labels back on by timestamp.
        history: The same station's earlier record, carrying `time` and the
            three measured columns. Only its rows **strictly before** the
            first observation are used, and only to seed the climatology
            reference (`ClimatologyPrior`). A whole record needs none; a short
            live window needs it, or every climatology z in it is null. Rows at
            or after the window start are dropped here rather than trusted to
            the caller: the served record can overlap the history -- the demo
            replays the last year of it -- and a reading inside its own
            reference is exactly the leakage `add_climatology_z` prevents.

    Returns:
        A new frame with the same rows in the same order, plus every feature
        column. The raw measurements come through unchanged.

    Raises:
        ValueError: If the frame holds more than one station or its timestamps
            are not a strictly ascending hourly grid -- in which case every
            shift-based feature in the library would silently mean something
            other than what its name says.
    """
    require_regular_hourly_grid(observations)

    frame = add_derived(observations)
    frame = add_lags(frame)
    frame = add_differences(frame)
    frame = add_pressure_tendency(frame)
    frame = add_rolling(frame)
    frame = add_cyclic_time(frame)
    prior = None
    if history is not None:
        earlier = history.filter(pl.col("time") < observations["time"].min())
        prior = climatology_prior(add_derived(earlier))
    frame = add_climatology_z(frame, prior=prior)
    frame = add_run_lengths(frame)
    return add_cross_variable(frame)


def feature_columns(frame: pl.DataFrame) -> list[str]:
    """The columns of `frame` a model may read, in frame order.

    Args:
        frame: A frame returned by `build_features`.

    Returns:
        Every column except `IDENTITY_COLUMNS` and `REFERENCE_COLUMNS` (ADR-0088:
        a reference describes the atmosphere, not the instrument, and is read by
        Channel F alone). Kept in one place so a model, a benchmark and an
        ablation cannot disagree about what the feature matrix is.
    """
    return [
        column
        for column in frame.columns
        if column not in IDENTITY_COLUMNS and column not in REFERENCE_COLUMNS
    ]
