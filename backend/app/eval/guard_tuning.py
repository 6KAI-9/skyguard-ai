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

**On `val`, never on `test`.** `lambda` is a fitted parameter like any threshold
(ADR-0018 §1), and §9.3 seals `test` precisely so that it cannot be tuned against.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass

import polars as pl

from app.engine.guard import damp
from app.eval.baselines import select_threshold
from app.eval.metrics import extreme_preservation, pointwise_metrics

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


def _measure(
    fused: pl.Series,
    gate: pl.Series,
    truth: pl.Series,
    times: pl.Series,
    windows: Sequence[tuple[dt.datetime, dt.datetime]],
    lam: float,
) -> tuple[float, float | None, float | None]:
    """One strength's operating point, recall and preservation rate."""
    damped = damp(fused, gate, lam=lam)
    threshold = select_threshold(damped, truth)
    flagged = (damped.fill_null(0.0) >= threshold).rename("flagged")
    recall = pointwise_metrics(flagged, truth).recall
    preserved = extreme_preservation(times, flagged, windows).preservation_rate
    return threshold, recall, preserved


def tune_lambda(
    fused: pl.Series,
    gate: pl.Series,
    truth: pl.Series,
    times: pl.Series,
    windows: Sequence[tuple[dt.datetime, dt.datetime]],
    *,
    recall_retention: float = DEFAULT_RECALL_RETENTION,
    candidates: Sequence[float] = LAMBDA_GRID,
) -> LambdaChoice:
    """The strongest guard that still catches the faults, chosen on `val`.

    Args:
        fused: The ungated fused score on the selection suite.
        gate: The guard's gate `G` over the same rows.
        truth: Per-row fault labels.
        times: Per-row timestamps, for the holdout windows.
        windows: One station's real-extreme holdout windows.
        recall_retention: The fraction of ungated recall that must survive.
        candidates: The strengths to search; every one is re-thresholded, so each
            is judged at its own best operating point (ADR-0030 decision 4).

    Returns:
        The choice, carrying the ungated baseline beside it so both of §11.2's
        effects can be reported together.

    Raises:
        ValueError: If `candidates` is empty -- there would be nothing to choose.
    """
    if not candidates:
        raise ValueError("tune_lambda: no candidate lambda to choose between")

    ungated_threshold, ungated_recall, ungated_preserved = _measure(
        fused, gate, truth, times, windows, 0.0
    )
    floor = None if ungated_recall is None else ungated_recall * recall_retention

    best = (0.0, ungated_threshold, ungated_recall, ungated_preserved)
    refused: list[float] = []
    for lam in sorted(set(candidates)):
        threshold, recall, preserved = _measure(fused, gate, truth, times, windows, lam)
        if floor is not None and (recall is None or recall < floor):
            refused.append(lam)
            continue
        # Strictly greater, so a tie leaves the weaker guard in place: the least
        # intervention that buys the preservation is the one to ship.
        if preserved is not None and (best[3] is None or preserved > best[3]):
            best = (lam, threshold, recall, preserved)

    return LambdaChoice(
        lam=best[0],
        threshold=best[1],
        recall=best[2],
        preservation_rate=best[3],
        ungated_recall=ungated_recall,
        ungated_preservation_rate=ungated_preserved,
        recall_floor=floor,
        recall_retention=recall_retention,
        candidates=tuple(sorted(set(candidates))),
        refused=tuple(refused),
    )
