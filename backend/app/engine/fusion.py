"""The fusion -- five bounded channel scores into one anomaly score (ROADMAP §11.1).

§11.1 asks for two variants and for both to be reported, "and let the numbers
pick the winner":

* **Fixed weights**, the transparent baseline: `F = 0.20·s_A + 0.20·s_B + 0.25·s_C
  + 0.25·s_D + 0.10·s_E`. Linear in bounded scores, so `F ∈ [0, 1]` and each
  channel's contribution `wᵢ·sᵢ / Σ wⱼ·sⱼ` is an exact decomposition (§11.3,
  ADR-0006). PROP-03 asserts both.
* **Learned**, the recommended primary: `P(fault) = sigmoid(β₀ + Σ βᵢ·sᵢ)`, a logistic
  regression fitted on the `val` labels.

Both run over **any subset of channels**, because §14.3's ablation rows each remove
one. An ablated channel is never read. For the fixed weights the remaining weights
are **renormalised** to sum to one: dropping a term without renormalising would cap
the ablated system's score below one and move every operating point for a reason
that has nothing to do with the channel removed.

**Silence is not evidence.** A channel returns `None` for a row it could not score
(ADR-0016 §3). In both variants a silent channel enters as zero -- no evidence for
a fault -- and only a row on which *every* included channel is silent is itself
unscored. Zero rather than renormalising per row, because a per-row renormalisation
would let one surviving channel speak with the whole system's weight on exactly
the rows where the others had nothing to say, and would make `F` on neighbouring
rows incomparable. ADR-0030 records the choice.

The output is an **anomaly score**, not a probability, until §11.1's isotonic
calibration exists; the learned variant's `sigmoid(·)` is a probability only in the
logistic model's own sense.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
import numpy.typing as npt
import polars as pl
from sklearn.linear_model import LogisticRegression

from app.schemas.common import EvidenceChannel

__all__ = [
    "FIXED_CHANNELS",
    "FIXED_WEIGHTS",
    "LearnedFusion",
    "contributions",
    "fixed_weight_fusion",
]

#: §11.1's blueprint weights, verbatim. A starting point the roadmap names, not a
#: tuned vector -- tuning belongs to the learned variant, on `val`.
FIXED_WEIGHTS: Mapping[EvidenceChannel, float] = {
    EvidenceChannel.STATISTICAL: 0.20,
    EvidenceChannel.ISOLATION: 0.20,
    EvidenceChannel.TEMPORAL: 0.25,
    EvidenceChannel.COHERENCE: 0.25,
    EvidenceChannel.PERSISTENCE: 0.10,
}

#: The fixed variant's channels: §11.1's blueprint five. Channel F (ADR-0088) is fused only by
#: the learned variant -- a sixth blueprint weight would be a judgement with nothing behind it.
FIXED_CHANNELS: tuple[EvidenceChannel, ...] = tuple(FIXED_WEIGHTS)

#: The logistic regression's iteration ceiling. Raised from sklearn's 100 so that a
#: poorly scaled suite fails to converge loudly rather than never; five bounded
#: features over hundreds of thousands of rows converge long before it. Not a
#: tuning knob: it changes nothing about a fit that has converged.
_MAX_ITERATIONS = 1000

FloatMatrix = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]


def fixed_weight_fusion(
    scores: Mapping[EvidenceChannel, pl.Series],
    *,
    channels: Sequence[EvidenceChannel] | None = None,
    weights: Mapping[EvidenceChannel, float] = FIXED_WEIGHTS,
) -> pl.Series:
    """`Σ wᵢ·sᵢ / Σ wᵢ` over `channels`, with silent scores as zero evidence.

    Args:
        scores: Each channel's per-row score in `[0, 1]`, `None` where unscored.
        channels: The channels fused, in order; all of `weights` when omitted. A
            channel not listed is never read.
        weights: Non-negative weight per channel.

    Raises:
        ValueError: If a listed channel has no scores, or lengths disagree.
    """
    chosen = tuple(weights) if channels is None else tuple(channels)
    values, silent = _matrix(scores, chosen)
    total, weight_sum = _weighted_total(values, chosen, weights)
    fused = total / weight_sum
    return _with_silence("fused", fused, silent)


def contributions(
    scores: Mapping[EvidenceChannel, pl.Series],
    *,
    channels: Sequence[EvidenceChannel] | None = None,
    weights: Mapping[EvidenceChannel, float] = FIXED_WEIGHTS,
) -> dict[EvidenceChannel, pl.Series]:
    """§11.3's exact decomposition: `wᵢ·sᵢ / Σ wⱼ·sⱼ` per channel, per row.

    `None` on a row whose fused score is zero or unscored -- there is nothing to
    decompose, and an equal split would invent an explanation.
    """
    chosen = tuple(weights) if channels is None else tuple(channels)
    values, silent = _matrix(scores, chosen)
    total, _ = _weighted_total(values, chosen, weights)
    undefined = silent | (total <= 0.0)
    safe_total = np.where(undefined, 1.0, total)

    return {
        channel: _with_silence(
            channel.value, weights[channel] * values[:, index] / safe_total, undefined
        )
        for index, channel in enumerate(chosen)
    }


def learned_contributions(
    scores: Mapping[EvidenceChannel, pl.Series],
    *,
    coefficients: Mapping[EvidenceChannel, float],
) -> dict[EvidenceChannel, pl.Series]:
    """§11.3's decomposition for the learned fusion: `|βᵢ·sᵢ| / Σ|βⱼ·sⱼ|` per row.

    **Why magnitudes rather than §11.3's literal formula.** `wᵢ·sᵢ / Σ wⱼ·sⱼ`
    assumes non-negative weights, which the fixed vector supplies and a fitted
    logistic regression does not: a channel that is informative *against* the
    fault verdict earns a negative `β`. A signed denominator can then approach
    zero, and individual shares can leave `[0, 1]` entirely — which the frozen
    contract forbids, since it pins every share to `[0, 1]` summing to one.

    Normalising the magnitudes keeps the decomposition inside the contract and
    keeps it a decomposition *of the score actually displayed*, which the
    fixed-weight alternative would not be: ADR-0030 measured that vector as
    mispriced, and explaining a learned score with blueprint weights would hand
    a judge two numbers that disagree.

    **What it costs, and where that cost is paid.** The *direction* of a
    suppressing channel is not expressible in a non-negative share. It is not
    discarded — `opposing_channels` carries it, and §11.3's narrative is where
    it is said out loud.

    Args:
        scores: Each channel's score series.
        coefficients: The fitted `βᵢ`, as `LearnedFusion.coefficients` reports
            them. The intercept plays no part: it is a property of the row's
            baseline odds, not of any channel, so attributing it to one would
            be inventing evidence.

    Returns:
        A share per channel per row, `None` where there is nothing to decompose
        — every channel silent, or every term exactly zero. An even split there
        would invent an explanation, which is the rule `contributions` already
        follows.
    """
    chosen = tuple(coefficients)
    values, silent = _matrix(scores, chosen)

    terms = np.abs(values * np.array([coefficients[channel] for channel in chosen]))
    total = terms.sum(axis=1)
    undefined = silent | (total <= 0.0)
    safe_total = np.where(undefined, 1.0, total)

    return {
        channel: _with_silence(channel.value, terms[:, index] / safe_total, undefined)
        for index, channel in enumerate(chosen)
    }


def opposing_channels(coefficients: Mapping[EvidenceChannel, float]) -> frozenset[EvidenceChannel]:
    """The channels whose evidence argues *against* a fault, by the sign of `βᵢ`.

    This is the information `learned_contributions` cannot put in a non-negative
    share. A channel here is one where a *higher* score makes the fitted model
    *less* confident of a fault, so presenting its share as support would invert
    its meaning for whoever reads the panel.
    """
    return frozenset(channel for channel, beta in coefficients.items() if beta < 0.0)


class LearnedFusion:
    """§11.1's learned variant: `sigmoid(β₀ + Σ βᵢ·sᵢ)` fitted on labelled `val` rows."""

    def __init__(self, *, channels: Sequence[EvidenceChannel]) -> None:
        if not channels:
            raise ValueError("LearnedFusion needs at least one channel")
        self._channels = tuple(channels)
        self._model: Any = None

    @property
    def channels(self) -> tuple[EvidenceChannel, ...]:
        return self._channels

    @property
    def coefficients(self) -> dict[EvidenceChannel, float]:
        """`βᵢ` per channel -- the learned weights §11.1 says to report."""
        model = self._fitted()
        return {
            channel: float(model.coef_[0][index]) for index, channel in enumerate(self._channels)
        }

    @property
    def intercept(self) -> float:
        return float(self._fitted().intercept_[0])

    def fit(self, scores: Mapping[EvidenceChannel, pl.Series], truth: pl.Series) -> None:
        """Fit on the rows where some channel spoke and the label is known.

        Raises:
            ValueError: If those rows do not contain both clean and faulted examples.
        """
        values, silent = _matrix(scores, self._channels)
        if truth.len() != values.shape[0]:
            raise ValueError(
                f"LearnedFusion.fit: truth has length {truth.len()}, the scores {values.shape[0]}"
            )
        labels = truth.cast(pl.Boolean)
        usable = ~silent & ~np.asarray(labels.is_null().to_numpy(), dtype=np.bool_)
        target = np.asarray(labels.fill_null(value=False).to_numpy(), dtype=np.bool_)[usable]
        if target.size == 0 or bool(target.all()) or not bool(target.any()):
            raise ValueError(
                "LearnedFusion.fit needs both clean and faulted rows among the scored "
                "ones; a regression shown a single class learns nothing about faults."
            )
        self._model = LogisticRegression(max_iter=_MAX_ITERATIONS).fit(values[usable], target)

    def score(self, scores: Mapping[EvidenceChannel, pl.Series]) -> pl.Series:
        """The fitted model's fault probability per row; `None` where all are silent."""
        model = self._fitted()
        values, silent = _matrix(scores, self._channels)
        probability = np.asarray(model.predict_proba(values)[:, 1], dtype=np.float64)
        return _with_silence("fused", probability, silent)

    def _fitted(self) -> Any:
        if self._model is None:
            raise RuntimeError("LearnedFusion has not been fitted. Call fit() on val first.")
        return self._model


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _matrix(
    scores: Mapping[EvidenceChannel, pl.Series], channels: Sequence[EvidenceChannel]
) -> tuple[FloatMatrix, BoolArray]:
    """Rows x channels with silence as zero, and the rows on which all were silent."""
    missing = [channel.value for channel in channels if channel not in scores]
    if missing:
        raise ValueError(f"fusion: no scores for channel(s) {missing}")
    lengths = {scores[channel].len() for channel in channels}
    if len(lengths) != 1:
        raise ValueError(f"fusion: every channel's scores must share one length, got {lengths}")

    raw = np.column_stack(
        [
            np.asarray(scores[channel].cast(pl.Float64).to_numpy(), dtype=np.float64)
            for channel in channels
        ]
    )
    unscored = ~np.isfinite(raw)
    return np.where(unscored, 0.0, raw), np.asarray(unscored.all(axis=1), dtype=np.bool_)


def _weighted_total(
    values: FloatMatrix,
    channels: Sequence[EvidenceChannel],
    weights: Mapping[EvidenceChannel, float],
) -> tuple[FloatMatrix, float]:
    """`Σ wᵢ·sᵢ` and `Σ wᵢ`, accumulated in the same order.

    The same order is what keeps `F ≤ 1` exact in floating point: each `wᵢ·sᵢ ≤ wᵢ`
    for `sᵢ ≤ 1`, and rounding is monotone, so the running totals can never cross.
    """
    total = np.zeros(values.shape[0], dtype=np.float64)
    weight_sum = 0.0
    for index, channel in enumerate(channels):
        weight = float(weights[channel])
        if weight < 0.0:
            raise ValueError(f"fusion: weight for {channel.value} is negative ({weight})")
        total = total + weight * values[:, index]
        weight_sum += weight
    if weight_sum <= 0.0:
        raise ValueError("fusion: the included channels' weights sum to zero")
    return total, weight_sum


def _with_silence(name: str, values: FloatMatrix, silent: BoolArray) -> pl.Series:
    return pl.Series(
        name,
        [None if skip else float(value) for skip, value in zip(silent, values, strict=True)],
        dtype=pl.Float64,
    )
