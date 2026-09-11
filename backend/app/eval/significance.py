"""Whether removing a channel causes a significant drop -- the ablation's decision rule.

ROADMAP §14.3 says to cut a channel whose ablation shows it contributes nothing, and
§22 names "significance of ablation deltas" as work in its own right. A difference
in a table is not a contribution: with a few hundred events, two systems can differ
by a handful of detections through nothing but which borderline events fell which
side of a threshold. So a drop is called significant only by a test fixed **before
any ablation number existed** (ADR-0030):

* **Event detection rate** and **extreme-event preservation** are paired binary
  outcomes -- the same event, detected (or preserved) by the full system and by the
  reduced one. McNemar's exact test is the published paired test for exactly that:
  only the discordant events carry information, and under "no drop" each is a fair
  coin. One-sided, because the question is a drop.
* **Precision** is a ratio over rows, and rows are not independent: a fault, a
  frozen run or a stretch of weather flags many neighbours together. So the
  difference is bootstrapped over **station-week blocks**, resampled with
  replacement and paired -- both systems see the same resampled blocks.

`ALPHA` is one-sided per metric, with **no multiplicity correction**. That is the
deliberately conservative direction for a removal decision: correcting across three
metrics would make each drop *harder* to call significant, and so make a channel
*easier* to declare dead weight.

**What "not significant" does not mean.** A test that fails to reject is not
evidence of equivalence; with few discordant events it has little power. The
counts, the confidence interval and the p-value are therefore always reported
beside the verdict, so a reader can see how much the verdict rests on.
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import polars as pl

from app.eval.metrics import event_metrics, extreme_preservation

__all__ = [
    "ALPHA",
    "BOOTSTRAP_RESAMPLES",
    "BootstrapResult",
    "McNemarResult",
    "event_outcomes",
    "extreme_outcomes",
    "mcnemar_drop",
    "precision_drop_bootstrap",
    "week_blocks",
]

#: One-sided significance level per metric. The conventional five per cent,
#: chosen before any ablation was run.
ALPHA = 0.05

#: Bootstrap resamples for the precision difference. Ten thousand puts the
#: Monte-Carlo error of a p-value near `ALPHA` well below a tenth of `ALPHA`.
BOOTSTRAP_RESAMPLES = 10_000

#: Blocks for the precision bootstrap: long enough that the longest §9.1 fault
#: windows and multi-day weather rarely straddle two blocks, short enough that a
#: four-year suite still gives hundreds of blocks per station.
_BLOCK = dt.timedelta(days=7)

_BATCH = 500

BoolArray = npt.NDArray[np.bool_]
IntArray = npt.NDArray[np.int64]


@dataclass(frozen=True)
class McNemarResult:
    """A paired binary comparison. `full_only` favours keeping the channel."""

    pairs: int
    full_only: int
    reduced_only: int
    p_value: float
    significant: bool


@dataclass(frozen=True)
class BootstrapResult:
    """`delta = precision(full) - precision(reduced)`, positive when removal hurts."""

    delta: float
    low: float
    high: float
    p_value: float
    resamples: int
    significant: bool


def mcnemar_drop(full: Sequence[bool], reduced: Sequence[bool]) -> McNemarResult:
    """McNemar's exact one-sided test for "removing the channel lowers the rate".

    `p = P(X ≥ full_only)` for `X ~ Binomial(full_only + reduced_only, 1/2)`,
    computed exactly in integers. With no discordant pair there is no evidence
    of a drop at all, and `p = 1`.
    """
    if len(full) != len(reduced):
        raise ValueError(
            f"mcnemar_drop: every event needs a pair of outcomes; got {len(full)} and {len(reduced)}"
        )
    full_only = sum(1 for kept, removed in zip(full, reduced, strict=True) if kept and not removed)
    reduced_only = sum(
        1 for kept, removed in zip(full, reduced, strict=True) if removed and not kept
    )
    discordant = full_only + reduced_only
    tail = sum(math.comb(discordant, k) for k in range(full_only, discordant + 1))
    p_value = tail / 2**discordant
    return McNemarResult(
        pairs=len(full),
        full_only=full_only,
        reduced_only=reduced_only,
        p_value=p_value,
        significant=p_value < ALPHA,
    )


def event_outcomes(parts: Sequence[tuple[pl.Series, pl.Series, pl.DataFrame]]) -> list[bool]:
    """Detected or not, per labelled event, in station then label order.

    Each event is scored through `metrics.event_metrics` itself, one label at a
    time, so the paired outcomes are produced by the same code as the headline
    detection rate and cannot disagree with it.
    """
    outcomes: list[bool] = []
    for times, flagged, labels in parts:
        for index in range(labels.height):
            outcomes.append(event_metrics(times, flagged, labels.slice(index, 1)).detected == 1)
    return outcomes


def extreme_outcomes(
    parts: Sequence[tuple[pl.Series, pl.Series, Sequence[tuple[dt.datetime, dt.datetime]]]],
) -> list[bool]:
    """Preserved or not, per real-extreme window, through `metrics.extreme_preservation`."""
    outcomes: list[bool] = []
    for times, flagged, windows in parts:
        for window in windows:
            outcomes.append(extreme_preservation(times, flagged, [window]).preserved == 1)
    return outcomes


def week_blocks(times_per_station: Sequence[pl.Series]) -> IntArray:
    """A block id per row: consecutive seven-day blocks from each station's first row.

    Stations never share a block, so the concatenated ids line up with pooled rows.
    """
    ids: list[IntArray] = []
    offset = 0
    for times in times_per_station:
        if times.len() == 0:
            continue
        start = times.min()
        elapsed = (times - start).dt.total_seconds().to_numpy()
        weeks = np.floor(np.asarray(elapsed, dtype=np.float64) / _BLOCK.total_seconds())
        station = weeks.astype(np.int64) + offset
        ids.append(station)
        offset = int(station.max()) + 1
    return np.concatenate(ids) if ids else np.empty(0, dtype=np.int64)


def precision_drop_bootstrap(
    full: BoolArray,
    reduced: BoolArray,
    truth: BoolArray,
    blocks: IntArray,
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int,
) -> BootstrapResult:
    """Paired block bootstrap of the precision difference.

    The one-sided p-value is `(1 + #{resamples with delta ≤ 0}) / (1 + resamples)`,
    the standard Monte-Carlo estimate that never reports zero. A resample in which
    either system flags nothing has no precision; it is counted as *no* drop, the
    conservative side. The interval is the two-sided 95 per cent percentile interval.

    Raises:
        ValueError: If lengths disagree, or either system flags nothing at all.
    """
    full, reduced, truth = (np.asarray(a, dtype=np.bool_) for a in (full, reduced, truth))
    if not (full.size == reduced.size == truth.size == blocks.size):
        raise ValueError("precision_drop_bootstrap: flags, truth and blocks must share one length")

    _, block_index = np.unique(blocks, return_inverse=True)
    count = int(block_index.max()) + 1 if block_index.size else 0
    tp_full = np.bincount(block_index, weights=full & truth, minlength=count)
    fp_full = np.bincount(block_index, weights=full & ~truth, minlength=count)
    tp_reduced = np.bincount(block_index, weights=reduced & truth, minlength=count)
    fp_reduced = np.bincount(block_index, weights=reduced & ~truth, minlength=count)

    observed = _precision(tp_full.sum(), fp_full.sum()) - _precision(
        tp_reduced.sum(), fp_reduced.sum()
    )
    if not math.isfinite(observed):
        raise ValueError("precision_drop_bootstrap: a system that flags nothing has no precision")

    rng = np.random.default_rng(seed)
    deltas = np.empty(resamples, dtype=np.float64)
    for start in range(0, resamples, _BATCH):
        size = min(_BATCH, resamples - start)
        draw = rng.integers(0, count, size=(size, count))
        with np.errstate(invalid="ignore", divide="ignore"):
            full_tp, full_fp = tp_full[draw].sum(axis=1), fp_full[draw].sum(axis=1)
            red_tp, red_fp = tp_reduced[draw].sum(axis=1), fp_reduced[draw].sum(axis=1)
            deltas[start : start + size] = full_tp / (full_tp + full_fp) - red_tp / (
                red_tp + red_fp
            )

    finite = deltas[np.isfinite(deltas)]
    not_a_drop = int(np.count_nonzero(~(deltas > 0.0)))
    p_value = (1 + not_a_drop) / (1 + resamples)
    low, high = (
        (float(np.quantile(finite, 0.025)), float(np.quantile(finite, 0.975)))
        if finite.size
        else (math.nan, math.nan)
    )
    return BootstrapResult(
        delta=float(observed),
        low=low,
        high=high,
        p_value=p_value,
        resamples=resamples,
        significant=p_value < ALPHA,
    )


def _precision(true_positives: float, false_positives: float) -> float:
    flagged = true_positives + false_positives
    return math.nan if flagged <= 0 else float(true_positives) / float(flagged)
