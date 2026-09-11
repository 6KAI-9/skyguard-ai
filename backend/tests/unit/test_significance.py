"""Tests for the ablation significance protocol (ROADMAP §14.3, §22's "significance of ablation deltas").

The rule these tests pin was fixed before any ablation number existed: a channel's
removal causes a *significant drop* in a metric when a one-sided test at `ALPHA`
rejects "no drop". Event detection and extreme preservation are paired binary
outcomes per event, so they take McNemar's exact test; precision is a ratio over
correlated rows, so it takes a paired bootstrap over station-week blocks. Every
p-value below is hand-computed from the binomial distribution.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.eval.significance import (
    ALPHA,
    event_outcomes,
    extreme_outcomes,
    mcnemar_drop,
    precision_drop_bootstrap,
    week_blocks,
)

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)


def _times(hours: int) -> pl.Series:
    return pl.Series("time", [START + dt.timedelta(hours=h) for h in range(hours)])


def test_alpha_is_the_conventional_five_per_cent() -> None:
    assert pytest.approx(0.05) == ALPHA


# ---------------------------------------------------------------------------
# McNemar
# ---------------------------------------------------------------------------


def test_five_discordant_pairs_all_favouring_the_full_system() -> None:
    """Under no drop each discordant pair is a fair coin, so `P(X ≥ 5 | n = 5) = 1/32`."""
    full = [True] * 5 + [True, False]
    reduced = [False] * 5 + [True, False]

    result = mcnemar_drop(full, reduced)

    assert (result.full_only, result.reduced_only) == (5, 0)
    assert result.p_value == pytest.approx(1 / 32)
    assert result.significant


def test_three_to_one_is_not_a_significant_drop() -> None:
    """`P(X ≥ 3 | n = 4) = (4 + 1) / 16 = 0.3125`."""
    full = [True, True, True, False]
    reduced = [False, False, False, True]

    result = mcnemar_drop(full, reduced)

    assert result.p_value == pytest.approx(5 / 16)
    assert not result.significant


def test_no_discordant_pair_is_no_evidence_of_a_drop() -> None:
    result = mcnemar_drop([True, False, True], [True, False, True])

    assert result.p_value == pytest.approx(1.0)
    assert not result.significant


def test_the_reduced_system_doing_better_is_not_a_drop() -> None:
    """One-sided: `P(X ≥ 0 | n = 4) = 1`. An improvement on removal is reported by the
    counts, never mistaken for a significant drop."""
    result = mcnemar_drop([False] * 4, [True] * 4)

    assert result.reduced_only == 4
    assert result.p_value == pytest.approx(1.0)


def test_outcome_lists_of_unequal_length_raise() -> None:
    with pytest.raises(ValueError, match="pair"):
        mcnemar_drop([True], [True, False])


# ---------------------------------------------------------------------------
# per-event outcomes, through the metrics module's own code path
# ---------------------------------------------------------------------------


def test_event_outcomes_are_one_boolean_per_label_in_station_order() -> None:
    times = _times(10)
    flags = pl.Series([False, False, True, False, False, False, False, False, False, False])
    labels = pl.DataFrame(
        {
            "t_start": [START + dt.timedelta(hours=1), START + dt.timedelta(hours=5)],
            "t_end": [START + dt.timedelta(hours=3), START + dt.timedelta(hours=7)],
            "severity_band": ["mild", "gross"],
            "fault_type": ["SPIKE", "DRIFT"],
        }
    )

    assert event_outcomes([(times, flags, labels)]) == [True, False]


def test_extreme_outcomes_are_whether_each_window_was_preserved() -> None:
    times = _times(10)
    flags = pl.Series([False, True, False, False, False, False, False, False, False, False])
    windows = [
        (START, START + dt.timedelta(hours=3)),
        (START + dt.timedelta(hours=5), START + dt.timedelta(hours=8)),
    ]

    assert extreme_outcomes([(times, flags, windows)]) == [False, True]


# ---------------------------------------------------------------------------
# precision, by paired block bootstrap
# ---------------------------------------------------------------------------


def test_week_blocks_split_at_seven_days_and_never_merge_stations() -> None:
    hours = [0, 167, 168]
    times = pl.Series("time", [START + dt.timedelta(hours=h) for h in hours])

    blocks = week_blocks([times, times])

    assert blocks[0] == blocks[1]
    assert blocks[0] != blocks[2]
    assert set(blocks[:3].tolist()).isdisjoint(blocks[3:].tolist())


def test_identical_flags_are_no_drop() -> None:
    truth = np.array([True, False] * 50)
    flags = np.array([True, True] * 50)
    blocks = np.repeat(np.arange(10), 10)

    result = precision_drop_bootstrap(flags, flags, truth, blocks, resamples=500, seed=1)

    assert result.delta == pytest.approx(0.0)
    assert not result.significant


def test_a_reduced_system_with_false_alarms_in_every_block_is_a_significant_drop() -> None:
    """Full flags only the faulted rows (precision one); reduced adds a false alarm on
    every clean row (precision one half). Every resample keeps that gap, so the
    one-sided p is its floor `1 / (resamples + 1)`."""
    truth = np.array([True, False] * 50)
    full = truth.copy()
    reduced = np.ones(100, dtype=bool)
    blocks = np.repeat(np.arange(10), 10)

    result = precision_drop_bootstrap(full, reduced, truth, blocks, resamples=500, seed=1)

    assert result.delta == pytest.approx(0.5)
    assert result.p_value == pytest.approx(1 / 501)
    assert result.low > 0.0
    assert result.significant


def test_the_bootstrap_is_reproducible_for_a_fixed_seed() -> None:
    rng = np.random.default_rng(3)
    truth = rng.random(400) < 0.3
    full = truth | (rng.random(400) < 0.1)
    reduced = truth | (rng.random(400) < 0.2)
    blocks = np.repeat(np.arange(40), 10)

    first = precision_drop_bootstrap(full, reduced, truth, blocks, resamples=300, seed=7)
    second = precision_drop_bootstrap(full, reduced, truth, blocks, resamples=300, seed=7)

    assert first == second
