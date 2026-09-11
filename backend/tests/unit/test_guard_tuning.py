"""Tests for lambda -- the guard's strength, tuned on `val` (ROADMAP §11.2).

§11.2: "`lambda` is tuned on val to maximise EEPR subject to a recall floor on the
fault suite. **Both effects must be reported** -- a guard that preserves extremes
by going blind to faults is worthless."

That sentence contains the whole design. Maximising preservation alone has a
trivial optimum -- `lambda = 1` with a generous gate silences everything -- so the
recall floor is not a safety rail bolted on afterwards, it is the half of the
objective that makes the other half mean anything. These tests hold both halves.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.eval.guard_tuning import LAMBDA_GRID, tune_lambda

UTC = dt.UTC
START = dt.datetime(2024, 6, 1, tzinfo=UTC)
ROWS = 120
FAULT_ROWS = range(10, 20)
EXTREME_ROWS = range(60, 80)


def _times() -> pl.Series:
    return pl.Series("time", [START + dt.timedelta(hours=i) for i in range(ROWS)])


def _truth() -> pl.Series:
    return pl.Series("truth", [i in FAULT_ROWS for i in range(ROWS)])


def _windows() -> list[tuple[dt.datetime, dt.datetime]]:
    return [(START + dt.timedelta(hours=60), START + dt.timedelta(hours=80))]


def _fused() -> pl.Series:
    """The problem the guard exists to solve: faults and real extremes score alike."""
    return pl.Series(
        "fused",
        [0.9 if (i in FAULT_ROWS or i in EXTREME_ROWS) else 0.05 for i in range(ROWS)],
        dtype=pl.Float64,
    )


def _gate_on(rows: range) -> pl.Series:
    return pl.Series("gate", [1.0 if i in rows else 0.0 for i in range(ROWS)], dtype=pl.Float64)


def test_a_gate_that_marks_the_real_extremes_earns_a_positive_lambda() -> None:
    """The case §11.2 is for: the gate separates weather from faults, so use it."""
    choice = tune_lambda(_fused(), _gate_on(EXTREME_ROWS), _truth(), _times(), _windows())

    assert choice.lam > 0.0
    assert choice.preservation_rate is not None
    assert choice.preservation_rate > 0.9


def test_the_recall_floor_is_held_while_preservation_improves() -> None:
    """Both effects, which is what §11.2 demands be reported."""
    choice = tune_lambda(_fused(), _gate_on(EXTREME_ROWS), _truth(), _times(), _windows())

    assert choice.recall is not None
    assert choice.recall_floor is not None
    assert choice.recall >= choice.recall_floor


def test_a_gate_that_would_hide_the_faults_is_refused() -> None:
    """A mis-specified gate covering the faults must not buy preservation with recall."""
    choice = tune_lambda(_fused(), _gate_on(FAULT_ROWS), _truth(), _times(), _windows())

    assert choice.lam == 0.0


def test_a_gate_that_says_nothing_leaves_lambda_at_zero() -> None:
    """No evidence of weather anywhere, so no strength worth applying."""
    choice = tune_lambda(_fused(), _gate_on(range(0)), _truth(), _times(), _windows())

    assert choice.lam == 0.0


def test_the_chosen_lambda_comes_from_the_declared_grid() -> None:
    """The search space is fixed and reported, not an opaque optimiser's answer."""
    choice = tune_lambda(_fused(), _gate_on(EXTREME_ROWS), _truth(), _times(), _windows())

    assert choice.lam in LAMBDA_GRID


def test_the_ungated_baseline_is_reported_beside_the_choice() -> None:
    """§11.2 says report both effects; the before is half of that."""
    choice = tune_lambda(_fused(), _gate_on(EXTREME_ROWS), _truth(), _times(), _windows())

    assert choice.ungated_recall is not None
    assert choice.ungated_preservation_rate is not None
    assert choice.preservation_rate is not None
    assert choice.preservation_rate > choice.ungated_preservation_rate


def test_the_least_intervention_wins_a_tie() -> None:
    """Equal preservation at two strengths means the weaker guard is preferred."""
    gate = _gate_on(EXTREME_ROWS)
    choice = tune_lambda(_fused(), gate, _truth(), _times(), _windows())
    stronger = tune_lambda(
        _fused(), gate, _truth(), _times(), _windows(), candidates=(choice.lam, 1.0)
    )

    assert stronger.lam == choice.lam


def test_an_empty_candidate_grid_is_an_error() -> None:
    with pytest.raises(ValueError, match="candidate"):
        tune_lambda(_fused(), _gate_on(EXTREME_ROWS), _truth(), _times(), _windows(), candidates=())
