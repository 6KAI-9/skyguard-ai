"""Tests for the fusion (ROADMAP §11.1) -- both variants, and the ablation they serve.

§11.1 fixes two variants and asks for both: **fixed weights** `0.20·s_A + 0.20·s_B +
0.25·s_C + 0.25·s_D + 0.10·s_E`, and a **learned** logistic regression on the five
scores fitted on `val`. §14.3's ablation rows remove one channel at a time, so both
variants must run over any subset of channels. Every expected value below is
computed by hand from the published weights.
"""

from __future__ import annotations

import math

import numpy as np
import polars as pl
import pytest

from app.engine.fusion import (
    LearnedFusion,
    contributions,
    fixed_weight_fusion,
    learned_contributions,
    opposing_channels,
)
from app.schemas.common import EvidenceChannel

A = EvidenceChannel.STATISTICAL
B = EvidenceChannel.ISOLATION
C = EvidenceChannel.TEMPORAL
D = EvidenceChannel.COHERENCE
E = EvidenceChannel.PERSISTENCE
WITHOUT_B = (A, C, D, E)


def _scores(**columns: list[float | None]) -> dict[EvidenceChannel, pl.Series]:
    """Scores keyed by channel; any channel not given is zero on every row."""
    rows = len(next(iter(columns.values())))
    names = {"a": A, "b": B, "c": C, "d": D, "e": E}
    return {
        channel: pl.Series(key, columns.get(key, [0.0] * rows), dtype=pl.Float64)
        for key, channel in names.items()
    }


# ---------------------------------------------------------------------------
# fixed weights
# ---------------------------------------------------------------------------


def test_fixed_weights_are_the_published_linear_combination() -> None:
    """`0.20·1 = 0.20`; all ones sum the weights to exactly one; `0.20·0.5 + 0.25·1 = 0.35`."""
    fused = fixed_weight_fusion(
        _scores(
            a=[1.0, 1.0, 0.5],
            b=[0.0, 1.0, 0.0],
            c=[0.0, 1.0, 1.0],
            d=[0.0, 1.0, 0.0],
            e=[0.0, 1.0, 0.0],
        )
    )

    assert fused.to_list() == pytest.approx([0.20, 1.0, 0.35])


def test_an_ablated_channel_is_removed_and_the_rest_renormalised() -> None:
    """Without B the remaining weights sum to 0.80, so `s_A = 1` alone fuses to
    `0.20 / 0.80 = 0.25`, and all ones still fuse to exactly one -- the score stays in
    `[0, 1]` and keeps its meaning. Break caught: dropping a channel's term without
    renormalising, which would silently cap the ablated system's score at 0.80."""
    scores = _scores(a=[1.0, 1.0], b=[1.0, 1.0], c=[0.0, 1.0], d=[0.0, 1.0], e=[0.0, 1.0])

    fused = fixed_weight_fusion(scores, channels=WITHOUT_B)

    assert fused.to_list() == pytest.approx([0.25, 1.0])


def test_an_ablated_channel_is_never_read() -> None:
    """The ablation must not see B at all: absent from the mapping, it cannot raise."""
    scores = _scores(a=[1.0])
    del scores[B]

    assert fixed_weight_fusion(scores, channels=WITHOUT_B).to_list() == pytest.approx([0.25])


def test_a_silent_channel_contributes_nothing_and_silence_everywhere_is_silence() -> None:
    """A `None` score is "not scored" (ADR-0016 §3). It adds no evidence: row 0 fuses
    to `0.25·1 = 0.25` with A silent. Only a row on which every channel is silent is
    itself unscored -- a fused zero there would credit a rejection nobody made."""
    fused = fixed_weight_fusion(
        _scores(a=[None, None], b=[0.0, None], c=[1.0, None], d=[0.0, None], e=[0.0, None])
    )

    assert fused[0] == pytest.approx(0.25)
    assert fused[1] is None


def test_a_channel_missing_from_the_scores_raises() -> None:
    scores = _scores(a=[1.0])
    del scores[D]

    with pytest.raises(ValueError, match="coherence"):
        fixed_weight_fusion(scores)


def test_scores_of_unequal_length_raise() -> None:
    scores = _scores(a=[1.0, 1.0])
    scores[E] = pl.Series("e", [0.0], dtype=pl.Float64)

    with pytest.raises(ValueError, match="length"):
        fixed_weight_fusion(scores)


def test_contributions_are_each_weighted_term_over_the_fused_total() -> None:
    """§11.3's exact decomposition. `s_A = s_D = 1`: the total is `0.20 + 0.25 = 0.45`,
    so A contributes `0.20 / 0.45` and D `0.25 / 0.45`, and together they are one. A
    row whose fused score is zero has nothing to decompose and is `None`."""
    shares = contributions(_scores(a=[1.0, 0.0], d=[1.0, 0.0]))

    assert shares[A][0] == pytest.approx(0.20 / 0.45)
    assert shares[D][0] == pytest.approx(0.25 / 0.45)
    assert shares[B][0] == pytest.approx(0.0)
    assert all(shares[channel][1] is None for channel in shares)


# ---------------------------------------------------------------------------
# learned
# ---------------------------------------------------------------------------


def _separable(rows: int = 400) -> tuple[dict[EvidenceChannel, pl.Series], pl.Series]:
    """Faults are exactly the rows where coherence fires; the other channels are noise."""
    rng = np.random.default_rng(20260911)
    truth = rng.random(rows) < 0.2
    coherence = np.where(truth, rng.uniform(0.7, 1.0, rows), rng.uniform(0.0, 0.3, rows))
    scores = {
        channel: pl.Series(channel.value, rng.uniform(0.0, 1.0, rows), dtype=pl.Float64)
        for channel in (A, B, C, E)
    }
    scores[D] = pl.Series("d", coherence, dtype=pl.Float64)
    return scores, pl.Series("truth", truth, dtype=pl.Boolean)


def test_the_learned_fusion_weights_the_channel_that_carries_the_evidence() -> None:
    scores, truth = _separable()
    fusion = LearnedFusion(channels=(A, B, C, D, E))
    fusion.fit(scores, truth)

    weights = fusion.coefficients
    assert weights[D] > 0.0
    assert weights[D] == max(weights.values())


def test_the_learned_score_is_the_logistic_of_the_linear_predictor_with_silence_as_zero() -> None:
    """`sigmoid(β₀ + Σ βᵢ·sᵢ)`, computed by hand from the fitted coefficients, with a silent
    channel entering as zero evidence -- the same stance the fixed weights take."""
    scores, truth = _separable()
    fusion = LearnedFusion(channels=(A, B, C, D, E))
    fusion.fit(scores, truth)

    probe = _scores(a=[0.4], b=[None], c=[0.9], d=[0.1], e=[0.0])
    linear = fusion.intercept + sum(
        fusion.coefficients[channel] * value
        for channel, value in ((A, 0.4), (C, 0.9), (D, 0.1), (E, 0.0))
    )

    assert fusion.score(probe)[0] == pytest.approx(1.0 / (1.0 + math.exp(-linear)))


def test_the_learned_fusion_over_an_ablated_set_never_reads_the_removed_channel() -> None:
    scores, truth = _separable()
    del scores[B]
    fusion = LearnedFusion(channels=WITHOUT_B)
    fusion.fit(scores, truth)

    assert set(fusion.coefficients) == set(WITHOUT_B)
    output = fusion.score(scores)
    assert output.len() == truth.len()
    assert bool(((output >= 0.0) & (output <= 1.0)).all())


def test_the_learned_fusion_is_unscored_where_every_channel_is_silent() -> None:
    scores, truth = _separable()
    fusion = LearnedFusion(channels=(A, B, C, D, E))
    fusion.fit(scores, truth)

    assert fusion.score(_scores(a=[None], b=[None], c=[None], d=[None], e=[None]))[0] is None


def test_fitting_on_a_single_class_raises() -> None:
    """A regression shown only clean rows learns nothing about faults, and sklearn's
    own error names neither the problem nor the suite it came from."""
    scores, _ = _separable()
    with pytest.raises(ValueError, match="both"):
        LearnedFusion(channels=(A, B, C, D, E)).fit(scores, pl.Series([False] * 400))


def test_scoring_before_fitting_raises() -> None:
    with pytest.raises(RuntimeError, match="not been fitted"):
        LearnedFusion(channels=(A, B, C, D, E)).score(_scores(a=[0.5]))


# ---------------------------------------------------------------------------
# decomposing the learned fusion (§11.3, ADR-0036 decision 6)
# ---------------------------------------------------------------------------


def test_learned_contributions_are_the_normalised_magnitudes_of_the_logit_terms() -> None:
    """`|β_i·s_i| / Σ|β_j·s_j|`, hand-computed.

    §11.3's published formula is `w_i·s_i / Σ w_j·s_j`, which silently assumes
    non-negative weights. The learned fusion does not supply those — it is a
    logistic regression, and a channel that is informative *against* the fault
    verdict gets a negative coefficient. Dividing by a sum of mixed signs can
    produce shares outside `[0, 1]`, or blow up when the signed total is near
    zero, and the frozen contract pins every share to `[0, 1]` summing to one.

    So the magnitudes are normalised instead. With `β = {A: 2, B: -1}` and
    `s = {A: 0.5, B: 0.5}`: the terms are `1.0` and `0.5`, totalling `1.5`, so
    the shares are exactly `2/3` and `1/3`.
    """
    shares = learned_contributions(
        _scores(a=[0.5], b=[0.5]),
        coefficients={A: 2.0, B: -1.0},
    )

    assert shares[A][0] == pytest.approx(2.0 / 3.0)
    assert shares[B][0] == pytest.approx(1.0 / 3.0)
    assert math.isclose(math.fsum(series[0] for series in shares.values()), 1.0)


def test_a_negative_coefficient_still_yields_a_share_inside_the_contract() -> None:
    """The share is a magnitude, so it never goes negative — the contract holds.

    This is the price the decomposition pays: the *direction* of a suppressing
    channel is not expressible in the frozen `weight` field, so it is carried
    separately by `opposing_channels` rather than lost.
    """
    shares = learned_contributions(_scores(a=[0.2], b=[0.9]), coefficients={A: 1.0, B: -4.0})

    assert all(0.0 <= series[0] <= 1.0 for series in shares.values())
    assert shares[B][0] > shares[A][0], "the suppressor dominates this row's magnitude"


def test_opposing_channels_names_exactly_the_negative_coefficients() -> None:
    """Which channels argue *against* the verdict — the sign the share cannot carry."""
    assert opposing_channels({A: 2.0, B: -1.0, C: 0.0, D: -0.5}) == frozenset({B, D})


def test_a_row_with_nothing_to_decompose_is_none_rather_than_an_even_split() -> None:
    """Same rule `contributions` already follows: an even split invents an explanation."""
    shares = learned_contributions(_scores(a=[0.0], b=[0.0]), coefficients={A: 2.0, B: -1.0})

    assert shares[A][0] is None
    assert shares[B][0] is None


def test_a_silent_row_is_not_decomposed() -> None:
    shares = learned_contributions(_scores(a=[None], b=[None]), coefficients={A: 2.0, B: -1.0})

    assert shares[A][0] is None
    assert shares[B][0] is None
