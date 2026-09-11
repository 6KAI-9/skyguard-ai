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
from app.eval.metrics import pool_extreme_preservation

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
    choice = tune_lambda([_fused()], [_gate_on(EXTREME_ROWS)], [_truth()], [_times()], [_windows()])

    assert choice.lam > 0.0
    assert choice.preservation_rate is not None
    assert choice.preservation_rate > 0.9


def test_the_recall_floor_is_held_while_preservation_improves() -> None:
    """Both effects, which is what §11.2 demands be reported."""
    choice = tune_lambda([_fused()], [_gate_on(EXTREME_ROWS)], [_truth()], [_times()], [_windows()])

    assert choice.recall is not None
    assert choice.recall_floor is not None
    assert choice.recall >= choice.recall_floor


def test_a_gate_that_would_hide_the_faults_is_refused() -> None:
    """A mis-specified gate covering the faults must not buy preservation with recall."""
    choice = tune_lambda([_fused()], [_gate_on(FAULT_ROWS)], [_truth()], [_times()], [_windows()])

    assert choice.lam == 0.0


def test_a_gate_that_says_nothing_leaves_lambda_at_zero() -> None:
    """No evidence of weather anywhere, so no strength worth applying."""
    choice = tune_lambda([_fused()], [_gate_on(range(0))], [_truth()], [_times()], [_windows()])

    assert choice.lam == 0.0


def test_the_chosen_lambda_comes_from_the_declared_grid() -> None:
    """The search space is fixed and reported, not an opaque optimiser's answer."""
    choice = tune_lambda([_fused()], [_gate_on(EXTREME_ROWS)], [_truth()], [_times()], [_windows()])

    assert choice.lam in LAMBDA_GRID


def test_the_ungated_baseline_is_reported_beside_the_choice() -> None:
    """§11.2 says report both effects; the before is half of that."""
    choice = tune_lambda([_fused()], [_gate_on(EXTREME_ROWS)], [_truth()], [_times()], [_windows()])

    assert choice.ungated_recall is not None
    assert choice.ungated_preservation_rate is not None
    assert choice.preservation_rate is not None
    assert choice.preservation_rate > choice.ungated_preservation_rate


def test_the_least_intervention_wins_a_tie() -> None:
    """Equal preservation at two strengths means the weaker guard is preferred."""
    gate = _gate_on(EXTREME_ROWS)
    choice = tune_lambda([_fused()], [gate], [_truth()], [_times()], [_windows()])
    stronger = tune_lambda(
        [_fused()], [gate], [_truth()], [_times()], [_windows()], candidates=(choice.lam, 1.0)
    )

    assert stronger.lam == choice.lam


def test_an_empty_candidate_grid_is_an_error() -> None:
    with pytest.raises(ValueError, match="candidate"):
        tune_lambda(
            [_fused()],
            [_gate_on(EXTREME_ROWS)],
            [_truth()],
            [_times()],
            [_windows()],
            candidates=(),
        )


# ---------------------------------------------------------------------------
# Pooling -- lambda is chosen over the network, not station by station
# ---------------------------------------------------------------------------
#
# ADR-0018 §3: metrics pool across stations by event and by row, never by
# averaging station rates. A station with three windows and a station with three
# hundred are not two equal votes, and a `lambda` chosen from a mean of rates
# would be chosen mostly by the smallest station.


def _station(rows: int, offset: int) -> dict[str, object]:
    """One station's val material, with `rows` hours starting `offset` days in."""
    start = START + dt.timedelta(days=offset)
    times = pl.Series("time", [start + dt.timedelta(hours=i) for i in range(rows)])
    faults = range(2, 2 + max(1, rows // 10))
    extremes = range(rows // 2, rows // 2 + max(2, rows // 10))
    return {
        "times": times,
        "truth": pl.Series("truth", [i in faults for i in range(rows)]),
        "fused": pl.Series(
            "fused",
            [0.9 if (i in faults or i in extremes) else 0.05 for i in range(rows)],
            dtype=pl.Float64,
        ),
        "gate": pl.Series(
            "gate", [1.0 if i in extremes else 0.0 for i in range(rows)], dtype=pl.Float64
        ),
        "windows": [
            (
                start + dt.timedelta(hours=rows // 2),
                start + dt.timedelta(hours=rows // 2 + max(2, rows // 10)),
            )
        ],
    }


def test_preservation_is_pooled_across_stations_rather_than_averaged() -> None:
    """The reported rate is exactly `pool_extreme_preservation`, not a mean of rates."""
    big = _station(rows=200, offset=0)
    small = _station(rows=40, offset=30)
    stations = [big, small]

    choice = tune_lambda(
        [s["fused"] for s in stations],
        [s["gate"] for s in stations],
        [s["truth"] for s in stations],
        [s["times"] for s in stations],
        [s["windows"] for s in stations],
    )

    from app.engine.guard import damp

    parts = []
    for station in stations:
        damped = damp(station["fused"], station["gate"], lam=choice.lam)
        flagged = (damped.fill_null(0.0) >= choice.threshold).rename("flagged")
        parts.append((station["times"], flagged, station["windows"]))

    assert choice.preservation_rate == pool_extreme_preservation(parts).preservation_rate


def test_every_station_must_supply_every_part() -> None:
    """A missing gate or window list is a caller bug, not a station that abstains."""
    station = _station(rows=40, offset=0)

    with pytest.raises(ValueError, match="same number"):
        tune_lambda(
            [station["fused"], station["fused"]],
            [station["gate"]],
            [station["truth"], station["truth"]],
            [station["times"], station["times"]],
            [station["windows"], station["windows"]],
        )


# ---------------------------------------------------------------------------
# The operating point is held, not re-chosen (ADR-0032)
# ---------------------------------------------------------------------------
#
# ADR-0031 decision 8 re-chose the threshold at every lambda, by analogy with
# ADR-0030 decision 4. The analogy was wrong and the first guard benchmark proved
# it: re-thresholding defeats the guard by construction. An ablation row is a
# *different detector* with its own score distribution and deserves its own
# operating point. The guard is not a different detector -- it is the same
# detector with a correction applied *at* an operating point, and re-optimising F1
# afterwards simply lowers the threshold until everything the guard unflagged is
# flagged again.


def _overlapping() -> dict[str, object]:
    """A fixture where re-selecting the threshold demonstrably moves it.

    Faults and real extremes overlap in score, as they do on the real suites, and
    the clean rows sit below both. Damping the extremes at lambda=0.5 shifts the
    F1-optimal point off the ungated one (0.400 -> 0.436), so a tuner that
    re-chooses the threshold and a tuner that holds it give different answers here.
    A fixture where both agree could not tell the two apart, and would pass whether
    or not the fix were present.
    """
    scores: list[float] = []
    faulted: list[bool] = []
    gates: list[float] = []
    for i in range(60):
        scores.append(0.40 + 0.009 * i)
        faulted.append(True)
        gates.append(0.0)
    for i in range(60):
        scores.append(0.35 + 0.009 * i)
        faulted.append(False)
        gates.append(1.0)
    for i in range(400):
        scores.append((0.001 * i) % 0.34)
        faulted.append(False)
        gates.append(0.0)

    rows = len(scores)
    times = pl.Series("time", [START + dt.timedelta(hours=i) for i in range(rows)])
    return {
        "fused": pl.Series("fused", scores, dtype=pl.Float64),
        "truth": pl.Series("truth", faulted),
        "gate": pl.Series("gate", gates, dtype=pl.Float64),
        "times": times,
        "windows": [(START + dt.timedelta(hours=60), START + dt.timedelta(hours=120))],
    }


def test_the_operating_point_does_not_move_with_lambda() -> None:
    """One threshold, chosen ungated on val, used for every candidate (ADR-0032)."""
    from app.eval.baselines import select_threshold

    f = _overlapping()
    ungated = select_threshold(f["fused"], f["truth"])

    choice = tune_lambda(
        [f["fused"]],
        [f["gate"]],
        [f["truth"]],
        [f["times"]],
        [f["windows"]],
        candidates=(0.5,),
    )

    assert choice.threshold == pytest.approx(ungated)
    # The discriminating symptom. Re-choosing the threshold on the damped scores
    # moves the bar UP, onto the faults themselves (0.400 -> 0.436), so recall falls
    # through the floor and the candidate is refused for a reason that has nothing
    # to do with the guard. Held, the faults keep their ungated scores -- their gate
    # is zero, so damping never touched them -- and the candidate is admissible.
    assert choice.refused == ()
    assert choice.recall == pytest.approx(choice.ungated_recall)


def test_a_stronger_guard_cannot_lower_the_bar_to_recover_its_own_flags() -> None:
    """The regression ADR-0032 exists to prevent, on the fixture that can show it.

    Re-selecting the threshold on this fixture at lambda=0.5 gives a *different*
    operating point from the ungated one. Holding it is what lets the guard's
    suppression actually stick; re-choosing lets the detector lower the bar until
    everything it just unflagged is flagged again.
    """
    from app.engine.guard import damp
    from app.eval.baselines import select_threshold

    f = _overlapping()
    ungated = select_threshold(f["fused"], f["truth"])
    re_chosen = select_threshold(damp(f["fused"], f["gate"], lam=0.5), f["truth"])
    assert re_chosen != pytest.approx(ungated), "fixture no longer discriminates"

    choice = tune_lambda(
        [f["fused"]],
        [f["gate"]],
        [f["truth"]],
        [f["times"]],
        [f["windows"]],
        candidates=(0.5,),
    )

    assert choice.threshold == pytest.approx(ungated)
    assert choice.threshold != pytest.approx(re_chosen)
    # Under the old rule this read `(0.5,)`: the guard's own suppression moved the
    # bar onto the faults and the floor then refused the protection.
    assert choice.refused == ()
