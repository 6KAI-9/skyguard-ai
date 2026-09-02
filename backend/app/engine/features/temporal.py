"""Causal temporal features: lags, first differences, pressure tendency (§10.3).

Everything here is a backward shift, which is the cheapest way to guarantee the
property §14.1 and §16.2 both insist on — a feature at time `t` computable from
data at or before `t`. There is no centred window, no interpolation and no
backfill anywhere in this module, and the head of every column is null rather
than filled: a filled head is future data wearing a past label.

A shift by `n` rows only means "`n` hours ago" on a regular hourly grid. That is
not assumed. `require_regular_hourly_grid` enforces it once, loudly, and every
other function in the feature library is entitled to rely on it afterwards.
"""

from __future__ import annotations

import datetime as dt

import polars as pl

__all__ = [
    "DIFFERENCED_VARIABLES",
    "FEATURE_VARIABLES",
    "LAG_HOURS",
    "PRESSURE_TENDENCY_HOURS",
    "add_differences",
    "add_lags",
    "add_pressure_tendency",
    "require_regular_hourly_grid",
]

#: Lag horizons in hours, exactly as §10.3 lists them.
LAG_HOURS: tuple[int, ...] = (1, 2, 3, 6, 12, 24)

#: The variables that get lags and rolling statistics.
#:
#: `saturation_vapour_pressure` is deliberately absent: it is a deterministic
#: function of temperature alone, so its lags and rolling statistics carry no
#: information that the temperature columns do not already carry, and every
#: redundant column costs training time and dilutes feature attribution.
FEATURE_VARIABLES: tuple[str, ...] = (
    "temperature",
    "pressure",
    "humidity",
    "dew_point",
    "vapour_pressure",
)

#: The variables §10.3 names for first differences: ΔT, ΔP, ΔRH, Δe.
DIFFERENCED_VARIABLES: tuple[str, ...] = (
    "temperature",
    "pressure",
    "humidity",
    "vapour_pressure",
)

#: WMO's standard pressure-tendency interval, in hours.
PRESSURE_TENDENCY_HOURS: int = 3

_ONE_HOUR = dt.timedelta(hours=1)


def require_regular_hourly_grid(frame: pl.DataFrame) -> None:
    """Assert `frame` is one station's observations on a strict hourly grid.

    Three failures this catches, each of which would silently corrupt every
    shift-based feature rather than raise:

    * a **missing hour** makes `shift(6)` mean seven hours ago from that row on;
    * an **out-of-order or duplicated** timestamp makes it mean nothing at all;
    * **two stations** in one frame makes the first rows of the second station
      lag into the last rows of the first.

    A single-row frame is accepted: one observation has no interval that could
    be irregular, and refusing it would make the first row of a live stream
    unprocessable.

    Args:
        frame: Candidate observation frame with `station_id` and `time`.

    Raises:
        ValueError: If the frame holds more than one station, or if its
            timestamps are not strictly ascending exactly one hour apart.
    """
    stations = frame["station_id"].unique()
    if len(stations) > 1:
        raise ValueError(
            f"the feature library builds one single station at a time; this frame holds "
            f"{len(stations)}: {sorted(stations.to_list())}"
        )

    if frame.height < 2:
        return

    deltas = frame["time"].diff().drop_nulls()
    offenders = deltas != _ONE_HOUR
    if offenders.any():
        # `.to_list().index(True)` rather than `.arg_max()`, which is typed as
        # returning `int | None` and would need a narrowing assert to say
        # something `any()` has already established.
        first = offenders.to_list().index(True) + 1
        raise ValueError(
            f"observations must lie on a regular hourly grid, ascending and without gaps; "
            f"row {first} at {frame['time'][first]} follows {frame['time'][first - 1]}, "
            f"an interval of {deltas[first - 1]}"
        )


def add_lags(
    frame: pl.DataFrame,
    *,
    variables: tuple[str, ...] = FEATURE_VARIABLES,
    lags: tuple[int, ...] = LAG_HOURS,
) -> pl.DataFrame:
    """Return `frame` with `{variable}_lag_{n}h` columns appended.

    Args:
        frame: One station's observations on a validated hourly grid.
        variables: Columns to lag.
        lags: Horizons in hours.

    Returns:
        A new frame. The first `n` rows of each lag column are null.
    """
    return frame.with_columns(
        pl.col(variable).shift(lag).alias(f"{variable}_lag_{lag}h")
        for variable in variables
        for lag in lags
    )


def add_differences(
    frame: pl.DataFrame,
    *,
    variables: tuple[str, ...] = DIFFERENCED_VARIABLES,
) -> pl.DataFrame:
    """Return `frame` with `{variable}_diff_1h` columns appended.

    On the enforced hourly grid the first difference *is* §10.3's
    "rate-of-change per hour" — the interval is one hour by construction — so no
    second, identical column is emitted under the other name.

    Args:
        frame: One station's observations on a validated hourly grid.
        variables: Columns to difference.

    Returns:
        A new frame. The first row of each difference column is null, never
        zero: zero would assert that nothing changed, which is a claim the
        record does not support at its own first observation.
    """
    return frame.with_columns(
        pl.col(variable).diff().alias(f"{variable}_diff_1h") for variable in variables
    )


def add_pressure_tendency(frame: pl.DataFrame) -> pl.DataFrame:
    """Return `frame` with the WMO 3-hour pressure tendency appended.

    `p(t) - p(t - 3h)`, signed, in hPa. A WMO standard observation in its own
    right (§10.3) and the single most informative predictor of an approaching
    system, which is exactly why the extreme-event guard (§11.2) needs it
    separate from a generic 3-hour difference.

    Args:
        frame: One station's observations on a validated hourly grid.

    Returns:
        A new frame with `pressure_tendency_3h`; its first three rows are null.
    """
    return frame.with_columns(
        pl.col("pressure")
        .diff(PRESSURE_TENDENCY_HOURS)
        .alias(f"pressure_tendency_{PRESSURE_TENDENCY_HOURS}h")
    )
