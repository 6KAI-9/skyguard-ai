"""PROP-02 -- no feature at time `t` depends on data after `t`.

ROADMAP §16.2 states the invariant and §14.1 states the consequence: "Random
splitting on time series leaks the future into the past through lag features and
inflates every metric." A chronological split does not by itself prevent that.
If any feature reaches forward -- a centred window, a whole-record climatology,
a backfilled head, an interpolation across a gap -- then the training rows carry
information from the test period and every number the benchmark produces is
optimistic by an unknown amount. No unit test finds this: each individual
feature looks right, and the leak only shows up as a score that cannot be
reproduced in deployment.

The property is checked the only way that actually settles it: build the
features, then rewrite **every observation after some row `k`** to different
values, rebuild, and require the first `k + 1` rows of every feature column to
be identical. A feature that peeks in any way at all fails this, whatever the
mechanism.

`test_the_tampering_is_not_a_no_op` guards the guard -- a comparison that passes
because nothing actually changed would prove nothing.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.engine.features import build_features

UTC = dt.UTC
START = dt.datetime(2024, 1, 1, tzinfo=UTC)

#: Long enough that the 168-hour rolling windows and the 24-hour lags are fully
#: populated well before the split point, so the property is exercised on rows
#: where every feature family actually has a value.
ROWS = 420


def _synthetic(seed: int, *, rows: int = ROWS, missing_fraction: float = 0.0) -> pl.DataFrame:
    """A physically plausible hourly record: diurnal cycle plus noise.

    Plausible rather than arbitrary because the climatology and run-length
    features behave differently on degenerate input, and a leak that only showed
    up on realistic data would otherwise go unseen.
    """
    rng = np.random.default_rng(seed)
    hours = np.arange(rows)
    daily = np.sin(2 * np.pi * hours / 24)

    temperature = 22.0 + 8.0 * daily + rng.normal(0.0, 0.4, rows)
    pressure = 1010.0 - 1.5 * daily + rng.normal(0.0, 0.3, rows)
    humidity = np.clip(60.0 - 20.0 * daily + rng.normal(0.0, 2.0, rows), 1.0, 100.0)

    columns = {"temperature": temperature, "pressure": pressure, "humidity": humidity}
    if missing_fraction > 0.0:
        for values in columns.values():
            values[rng.random(rows) < missing_fraction] = np.nan

    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": [START + dt.timedelta(hours=int(hour)) for hour in hours],
            **{name: pl.Series(values).fill_nan(None) for name, values in columns.items()},
        }
    )


def _rewrite_after(frame: pl.DataFrame, split: int, seed: int) -> pl.DataFrame:
    """Replace every observation strictly after row `split` with different values.

    Different in kind, not merely in value: a fresh series from another seed,
    shifted well outside the original's range, and with its own missingness
    pattern -- because a leak could travel through a null as easily as through a
    number.
    """
    replacement = _synthetic(seed + 7919, rows=frame.height, missing_fraction=0.1)
    index = pl.int_range(0, pl.len())

    return frame.with_columns(
        pl.when(index <= split)
        .then(pl.col(column))
        .otherwise(pl.lit(shift) + replacement[column])
        .alias(column)
        for column, shift in (("temperature", 11.0), ("pressure", -6.0), ("humidity", 0.0))
    )


@settings(max_examples=15, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(
    seed=st.integers(min_value=0, max_value=10_000),
    split=st.integers(min_value=200, max_value=ROWS - 40),
    missing_fraction=st.floats(min_value=0.0, max_value=0.15),
)
def test_no_feature_before_the_split_changes_when_everything_after_it_changes(
    seed: int, split: int, missing_fraction: float
) -> None:
    frame = _synthetic(seed, missing_fraction=missing_fraction)
    tampered = _rewrite_after(frame, split, seed)

    original = build_features(frame)
    altered = build_features(tampered)

    assert original.columns == altered.columns
    for column in original.columns:
        assert original[column][: split + 1].to_list() == altered[column][: split + 1].to_list(), (
            f"{column} at or before row {split} changed when a later observation changed"
        )


@settings(max_examples=5, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(seed=st.integers(min_value=0, max_value=10_000))
def test_the_tampering_is_not_a_no_op(seed: int) -> None:
    """The leakage assertion is only worth having if the rewrite really rewrites.

    Without this, a `_rewrite_after` that silently did nothing would make the
    property pass unconditionally -- the classic way a leakage guard rots into
    decoration.
    """
    split = 200
    frame = _synthetic(seed)
    tampered = _rewrite_after(frame, split, seed)

    original = build_features(frame)
    altered = build_features(tampered)

    differing = [
        column
        for column in original.columns
        if original[column][split + 1 :].to_list() != altered[column][split + 1 :].to_list()
    ]
    assert len(differing) > 20, "the rewrite barely changed anything after the split"


def test_the_feature_build_preserves_the_row_grid() -> None:
    """No feature may drop, reorder or resample rows.

    A builder that quietly dropped the null-headed rows would pass the leakage
    property and still break every label join in the benchmark, which addresses
    rows by timestamp.
    """
    frame = _synthetic(1, missing_fraction=0.1)

    out = build_features(frame)

    assert out.height == frame.height
    assert out["time"].to_list() == frame["time"].to_list()
    assert out["station_id"].to_list() == frame["station_id"].to_list()


def test_the_raw_observations_survive_the_build_unchanged() -> None:
    """§16.2's raw-immutability invariant at the library boundary."""
    frame = _synthetic(2, missing_fraction=0.1)
    before = frame.clone()

    out = build_features(frame)

    assert frame.equals(before)
    for column in ("temperature", "pressure", "humidity"):
        assert out[column].to_list() == before[column].to_list()
