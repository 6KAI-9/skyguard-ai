"""Choosing `lambda` -- how strong the extreme-event guard is allowed to be (§11.2).

§11.2: "`lambda` is tuned on val to maximise EEPR subject to a recall floor on the
fault suite. **Both effects must be reported** -- a guard that preserves extremes
by going blind to faults is worthless, and the ablation table (§14.3) is where you
prove it doesn't."

Maximising preservation on its own has a trivial optimum: `lambda = 1` with a
generous gate silences the detector and preserves every extreme there is. The
recall floor is therefore not a safety rail added afterwards -- it is the half of
the objective that makes the other half mean anything, and it is why this module
returns the before *and* the after rather than a single number.

**The operating point is held, not re-chosen per candidate (ADR-0032).** ADR-0031
decision 8 re-thresholded at every `lambda`, by analogy with ADR-0030 decision 4.
The analogy was wrong, and the guard's first benchmark proved it: an ablation row is
a *different detector* with its own score distribution and earns its own operating
point, whereas the guard is the same detector with a correction applied *at* an
operating point. Re-optimising F1 after damping simply lowers the threshold until
everything the guard unflagged is flagged again, so the tuner sees no reason to
apply any protection and returns `lambda = 0`. One threshold, chosen once on the
ungated `val` scores, is used for every candidate and reported with the choice.

**On `val`, never on `test`.** `lambda` is a fitted parameter like any threshold
(ADR-0018 §1), and §9.3 seals `test` precisely so that it cannot be tuned against.

**Over the network, not station by station.** Every metric here pools across
stations by event and by row, never by averaging station rates (ADR-0018 §3): a
station with three extreme windows and a station with three hundred are not two
equal votes, and a `lambda` chosen from a mean of rates would be chosen mostly by
the smallest station. So the inputs are per-station sequences and the measurement
is pooled.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

import polars as pl

from app.engine.guard import damp
from app.eval.baselines import select_threshold
from app.eval.metrics import pointwise_metrics, pool_extreme_preservation

__all__ = [
    "DEFAULT_RECALL_RETENTION",
    "LAMBDA_GRID",
    "LambdaChoice",
    "tune_lambda",
]

#: The strengths searched. A fixed, declared grid rather than a continuous
#: optimiser: `lambda` multiplies a bounded gate, so the response is smooth and
#: twenty-one points resolve it far more finely than the measurement noise on
#: EEPR, and a grid is reproducible and reportable in a way an optimiser's search
#: path is not.
LAMBDA_GRID: tuple[float, ...] = tuple(round(step / 20.0, 2) for step in range(21))

#: The fraction of ungated recall the guard must leave intact.
#:
#: Ninety-five per cent. §11.2 requires "a recall floor" and does not name one, so
#: this is a judgement and is exposed as an argument rather than buried. It is
#: expressed as *retention of the ungated recall* rather than as an absolute
#: recall, because an absolute floor would mean something different on every suite
#: and would silently stop binding the moment the detector improved.
DEFAULT_RECALL_RETENTION = 0.95


@dataclass(frozen=True)
class LambdaChoice:
    """The chosen strength, the operating point it implies, and both effects."""

    lam: float
    threshold: float
    recall: float | None
    preservation_rate: float | None
    ungated_recall: float | None
    ungated_preservation_rate: float | None
    recall_floor: float | None
    recall_retention: float
    candidates: tuple[float, ...]
    refused: tuple[float, ...]


Windows = Sequence[tuple[dt.datetime, dt.datetime]]


def _measure(
    fused: Sequence[pl.Series],
    gate: Sequence[pl.Series],
    truth: Sequence[pl.Series],
    times: Sequence[pl.Series],
    windows: Sequence[Windows],
    lam: float,
    threshold: float,
) -> tuple[float | None, float | None]:
    """One strength's pooled recall and preservation rate, at the held operating point."""
    damped = [damp(scores, gates, lam=lam) for scores, gates in zip(fused, gate, strict=True)]
    pooled_truth = pl.concat(truth)

    flags = [(series.fill_null(0.0) >= threshold).rename("flagged") for series in damped]
    recall = pointwise_metrics(pl.concat(flags), pooled_truth).recall
    preserved = pool_extreme_preservation(
        list(zip(times, flags, windows, strict=True))
    ).preservation_rate
    return recall, preserved


def tune_lambda(
    fused: Sequence[pl.Series],
    gate: Sequence[pl.Series],
    truth: Sequence[pl.Series],
    times: Sequence[pl.Series],
    windows: Sequence[Windows],
    *,
    recall_retention: float = DEFAULT_RECALL_RETENTION,
    candidates: Sequence[float] = LAMBDA_GRID,
) -> LambdaChoice:
    """The strongest guard that still catches the faults, chosen on pooled `val`.

    Args:
        fused: Each station's ungated fused score on the selection suite.
        gate: Each station's gate `G` over the same rows.
        truth: Each station's per-row fault labels.
        times: Each station's per-row timestamps.
        windows: Each station's real-extreme holdout windows.
        recall_retention: The fraction of ungated recall that must survive.
        candidates: The strengths to search; every one is re-thresholded, so each is
            judged at its own best operating point (ADR-0030 decision 4).

    Returns:
        The choice, carrying the ungated baseline beside it so both of §11.2's
        effects can be reported together.

    Raises:
        ValueError: If `candidates` is empty, if no station was given, or if the
            five sequences do not describe the same number of stations.
    """
    if not candidates:
        raise ValueError("tune_lambda: no candidate lambda to choose between")
    counts = {len(fused), len(gate), len(truth), len(times), len(windows)}
    if len(counts) != 1:
        raise ValueError(
            "tune_lambda: fused, gate, truth, times and windows must describe the "
            f"same number of stations, got {sorted(counts)}"
        )
    if not fused:
        raise ValueError("tune_lambda: no station to tune on")

    # One operating point, chosen once on the *ungated* scores and held for every
    # candidate (ADR-0032). See the module docstring: re-choosing it per candidate
    # lets the detector undo the guard.
    threshold = select_threshold(pl.concat(fused), pl.concat(truth))
    ungated_recall, ungated_preserved = _measure(fused, gate, truth, times, windows, 0.0, threshold)
    floor = None if ungated_recall is None else ungated_recall * recall_retention

    best = (0.0, ungated_recall, ungated_preserved)
    refused: list[float] = []
    for lam in sorted(set(candidates)):
        recall, preserved = _measure(fused, gate, truth, times, windows, lam, threshold)
        if floor is not None and (recall is None or recall < floor):
            refused.append(lam)
            continue
        # Strictly greater, so a tie leaves the weaker guard in place: the least
        # intervention that buys the preservation is the one to ship.
        if preserved is not None and (best[2] is None or preserved > best[2]):
            best = (lam, recall, preserved)

    return LambdaChoice(
        lam=best[0],
        threshold=threshold,
        recall=best[1],
        preservation_rate=best[2],
        ungated_recall=ungated_recall,
        ungated_preservation_rate=ungated_preserved,
        recall_floor=floor,
        recall_retention=recall_retention,
        candidates=tuple(sorted(set(candidates))),
        refused=tuple(refused),
    )
