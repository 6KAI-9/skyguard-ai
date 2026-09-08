"""Tests for the channel contract (ROADMAP §10.4, §10.5, §11.1).

The contract exists because of one structural fact recorded in ADR-0006: the
fusion is **linear in five bounded scores**, which is what makes the XAI
decomposition exact and free rather than approximate and slow. That linearity is
load-bearing for the whole explainability claim, and it only holds if every
channel really does emit a number in `[0, 1]`. A channel that can return
1.0000001 breaks the guard's multiplicative gate and the exact decomposition at
the same time, and it does so silently.

So boundedness is enforced **structurally** here -- `ChannelOutput` refuses to be
constructed out of range -- rather than left as a convention five separate
modules are each trusted to honour.

The two normalisers are shared for the same reason. §10.4 scales `|Δe|` against a
clean-data percentile and §10.5 ranks Isolation Forest scores against the
training distribution; both are "unbounded evidence becomes a bounded score", and
doing that once means it is proven once.

Every expected value below is hand-computed. `saturate(x, scale) = x / (x +
scale)`, so `saturate(1, 1) = 0.5` and `saturate(3, 1) = 0.75` are arithmetic,
not observations copied out of a run.
"""

from __future__ import annotations

import math

import polars as pl
import pytest

from app.engine.channels.base import (
    ChannelOutput,
    combine_max,
    rank_against,
    saturate,
)
from app.schemas.common import EvidenceChannel


def _series(values: list[float | None]) -> pl.Series:
    return pl.Series("v", values, dtype=pl.Float64)


# ---------------------------------------------------------------------------
# saturate -- unbounded magnitude to a bounded score
# ---------------------------------------------------------------------------


def test_saturate_maps_zero_evidence_to_zero() -> None:
    """No deviation is no evidence. The bottom of the range must be reachable."""
    assert saturate(_series([0.0]), scale=1.0).to_list() == [0.0]


def test_saturate_maps_the_scale_itself_to_one_half() -> None:
    """The scale is the half-way point, which is what makes it interpretable.

    `x / (x + scale)` at `x == scale` is `scale / 2·scale`. A channel tuned so
    its 99.9th clean percentile is the scale therefore says "0.5" at the edge of
    what it has ever seen while clean, and climbs from there.
    """
    assert saturate(_series([2.0]), scale=2.0).to_list() == [0.5]


def test_saturate_is_hand_computable_across_the_range() -> None:
    """`1/(1+1)`, `3/(3+1)`, `9/(9+1)` -- arithmetic, not a captured run."""
    scored = saturate(_series([1.0, 3.0, 9.0]), scale=1.0).to_list()
    assert scored == [0.5, 0.75, 0.9]


def test_saturate_is_strictly_increasing() -> None:
    """Ordering must survive normalisation.

    Clipping at the scale would tie every extreme fault at exactly 1.0, and
    those ties flatten the top of the PR curve -- precisely the region where a
    detector is judged. A saturating map keeps every pair ordered.
    """
    scored = saturate(_series([0.5, 1.0, 100.0, 1000.0]), scale=1.0).to_list()
    assert scored == sorted(scored)
    assert len(set(scored)) == 4


def test_saturate_stays_below_one_across_every_realistic_magnitude() -> None:
    """`x/(x+scale) < 1` in exact arithmetic -- and in floats up to ~1e15·scale.

    The first version of this test asserted `< 1.0` at `x = 1e300` and failed,
    which is the test being wrong rather than the code. `x / (x + scale)` is
    strictly below 1 for every finite `x` in the reals, but in IEEE double
    `x + scale == x` once `scale` falls below the ULP of `x` -- above roughly
    `2/eps ≈ 9e15` times the scale, the sum is a no-op and the quotient is
    exactly 1.0.

    That is harmless: the range is `[0, 1]` either way and the ceiling is the
    correct limit. It is asserted here at magnitudes evidence can actually
    reach, because a residual a quadrillion times a station's clean 99.9th
    percentile is not a number this system will ever see.
    """
    scored = saturate(_series([1e3, 1e6, 1e12]), scale=1.0).to_list()
    assert all(value is not None and value < 1.0 for value in scored)
    assert scored == sorted(scored)


def test_saturate_saturates_exactly_at_one_for_absurd_evidence() -> None:
    """The float ceiling, pinned rather than left as a surprise.

    Documented as behaviour so a later reader does not "fix" it into something
    that returns 1.0000000001 and breaks the range instead.
    """
    assert saturate(_series([1e300]), scale=1.0).to_list() == [1.0]


def test_saturate_maps_infinite_evidence_to_one() -> None:
    """`inf/(inf+scale)` is NaN in IEEE arithmetic, which would escape the range.

    Infinity is a real possibility here -- a residual divided by a vanishing
    scale produces one -- so the limit is taken explicitly rather than left to
    float division to get wrong.
    """
    assert saturate(_series([math.inf]), scale=1.0).to_list() == [1.0]


def test_saturate_preserves_null_as_not_scored() -> None:
    """`None` means the channel said nothing, and must not become 0.0.

    Scoring an unscored row zero would credit the channel with a correct
    rejection it never made -- the same convention the baseline ladder follows
    (ADR-0016 §3).
    """
    assert saturate(_series([None, 4.0]), scale=4.0).to_list() == [None, 0.5]


def test_saturate_treats_nan_evidence_as_not_scored() -> None:
    """NaN is undefined evidence, not zero evidence, and Polars keeps it distinct."""
    assert saturate(_series([float("nan")]), scale=1.0).to_list() == [None]


def test_saturate_clamps_negative_evidence_to_zero() -> None:
    """Evidence is a magnitude. A negative one is a caller bug, not a negative score.

    Clamping keeps the output in range no matter what reaches it, which is the
    point of having one normaliser rather than five.
    """
    assert saturate(_series([-3.0]), scale=1.0).to_list() == [0.0]


def test_saturate_with_a_degenerate_scale_scores_zero() -> None:
    """A clean distribution with no spread carries no evidence about anything.

    The baseline ladder made the same call for a zero standard deviation and a
    zero IQR, and said why: an infinity there would swamp every combination it
    took part in. Nulls stay null -- degenerate is not the same as unscored.
    """
    assert saturate(_series([5.0, None]), scale=0.0).to_list() == [0.0, None]


# ---------------------------------------------------------------------------
# rank_against -- an empirical CDF position
# ---------------------------------------------------------------------------


def test_rank_against_places_a_value_below_everything_at_zero() -> None:
    reference = _series([1.0, 2.0, 3.0, 4.0])
    assert rank_against(_series([0.5]), reference).to_list() == [0.0]


def test_rank_against_places_a_value_above_everything_at_one() -> None:
    reference = _series([1.0, 2.0, 3.0, 4.0])
    assert rank_against(_series([9.0]), reference).to_list() == [1.0]


def test_rank_against_is_the_fraction_at_or_below() -> None:
    """Two of the four reference points are `<= 2.0`, so the rank is 0.5."""
    reference = _series([1.0, 2.0, 3.0, 4.0])
    assert rank_against(_series([2.0]), reference).to_list() == [0.5]


def test_rank_against_counts_ties_as_at_or_below() -> None:
    """A value equal to every reference point sits at the top, not the middle.

    `P(ref <= x)` is the convention, stated once here so the channels that use
    it are not each free to pick the other one.
    """
    reference = _series([7.0, 7.0, 7.0])
    assert rank_against(_series([7.0]), reference).to_list() == [1.0]


def test_rank_against_preserves_null_as_not_scored() -> None:
    reference = _series([1.0, 2.0])
    assert rank_against(_series([None, 3.0]), reference).to_list() == [None, 1.0]


def test_rank_against_ignores_nulls_inside_the_reference() -> None:
    """A reference is a distribution of things that happened, not of gaps."""
    reference = _series([1.0, None, 3.0])
    assert rank_against(_series([2.0]), reference).to_list() == [0.5]


def test_rank_against_an_empty_reference_raises() -> None:
    """An unfitted channel is a bug, not a degenerate case to score around.

    The feature library already takes this line -- each module raises rather
    than silently skipping a column whose input is absent -- because a quietly
    smaller answer is much harder to find than a failure.
    """
    with pytest.raises(ValueError, match="empty reference"):
        rank_against(_series([1.0]), _series([None, None]))


# ---------------------------------------------------------------------------
# combine_max -- one score per observation, not per variable
# ---------------------------------------------------------------------------


def test_combine_max_takes_the_most_anomalous_variable() -> None:
    """An observation is as anomalous as its worst channel.

    Averaging would let two healthy variables hide a dead one, which is the
    exact failure §10.4 builds a multivariate detector to avoid.
    """
    combined = combine_max([_series([0.1, 0.9]), _series([0.4, 0.2])])
    assert combined.to_list() == [0.4, 0.9]


def test_combine_max_skips_nulls_but_keeps_the_all_null_row_unscored() -> None:
    """The maximum of nothing is not zero -- it is "nothing was scored"."""
    combined = combine_max([_series([None, 0.3, None]), _series([0.6, None, None])])
    assert combined.to_list() == [0.6, 0.3, None]


def test_combine_max_requires_at_least_one_variable() -> None:
    with pytest.raises(ValueError, match="at least one"):
        combine_max([])


def test_combine_max_requires_equal_lengths() -> None:
    """Silently broadcasting a short column would misalign every row after it."""
    with pytest.raises(ValueError, match="equal length"):
        combine_max([_series([0.1, 0.2]), _series([0.3])])


# ---------------------------------------------------------------------------
# ChannelOutput -- boundedness enforced by construction
# ---------------------------------------------------------------------------


def test_channel_output_accepts_a_bounded_score() -> None:
    output = ChannelOutput(
        channel=EvidenceChannel.STATISTICAL,
        score=_series([0.0, 0.5, 1.0, None]),
        evidence={"z": _series([0.0, 1.0, 9.0, None])},
    )
    assert output.channel is EvidenceChannel.STATISTICAL
    assert output.score.to_list() == [0.0, 0.5, 1.0, None]


def test_channel_output_rejects_a_score_above_one() -> None:
    """The whole reason this class exists. 1.0000001 must not survive.

    It would break the multiplicative guard and the exact linear decomposition
    at once, and it would do it without raising anywhere near the channel that
    produced it.
    """
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        ChannelOutput(
            channel=EvidenceChannel.COHERENCE,
            score=_series([1.0000001]),
            evidence={},
        )


def test_channel_output_rejects_a_negative_score() -> None:
    with pytest.raises(ValueError, match=r"\[0, 1\]"):
        ChannelOutput(
            channel=EvidenceChannel.PERSISTENCE,
            score=_series([-0.0001]),
            evidence={},
        )


def test_channel_output_rejects_a_nan_score() -> None:
    """NaN passes both `>= 0` and `<= 1` by being false for each. Caught by name."""
    with pytest.raises(ValueError, match="NaN"):
        ChannelOutput(
            channel=EvidenceChannel.TEMPORAL,
            score=_series([float("nan")]),
            evidence={},
        )


def test_channel_output_rejects_evidence_of_a_different_length() -> None:
    """Evidence is read row-wise beside the score, so a length mismatch would
    misalign the narrative against the observation it claims to explain."""
    with pytest.raises(ValueError, match="length"):
        ChannelOutput(
            channel=EvidenceChannel.ISOLATION,
            score=_series([0.1, 0.2]),
            evidence={"raw": _series([0.1])},
        )


def test_channel_output_is_immutable() -> None:
    """A scored frame is a result, not a scratchpad."""
    output = ChannelOutput(
        channel=EvidenceChannel.STATISTICAL,
        score=_series([0.5]),
        evidence={},
    )
    with pytest.raises(AttributeError):
        output.channel = EvidenceChannel.TEMPORAL  # type: ignore[misc]
