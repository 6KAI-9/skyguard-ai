"""External reference columns (ADR-0088): joined by time, never a model feature.

A reference describes the atmosphere, not the instrument. Channel F reads it; no
model may, or Isolation Forest and the stage-2 root-cause model would change
under channels that are supposed to be untouched.
"""

from __future__ import annotations

import polars as pl

REFERENCE_COLUMN = "era5_pressure_msl"
REFERENCE_COLUMNS: tuple[str, ...] = (REFERENCE_COLUMN,)


def with_reanalysis(frame: pl.DataFrame, reference: pl.DataFrame | None) -> pl.DataFrame:
    """`frame` with `era5_pressure_msl` left-joined on `time`; same rows, same order."""
    if reference is None:
        return frame.with_columns(pl.lit(None, dtype=pl.Float64).alias(REFERENCE_COLUMN))
    column = reference.select("time", pl.col(REFERENCE_COLUMN).cast(pl.Float64))
    return frame.join(column, on="time", how="left", maintain_order="left")
