"""Channel B -- Isolation Forest (ROADMAP §10.5).

§10.5 specifies three things, and the third makes the second inert. All three are
implemented anyway, and the inertness is stated rather than discovered later:

1. **Fitted on the clean-training feature matrix.** Not on the frame it scores.
2. **`contamination` from the measured clean-data outlier rate**, never `'auto'`.
3. **`score_samples` converted to `[0, 1]` by rank against the training-score
   distribution**, because raw Isolation Forest scores are not comparable across
   fits -- a threshold learned against one forest means nothing against another.

**Why (2) cannot affect `s_B`, and why it is done regardless.** sklearn uses
`contamination` for exactly one purpose: to place `offset_`, the constant that
turns `score_samples` into `decision_function`. This channel ranks
`score_samples`, which never consults `offset_` at all -- and even ranking
`decision_function` would give identical output, because **a rank is invariant
under any monotone transformation** and a constant shift is one. So `s_B` is
provably independent of `contamination`. It is still measured and still recorded,
because it is what makes `predict` and `decision_function` meaningful to anything
downstream that reaches for them, and because §10.5 asks for it explicitly. What
must not happen is someone turning that dial to tune this channel's sensitivity;
`test_contamination_cannot_change_the_score` is there to end that afternoon
early.

**How the outlier rate is measured, and why not with a forest.** Tukey's fence on
the clean record -- the classical published definition of an outlier, and one
that owes nothing to the estimator it is configuring. Measuring the contamination
of a dataset using the very model whose contamination parameter you are setting
is circular, and the circle closes quietly.

**The difference from the baseline ladder's Isolation Forest rung**, which is the
comparator §14.3 measures this against: the rung fits on the frame it is scoring,
so a contaminated frame widens its own notion of normal until the contamination
looks ordinary. Channel B's forest is fitted on `data/raw`, the un-injected
record, and then applied unchanged.

**The failure this module works hardest to prevent.** `feature_columns` returns
whatever columns the frame carries. Hand Channel B a raw observation frame and it
would fit a forest on temperature, pressure and humidity alone -- which *is* the
baseline rung -- and score plausibly forever while secretly being the thing it
was built to beat. `fit` therefore refuses any frame lacking the derived physics
columns, because those exist only downstream of `build_features`.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import polars as pl
from sklearn.ensemble import IsolationForest

from app.engine.channels.base import ChannelOutput, rank_against
from app.engine.features import DERIVED_COLUMNS, feature_columns
from app.schemas.common import EvidenceChannel

__all__ = [
    "ISOLATION_TREES",
    "TUKEY_MULTIPLIER",
    "IsolationChannel",
    "IsolationReference",
]

#: Trees in the forest. Liu, Ting and Zhou (2008) report that path lengths
#: converge well before 100 trees, so this is the published sufficiency point
#: rather than a number chosen here. It is also sklearn's default, which keeps
#: this channel comparable with the ladder's rung.
ISOLATION_TREES = 100

#: Tukey's constant, used to *measure* the clean outlier rate that becomes
#: `contamination`. Published, not tuned -- the same constant Channel A's fence
#: uses, for the same reason.
TUKEY_MULTIPLIER = 1.5

#: sklearn's admissible interval for `contamination` is `(0, 0.5]`. A measured
#: rate of exactly zero is not a valid argument, so it falls back to `'auto'`
#: and the fallback is recorded rather than silently substituted.
_CONTAMINATION_CEILING = 0.5

#: The three measured variables (§2's locked scope). The outlier rate is measured
#: over these rather than over all feature columns: a rate computed across lags
#: and rolling statistics would count the same excursion once per column it
#: propagated into, which is not an outlier rate, it is a smear.
_MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")


@dataclass(frozen=True)
class IsolationReference:
    """Everything `fit` learned from one station's clean record.

    `columns` is the fitted column order, kept because a forest fitted on `n`
    columns must be scored on the same `n` in the same order, and a frame is free
    to arrive with them arranged differently.

    `training_scores` is the distribution ranked against. It is the whole point of
    the channel: the raw scores are meaningless across fits, the ranks are not.
    """

    forest: IsolationForest
    columns: tuple[str, ...]
    training_scores: pl.Series
    contamination: float | str


class IsolationChannel:
    """`s_B` -- the Isolation Forest evidence channel.

    Fitted on one station's **clean** feature frame, then applied. Both steps
    want the output of `features.build_features`.
    """

    def __init__(self, *, random_state: int = 0) -> None:
        # An Isolation Forest subsamples and splits at random, so it needs a seed
        # to be reproducible. PROP-05 requires a fixed seed to give byte-identical
        # output; a benchmark whose numbers move between runs compares to nothing.
        self._random_state = random_state
        self._reference: IsolationReference | None = None

    @property
    def channel(self) -> EvidenceChannel:
        return EvidenceChannel.ISOLATION

    @property
    def reference(self) -> IsolationReference:
        """What `fit` learned. Raises if it has not been called."""
        if self._reference is None:
            raise RuntimeError(
                "IsolationChannel has not been fitted. Call fit() on clean data "
                "for this station first -- an unnormalised score is not a score."
            )
        return self._reference

    # -- fitting ------------------------------------------------------------

    def fit(self, clean: pl.DataFrame, *, contamination_override: float | None = None) -> None:
        """Fit the forest on the clean feature matrix and keep its score distribution.

        Args:
            clean: One station's feature frame, containing **no known faults**.
            contamination_override: Bypass the Tukey measurement. Exists so a test
                can prove the parameter cannot move the score; it is not a tuning
                knob, because there is nothing for it to tune.

        Raises:
            ValueError: If the frame is not a feature frame, or if it holds no row
                complete enough to place in the feature space.
        """
        self._require_feature_frame(clean)

        columns = tuple(feature_columns(clean))
        matrix = _complete_matrix(clean, columns)
        if matrix.shape[0] == 0:
            raise ValueError(
                "IsolationChannel.fit: no row of the clean frame is complete across "
                "all feature columns, so there is nothing to fit. A short frame "
                "whose long rolling windows and climatology cells have not warmed "
                "up will do this."
            )

        contamination: float | str = (
            contamination_override
            if contamination_override is not None
            else _measured_outlier_rate(clean)
        )
        forest = IsolationForest(
            n_estimators=ISOLATION_TREES,
            contamination=contamination,
            random_state=self._random_state,
        ).fit(matrix)

        # Replaced wholesale rather than merged: refitting is how one channel
        # object moves between stations, and a forest is not additive.
        self._reference = IsolationReference(
            forest=forest,
            columns=columns,
            training_scores=_anomaly(forest, matrix),
            contamination=contamination,
        )

    # -- scoring ------------------------------------------------------------

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        """Score every row, one `s_B` per observation.

        A row missing any fitted feature is `None`, not `0.0`. A forest cannot
        place a point with a hole in it, and scoring it clean would credit the
        channel with a correct rejection it never made (ADR-0016 §3).
        """
        reference = self.reference
        missing = [name for name in reference.columns if name not in frame.columns]
        if missing:
            raise ValueError(
                f"IsolationChannel was fitted on {len(reference.columns)} feature "
                f"columns and this frame is missing {missing}. A forest cannot "
                f"score a matrix of a different width than it was fitted on."
            )

        # Selected by *fitted* name and order, never by the frame's own order: a
        # positional read would score humidity against the forest's temperature
        # dimension and return confident nonsense.
        selected = frame.select([pl.col(name).cast(pl.Float64) for name in reference.columns])
        matrix = np.asarray(selected.to_numpy(), dtype=np.float64)
        complete = np.all(np.isfinite(matrix), axis=1)

        raw = np.full(frame.height, np.nan, dtype=np.float64)
        if bool(np.any(complete)):
            raw[complete] = _anomaly(reference.forest, matrix[complete]).to_numpy()

        evidence = pl.Series(
            "isolation_score",
            [float(value) if ok else None for ok, value in zip(complete, raw, strict=True)],
            dtype=pl.Float64,
        )
        return ChannelOutput(
            channel=self.channel,
            score=rank_against(evidence, reference.training_scores),
            evidence={"isolation_score": evidence},
        )

    # -- input checking -----------------------------------------------------

    def _require_feature_frame(self, frame: pl.DataFrame) -> None:
        """Refuse anything that is not downstream of `build_features`.

        The derived physics columns are the cheapest reliable signature of a
        feature frame: nothing else in the system produces them, and a raw
        observation frame has none. See the module docstring for what goes wrong
        silently without this.
        """
        missing = [name for name in DERIVED_COLUMNS if name not in frame.columns]
        if missing:
            raise ValueError(
                f"IsolationChannel needs the feature library's matrix and is "
                f"missing the derived columns {missing}. Pass the output of "
                f"build_features(), not raw observations -- fitted on raw columns "
                f"this channel silently becomes the baseline ladder's Isolation "
                f"Forest rung, which is the thing it exists to improve on."
            )


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _complete_matrix(frame: pl.DataFrame, columns: Sequence[str]) -> Any:
    """The feature matrix, keeping only rows observed across every column."""
    selected = frame.select([pl.col(name).cast(pl.Float64) for name in columns])
    matrix = np.asarray(selected.to_numpy(), dtype=np.float64)
    if matrix.size == 0:
        return np.empty((0, len(columns)), dtype=np.float64)
    return matrix[np.all(np.isfinite(matrix), axis=1)]


def _anomaly(forest: IsolationForest, matrix: Any) -> pl.Series:
    """`-score_samples`: higher is more anomalous.

    Negated because sklearn's convention is "lower is more abnormal" and this
    project's is the opposite (`base.py`). Scoring every channel and every rung
    the same way round is what makes one shared metrics module possible at all --
    `baselines.py` negates here too, and for the same reason.
    """
    return pl.Series("anomaly", -np.asarray(forest.score_samples(matrix), dtype=np.float64))


def _measured_outlier_rate(clean: pl.DataFrame) -> float | str:
    """The fraction of clean rows outside Tukey's fence on any measured variable.

    §10.5 asks for the *measured* clean-data outlier rate. This is that
    measurement, taken with a definition of "outlier" that predates and is
    independent of the Isolation Forest it configures.

    Returns `'auto'` when the measurement is exactly zero, because sklearn's
    admissible interval is `(0, 0.5]` and zero is not in it. The fallback is
    returned rather than a small invented floor, so the reference records what
    actually happened.
    """
    present = [name for name in _MEASURED_VARIABLES if name in clean.columns]
    if not present or clean.height == 0:
        return "auto"

    outside = pl.lit(value=False)
    for name in present:
        column = pl.col(name).cast(pl.Float64)
        first = clean[name].cast(pl.Float64).quantile(0.25, interpolation="linear")
        third = clean[name].cast(pl.Float64).quantile(0.75, interpolation="linear")
        if not isinstance(first, int | float) or not isinstance(third, int | float):
            continue
        width = float(third) - float(first)
        if width <= 0.0:
            continue
        lower = float(first) - TUKEY_MULTIPLIER * width
        upper = float(third) + TUKEY_MULTIPLIER * width
        outside = outside | ((column < lower) | (column > upper)).fill_null(value=False)

    flagged = clean.select(outside.alias("out"))["out"].sum()
    rate = float(flagged) / float(clean.height)
    if rate <= 0.0:
        return "auto"
    return min(rate, _CONTAMINATION_CEILING)
