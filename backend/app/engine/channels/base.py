"""The channel contract -- what every evidence channel must be (§10.4, §10.5, §11.1).

Five channels produce evidence and one fusion consumes it. ADR-0006 fixed that
fusion as **linear in five bounded scores**, and that choice is what makes the
XAI decomposition *exact* rather than approximate: contributions are just the
weighted terms, so they are computed for free, deterministically, with no
sampling and no latency. §11.3 rejects KernelSHAP precisely because it buys
nothing the linear decomposition does not already give exactly.

All of that rests on a precondition that is easy to state and easy to violate:
**every channel emits `s_X` in `[0, 1]`.** A channel that returns 1.0000001
breaks the guard's multiplicative gate (§11.2 promises the guard only ever
*reduces* a score, which requires a bounded multiplicand) and breaks the
decomposition's normalisation at the same time -- and it does so far from the
channel that caused it, in a fusion that has no way to attribute the fault.

So this module makes boundedness structural. `ChannelOutput` cannot be
constructed with an out-of-range score, and the two normalisers that turn
unbounded evidence into a bounded score live here, proven once, rather than
being re-derived in five modules.

**Two conventions inherited from the baseline ladder**, deliberately, so a
channel and the rung it is compared against are measured the same way round:

1. **Higher is more anomalous, and `None` means "not scored".** A row inside a
   warm-up window has no statistic behind it. Scoring it `0.0` would credit the
   channel with a correct rejection it never made, and `average_precision`
   excludes such rows rather than ranking them last (ADR-0016 §3).
2. **One score per observation, not per variable.** FaultLab labels mark
   observations. `combine_max` is the aggregation: an observation is as
   anomalous as its most anomalous variable. Averaging would let two healthy
   variables hide a dead one -- the failure §10.4 builds a multivariate
   detector to avoid.

Channels are **fitted, then applied**. Normalisation needs a reference drawn
from clean data -- §10.4 scales `|Δe|` against that station's clean 99.9th
percentile, §10.5 ranks Isolation Forest scores against the training-score
distribution, §10.5's Channel C divides by `sigma_r`. That reference is
per-station and must come from clean data only, so `fit` and `score` are
separate steps and a channel scored before it is fitted is an error rather than
a silently unnormalised number.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol, runtime_checkable

import numpy as np
import polars as pl

from app.schemas.common import EvidenceChannel

__all__ = [
    "Channel",
    "ChannelOutput",
    "combine_max",
    "rank_against",
    "saturate",
]


# ---------------------------------------------------------------------------
# the output
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ChannelOutput:
    """One channel's verdict over one frame, with the evidence behind it.

    `score` is `s_X` in `[0, 1]`, one value per row of the scored frame, with
    `None` where the channel had nothing to say.

    `evidence` carries the intermediate terms the XAI narrative names -- the raw
    `|Δe|` before normalisation, the Mahalanobis distance, the run length. It is
    kept beside the score rather than recomputed later because §11.3's narrative
    has to quote the number the score was actually built from, and a second
    computation is a second chance to disagree.

    Boundedness is checked here, at construction, and not by a test that hopes to
    have picked the right input.
    """

    channel: EvidenceChannel
    score: pl.Series
    evidence: Mapping[str, pl.Series] = field(default_factory=dict)

    def __post_init__(self) -> None:
        score = self.score.cast(pl.Float64)
        object.__setattr__(self, "score", score)

        if bool(score.is_nan().fill_null(value=False).any()):
            raise ValueError(
                f"channel {self.channel}: score contains NaN. NaN satisfies neither "
                f">= 0 nor <= 1, so it would pass a naive range check and escape "
                f"into the fusion. Use None for 'not scored'."
            )

        scored = score.drop_nulls()
        if scored.len() > 0:
            low, high = scored.min(), scored.max()
            # `min`/`max` are typed loosely because polars allows temporal
            # columns; this series is Float64, so anything else is a bug here.
            if not isinstance(low, int | float) or not isinstance(high, int | float):
                raise ValueError(f"channel {self.channel}: score is not numeric")
            if low < 0.0 or high > 1.0:
                raise ValueError(
                    f"channel {self.channel}: score must lie in [0, 1], got "
                    f"[{low!r}, {high!r}]. The fusion is linear in bounded scores "
                    f"(ADR-0006) and the guard is multiplicative (§11.2); neither "
                    f"survives an out-of-range channel."
                )

        for name, series in self.evidence.items():
            if series.len() != score.len():
                raise ValueError(
                    f"channel {self.channel}: evidence {name!r} has length "
                    f"{series.len()}, but the score has length {score.len()}. "
                    f"Evidence is read row-wise beside the score."
                )


@runtime_checkable
class Channel(Protocol):
    """What the fusion is allowed to assume about any channel.

    Deliberately small. A channel identifies itself, learns its normalisation
    from clean data, and scores a frame. Everything else -- which variables it
    reads, whether it holds a model, how it normalises -- is the channel's own
    business, and the fusion must not depend on it.
    """

    @property
    def channel(self) -> EvidenceChannel:
        """Which of `s_A`..`s_E` this is, in the frozen contract's vocabulary."""

    def fit(self, clean: pl.DataFrame) -> None:
        """Learn the normalisation reference from **clean** data for one station.

        Clean because a reference contaminated by the faults it is meant to make
        visible is a reference that hides them.
        """

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        """Score every row. Raises if the channel has not been fitted."""


# ---------------------------------------------------------------------------
# normalisers -- unbounded evidence to a bounded score
# ---------------------------------------------------------------------------


def saturate(values: pl.Series, *, scale: float) -> pl.Series:
    """Map a non-negative magnitude into `[0, 1]` as `x / (x + scale)`.

    **Why saturating rather than clipping.** §10.4 says to normalise `|Δe|`
    "against that station's empirical distribution on clean data (use the 99.9th
    percentile as the scale)", which invites `min(x / scale, 1)`. That form ties
    every sufficiently extreme fault at exactly 1.0, and those ties sit at the
    top of the ranking -- exactly where precision is measured. Flattening the
    head of the PR curve costs real AUC and, worse, makes a 40-sigma spike
    indistinguishable from a 4-sigma one in the fused score, so the severity
    stratification §14.3 requires would be reported against a score that cannot
    express severity. `x / (x + scale)` is strictly increasing everywhere,
    bounded by construction, and still anchored on the scale: it reads 0.5
    exactly at the clean percentile, so "0.5" means "at the edge of what this
    station looked like while healthy".

    Degenerate inputs are handled the way the baseline ladder handles them, and
    for the same stated reason -- a channel with no spread carries no evidence,
    and an infinity there would swamp every combination it took part in:

    * `scale <= 0` (or non-finite): every scored row becomes `0.0`;
    * negative evidence is clamped to `0.0` -- evidence is a magnitude, and a
      negative one is a caller bug, not a negative score;
    * `+inf` evidence becomes `1.0`, taken as a limit. Left to IEEE arithmetic
      `inf / (inf + scale)` is **NaN**, which would escape the range check;
    * `None` and NaN stay `None`. Neither is zero evidence; both are silence.

    One float detail, pinned by a test so it is not later "fixed" into something
    that breaks the range: strict monotonicity is a real-arithmetic property,
    and in IEEE double it gives out above roughly `9e15 · scale`, where
    `x + scale == x` and the quotient is exactly 1.0. That is the correct limit
    and it stays inside `[0, 1]`; it is unreachable for evidence measured
    against a station's own clean percentile, which is the only way this is
    called.
    """
    frame = pl.DataFrame({"v": values.cast(pl.Float64)})
    column = pl.col("v")
    unscored = column.is_null() | column.is_nan().fill_null(value=False)

    if not math.isfinite(scale) or scale <= 0.0:
        expr = pl.when(unscored).then(None).otherwise(0.0)
    else:
        magnitude = column.clip(lower_bound=0.0)
        expr = (
            pl.when(unscored)
            .then(None)
            .when(magnitude.is_infinite())
            .then(1.0)
            .otherwise(magnitude / (magnitude + scale))
        )
    return frame.select(expr.cast(pl.Float64).alias("score"))["score"]


def rank_against(values: pl.Series, reference: pl.Series) -> pl.Series:
    """Position each value in the empirical CDF of `reference`: `P(ref <= x)`.

    This is §10.5's instruction for Channel B -- "convert `score_samples` to
    `[0, 1]` by rank against the training-score distribution" -- and its reason
    is worth keeping next to the code: raw Isolation Forest scores are not
    comparable across fits, so a threshold learned against one forest means
    nothing against another. A rank is comparable by construction.

    Ties count as "at or below", so a value equal to every reference point ranks
    1.0 rather than 0.5. Stated once here so that the channels using it cannot
    each pick the other convention.

    `None` and NaN in `values` stay `None` -- unscored, not bottom-ranked. Nulls
    and NaNs inside `reference` are dropped: a reference is a distribution of
    things that happened, not of gaps.

    An empty reference **raises**. A channel scoring against nothing has not been
    fitted, and the feature library already takes this line -- raise rather than
    silently produce a quietly wrong answer, which is far harder to find.
    """
    clean = reference.cast(pl.Float64).drop_nulls()
    clean = clean.filter(~clean.is_nan())
    if clean.len() == 0:
        raise ValueError(
            "rank_against: empty reference distribution. A channel scored "
            "against nothing has not been fitted on clean data."
        )

    ordered = np.sort(clean.to_numpy())
    unscored = (values.is_null() | values.is_nan().fill_null(value=False)).to_numpy().astype(bool)
    # Null and NaN rows are masked out below; filling them keeps `searchsorted`
    # from meeting either one at all.
    probe = values.cast(pl.Float64).fill_null(0.0).fill_nan(0.0).to_numpy()

    ranks = np.searchsorted(ordered, probe, side="right").astype(np.float64) / float(len(ordered))
    scored: list[float | None] = [
        None if skip else float(rank) for skip, rank in zip(unscored, ranks, strict=True)
    ]
    return pl.Series("score", scored, dtype=pl.Float64)


# ---------------------------------------------------------------------------
# aggregation -- one score per observation
# ---------------------------------------------------------------------------


def combine_max(per_variable: Sequence[pl.Series]) -> pl.Series:
    """Maximum across variables, ignoring nulls; `None` when every one is null.

    An observation is as anomalous as its most anomalous variable. Averaging
    would let two healthy variables hide a dead one, which is the failure §10.4
    builds a multivariate detector to avoid in the first place.

    `max_horizontal` skips nulls, which is what "score a partly-null observation
    on the channels that remain" asks for. The all-null case has to be restored
    afterwards, because the maximum of nothing is not zero -- it is silence.
    """
    if not per_variable:
        raise ValueError("combine_max: needs at least one variable to combine")

    lengths = {series.len() for series in per_variable}
    if len(lengths) != 1:
        raise ValueError(
            f"combine_max: every variable must be of equal length, got "
            f"{sorted(lengths)}. Broadcasting a short column would misalign "
            f"every row after it."
        )

    frame = pl.DataFrame(
        {
            f"v{index}": series.cast(pl.Float64).rename(f"v{index}")
            for index, series in enumerate(per_variable)
        }
    )
    combined = frame.select(
        pl.max_horizontal(pl.all()).alias("score"),
        pl.all_horizontal(pl.all().is_null()).alias("empty"),
    )
    return (
        combined.select(
            pl.when(pl.col("empty")).then(None).otherwise(pl.col("score")).alias("score")
        )["score"]
        .cast(pl.Float64)
        .rename("score")
    )
