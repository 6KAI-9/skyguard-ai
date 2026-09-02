"""Cyclic time encodings (ROADMAP §10.3).

`sin/cos(2*pi*hour/24)` and `sin/cos(2*pi*doy/365)`.

The pair, rather than a raw hour or day number, because the raw number lies
about distance at the wrap: 23:00 and 00:00 are one hour apart and a linear
encoding says twenty-three. A tree model can learn the split points either way,
but every distance-based and linear component downstream inherits the lie, and
the diurnal cycle is the single strongest structure in this data.

`doy / 365` is taken literally from §10.3, including in leap years, where day
366 lands one step past the top of the circle. The alternative -- dividing by
the actual year length -- makes the same calendar day sit at a slightly
different angle in leap and common years, which is a worse distortion than a
single day of overlap.
"""

from __future__ import annotations

import math

import polars as pl

__all__ = ["DAYS_PER_YEAR", "HOURS_PER_DAY", "add_cyclic_time"]

#: Days used to close the annual circle, exactly as §10.3 writes it.
DAYS_PER_YEAR = 365

#: Hours used to close the daily circle.
HOURS_PER_DAY = 24


def add_cyclic_time(frame: pl.DataFrame) -> pl.DataFrame:
    """Return `frame` with `hour_sin`, `hour_cos`, `doy_sin`, `doy_cos` added.

    These are the only features in the library derived from the timestamp rather
    than from an observation, so they are defined at every row -- including rows
    whose measurements are entirely missing.

    Args:
        frame: Observations carrying a timezone-aware UTC `time` column.

    Returns:
        A new frame. The input is not mutated.
    """
    hour_angle = 2 * math.pi * pl.col("time").dt.hour() / HOURS_PER_DAY
    day_angle = 2 * math.pi * pl.col("time").dt.ordinal_day() / DAYS_PER_YEAR

    return frame.with_columns(
        hour_angle.sin().alias("hour_sin"),
        hour_angle.cos().alias("hour_cos"),
        day_angle.sin().alias("doy_sin"),
        day_angle.cos().alias("doy_cos"),
    )
