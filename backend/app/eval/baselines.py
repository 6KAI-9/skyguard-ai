"""The §14.3 baseline ladder — the five detectors the hybrid has to beat.

§14.3 makes this table mandatory and says why: "prove the hybrid adds value
before claiming novelty". That only works if the baselines are implemented
*well*. A strawman ladder produces a results slide where the hybrid wins by a
mile, which is the slide a judge who knows the field will distrust — and the one
that cannot survive the question "what did you compare against?".

So each rung here is the real method, given its fair chance:

* **Fixed threshold** — the absolute plausible-range check operational QC
  actually runs, using the same bounds as Layer 0.
* **Z-score** — distance from the series mean in standard deviations.
* **IQR fence** — Tukey's fence, excess expressed in IQRs.
* **Rolling MAD** — the robust local version, which §10.3 prefers because "mean
  and std are themselves corrupted by the anomaly you're trying to detect".
* **Isolation Forest** — the standard unsupervised outlier detector, on the same
  three measured variables.

**Three conventions the whole ladder shares**, so no rung is advantaged by how
it was measured rather than by what it detects:

1. **One score per observation, not per variable.** FaultLab labels mark
   observations, and §14.3's table has one row per model. An observation is as
   anomalous as its most anomalous channel, so variables combine by maximum.
   Averaging would let two healthy channels hide a dead one — the very failure
   §10.4 builds a multivariate detector to avoid.
2. **Higher is more anomalous; `None` means not scored.** A row inside a warm-up
   window has no statistic behind it, and `average_precision` excludes such rows
   rather than ranking them last (ADR-0016 §3). Scoring them `0.0` would credit
   a detector with correct rejections it never made.
3. **A partly-null observation is scored on the channels that remain**, and only
   an observation with nothing readable is unscored. This is deliberately
   generous to the baselines. Its honest consequence is that a MISSING fault is
   close to invisible to a purely numeric detector — the numbers still present
   are all fine — and that is a finding to report in the results, not an
   artefact to manufacture by refusing to score the row.

**Thresholds are chosen on `val` and merely applied to `test`.** §9.3 seals
`test/` precisely so an operating point cannot be tuned against it: "if you look
at it during development and tune against it, your numbers are a lie and a judge
who asks 'how did you pick your threshold?' will find it." `select_threshold`
exists so that rule is executed by code rather than remembered by a person.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import polars as pl
from sklearn.ensemble import IsolationForest

from app.engine.channels.base import combine_max
from app.engine.features.rolling import add_rolling
from app.engine.units import (
    HUMIDITY_RANGE_PERCENT,
    PRESSURE_RANGE_HPA,
    TEMPERATURE_RANGE_CELSIUS,
)
from app.faultlab.residual_scale import MAD_TO_SIGMA

__all__ = [
    "BASELINE_LADDER",
    "MEASURED_VARIABLES",
    "Rung",
    "fixed_threshold",
    "iqr_fence",
    "isolation_forest",
    "rolling_mad",
    "select_threshold",
    "zscore",
]

#: The three measured variables (§2's locked scope). Derived quantities are not
#: scored: they are functions of these, so a baseline scoring both would be
#: counting the same evidence twice.
MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")

#: The plausible ranges Layer 0 enforces, reused rather than restated so the
#: fixed-threshold rung cannot drift away from the QC it stands in for.
_PLAUSIBLE_RANGES: dict[str, tuple[float, float]] = {
    "temperature": TEMPERATURE_RANGE_CELSIUS,
    "pressure": PRESSURE_RANGE_HPA,
    "humidity": HUMIDITY_RANGE_PERCENT,
}

#: Tukey's constant. Published, not tuned.
_IQR_FENCE_MULTIPLIER = 1.5


def _excess(column: pl.Expr, lower: float, upper: float, scale: float) -> pl.Expr:
    """How far outside `[lower, upper]` a value sits, in units of `scale`.

    Graded rather than boolean so the rung has a PR curve at all: a detector
    with a single operating point cannot be compared fairly against four that
    have curves.
    """
    if scale <= 0.0:
        return pl.when(column.is_null()).then(None).otherwise(0.0)
    below = (pl.lit(lower) - column).clip(lower_bound=0.0)
    above = (column - pl.lit(upper)).clip(lower_bound=0.0)
    return pl.max_horizontal(below, above) / scale


def fixed_threshold(frame: pl.DataFrame) -> pl.Series:
    """Rung 1 — the absolute plausible-range check (§14.3, and Layer 0's rule).

    Scored as the excess beyond the range in units of the range's own width, so
    the three variables are commensurable despite their different units.
    """
    per_variable = []
    for variable in MEASURED_VARIABLES:
        lower, upper = _PLAUSIBLE_RANGES[variable]
        per_variable.append(
            frame.select(_excess(pl.col(variable), lower, upper, upper - lower).alias(variable))[
                variable
            ]
        )
    return combine_max(per_variable)


def zscore(frame: pl.DataFrame) -> pl.Series:
    """Rung 2 — distance from the series mean, in standard deviations.

    Deliberately global rather than rolling: that is what "z-score" means as a
    baseline, and the rolling robust version is rung 4. A zero standard
    deviation scores zero rather than dividing by it — a flat channel carries no
    evidence, and an infinity there would swamp the maximum for every row.
    """
    per_variable = []
    for variable in MEASURED_VARIABLES:
        column = frame[variable]
        centre = column.mean()
        spread = column.std(ddof=0)
        # `mean`/`std` are typed `float | timedelta | None` because polars
        # allows temporal columns. These are Float64, so anything else here is
        # a degenerate or empty channel and scores zero rather than dividing.
        if (
            not isinstance(centre, int | float)
            or not isinstance(spread, int | float)
            or spread <= 0.0
        ):
            per_variable.append(
                frame.select(
                    pl.when(pl.col(variable).is_null()).then(None).otherwise(0.0).alias(variable)
                )[variable]
            )
            continue
        per_variable.append(
            frame.select(
                ((pl.col(variable) - float(centre)) / float(spread)).abs().alias(variable)
            )[variable]
        )
    return combine_max(per_variable)


def iqr_fence(frame: pl.DataFrame) -> pl.Series:
    """Rung 3 — Tukey's fence, with the excess expressed in IQRs.

    A constant channel has an IQR of zero and every point sits exactly on the
    fence; it scores zero rather than flagging every observation, which would
    otherwise report a false alarm on every row of a dead sensor.
    """
    per_variable = []
    for variable in MEASURED_VARIABLES:
        column = frame[variable]
        q1 = column.quantile(0.25, interpolation="linear")
        q3 = column.quantile(0.75, interpolation="linear")
        if q1 is None or q3 is None:
            spread = 0.0
            lower = upper = 0.0
        else:
            spread = q3 - q1
            lower = q1 - _IQR_FENCE_MULTIPLIER * spread
            upper = q3 + _IQR_FENCE_MULTIPLIER * spread
        per_variable.append(
            frame.select(_excess(pl.col(variable), lower, upper, spread).alias(variable))[variable]
        )
    return combine_max(per_variable)


def rolling_mad(frame: pl.DataFrame, *, window_hours: int = 24) -> pl.Series:
    """Rung 4 — deviation from a trailing median, in robust sigmas.

    §10.3's stated preference, and its reason in one sentence: "mean and std are
    themselves corrupted by the anomaly you're trying to detect".

    The statistics come from the feature library rather than being recomputed
    here, and that is not merely tidiness. `rolling.py` implements the **exact**
    two-pass MAD, `median(|x_i - median(window)|)`, and warns in its own
    docstring against the cheaper "rolling median of deviations from a trailing
    median" that is usually substituted for it. The substitute also warms up
    twice over — one window for the inner median and another for the outer —
    which would silence this rung for its first two days rather than its first
    one, and silence is scored as "said nothing", not as "found nothing".

    A window whose MAD is zero scores zero rather than dividing by it: a dead
    flat window carries no evidence about how unusual the next value is.
    """
    rolled = add_rolling(frame, variables=MEASURED_VARIABLES, windows=(window_hours,))
    per_variable = []
    for variable in MEASURED_VARIABLES:
        median = f"{variable}_rollmedian_{window_hours}h"
        spread = f"{variable}_rollmad_{window_hours}h"
        per_variable.append(
            rolled.select(
                pl.when(
                    pl.col(variable).is_null() | pl.col(median).is_null() | pl.col(spread).is_null()
                )
                .then(None)
                .when(pl.col(spread) <= 0.0)
                .then(0.0)
                .otherwise(
                    (pl.col(variable) - pl.col(median)).abs() / (pl.col(spread) * MAD_TO_SIGMA)
                )
                .alias(variable)
            )[variable]
        )
    return combine_max(per_variable)


def isolation_forest(
    frame: pl.DataFrame,
    *,
    seed: int,
    n_estimators: int = 100,
) -> pl.Series:
    """Rung 5 — Isolation Forest on the three measured variables.

    Only rows with all three variables present can be scored: the estimator has
    no notion of a missing feature, and imputing one would mean scoring a value
    the station never reported. Those rows come back `None`, which is what the
    metrics module expects for "the detector said nothing".

    `random_state` is fixed so the rung is reproducible (PROP-05). A benchmark
    whose numbers move between runs cannot be compared against anything.
    """
    measured = frame.select(MEASURED_VARIABLES)
    complete = measured.drop_nulls()
    if complete.height < 2:
        return pl.Series("score", [None] * frame.height, dtype=pl.Float64)

    forest = IsolationForest(n_estimators=n_estimators, random_state=seed)
    forest.fit(complete.to_numpy())

    mask = (
        measured.select(pl.all_horizontal(pl.all().is_not_null()).alias("ok"))["ok"]
        .to_numpy()
        .astype(bool)
    )
    # Negated because sklearn's convention is "lower is more abnormal" and the
    # ladder's is the opposite. Scoring every rung the same way round is what
    # makes one shared metrics module possible at all.
    values = -forest.score_samples(complete.to_numpy())

    filled: list[float | None] = [None] * frame.height
    for position, index in enumerate(np.flatnonzero(mask)):
        filled[int(index)] = float(values[position])
    return pl.Series("score", filled, dtype=pl.Float64)


#: Below this fraction of a variable's own magnitude, a residual spread is
#: floating-point dust rather than variability (ADR-0017 §4's trap).
#: <!-- threshold: double-precision noise margin, an input, not a measurement -->
_NOISE_FLOOR = 1e-9

#: The lag the temporal rung differences at. One full day, so the diurnal cycle
#: cancels rather than dominating the residual (ADR-0035 decision 2).
#: <!-- threshold: the diurnal period of the data, a property of it, not a measurement -->
_SEASONAL_LAG_HOURS = 24


def temporal_residual(frame: pl.DataFrame, *, lag_hours: int = _SEASONAL_LAG_HOURS) -> pl.Series:
    """Rung 6 — how far this hour departs from the same hour yesterday.

    §14.3's "Temporal residual alone". **This is a baseline, not Channel C**, in
    exactly the way rung 5 is a plain `IsolationForest` and not Channel B: one
    self-contained function, fitted on nothing external, scoring the frame it is
    given (ADR-0035 decision 1). Channel C's contribution to the *system* is priced
    by the ablation table's `-C` row, which is a different question.

    **Seasonal persistence rather than lag-1** (ADR-0035 decision 2). These are
    hourly weather series with a strong daily cycle: a one-hour residual is
    dominated by time of day and would flag dawn and dusk on every clean day.
    Differencing at 24 hours cancels that term, and it makes the rung *strong* --
    ADR-0028 measured seasonal persistence as tighter than Channel C's own
    forecaster. A ladder exists to be beaten by the hybrid, and beating a straw man
    proves nothing.

    The residual is scaled by its own robust spread, per variable, so the three
    are commensurable. The first `lag_hours` rows have nothing to compare against
    and come back `None`: silence, not a clean bill of health.
    """
    per_variable = []
    for variable in MEASURED_VARIABLES:
        residual = frame.select((pl.col(variable) - pl.col(variable).shift(lag_hours)).alias("r"))[
            "r"
        ]
        spread = _robust_spread(residual, reference=frame[variable])
        per_variable.append(
            pl.DataFrame({"r": residual}).select(
                pl.when(pl.col("r").is_null())
                .then(None)
                .when(pl.lit(spread) <= 0.0)
                .then(0.0)
                .otherwise(pl.col("r").abs() / pl.lit(spread))
                .alias(variable)
            )[variable]
        )
    return combine_max(per_variable)


def _robust_spread(residual: pl.Series, *, reference: pl.Series) -> float:
    """MAD of the residual as a sigma, or zero when the residual is only noise.

    Robust rather than a standard deviation for rung 4's stated reason: the
    dispersion must not be inflated by the very excursions being scored.

    **Why the floor is relative rather than `> 0.0`.** A series that repeats
    exactly every `lag_hours` differences to floating-point dust -- residuals
    around `1e-15` -- and dividing dust by dust produces enormous scores out of
    nothing. That is not hypothetical here: **ADR-0017 §4 records this project
    doing exactly that**, when a shared fixture built from exactly-24-periodic
    sinusoids drove FaultLab's `sigma_r` to about `1e-13`. A spread below a part
    per billion of the variable's own magnitude is representational noise rather
    than variability, and the rung must score it zero -- no evidence -- instead of
    calling a clean daily cycle the most anomalous thing on the record.
    """
    present = residual.drop_nulls()
    median = _median(present)
    if median is None:
        return 0.0
    deviation = _median((present - median).abs())
    if deviation is None:
        return 0.0

    spread = deviation * MAD_TO_SIGMA
    magnitude = _median(reference.drop_nulls().abs()) or 0.0
    return spread if spread > _NOISE_FLOOR * max(magnitude, 1.0) else 0.0


def _median(series: pl.Series) -> float | None:
    """The median as a plain float, or `None` when there is nothing to take one of.

    polars types `Series.median()` as a union wide enough to include dates and
    strings, which is correct for the general case and useless here. Narrowing it
    once keeps the numeric path honest instead of scattering casts that would
    silence a real type error along with the noise.
    """
    if series.len() == 0:
        return None
    value = series.median()
    return float(value) if isinstance(value, (int, float)) else None


def select_threshold(scores: pl.Series, truth: pl.Series) -> float:
    """The operating point that maximises F1 on the series it is given.

    **Given `val`, never `test`.** §9.3 seals the test suite so a threshold
    cannot be tuned against it, and a rule enforced by code is a rule that
    survives a deadline.

    Computed by one descending sweep rather than by re-scoring at every
    candidate: at each rank the flagged set is exactly the prefix, so true and
    false positives accumulate and F1 is a single division. Unscored rows take
    no part — a row the detector said nothing about cannot become the point at
    which it starts speaking.
    """
    frame = (
        pl.DataFrame(
            {
                "score": scores.cast(pl.Float64).rename("score"),
                "truth": truth.cast(pl.Boolean).rename("truth"),
            }
        )
        .drop_nulls("score")
        .sort("score", descending=True, maintain_order=True)
    )
    positives = int(frame["truth"].sum())
    if frame.height == 0 or positives == 0:
        return math.inf

    # The always-alarm detector is not an operating point. A cut at the lowest
    # score flags every scored row, and at a 0.5-5 per cent base rate (§9.2) F1
    # will often prefer exactly that: recall goes to one while precision only
    # falls to the base rate. It reports a false alarm on every clean
    # observation, which is disqualifying under the metric §14.2 calls the
    # single most operationally important number, and it says nothing about the
    # detector being measured. Excluded, and infinity is returned when nothing
    # else is available -- a detector with no discriminating power never fires.
    floor = frame["score"].min()

    best_f1 = -1.0
    best_threshold = math.inf
    hits = 0
    for rank, (score, is_positive) in enumerate(
        zip(frame["score"], frame["truth"], strict=True), start=1
    ):
        if is_positive:
            hits += 1
        if score == floor:
            continue
        precision = hits / rank
        recall = hits / positives
        if precision + recall == 0.0:
            continue
        f1 = 2 * precision * recall / (precision + recall)
        if f1 > best_f1:
            best_f1 = f1
            best_threshold = float(score)
    return best_threshold


@dataclass(frozen=True, slots=True)
class Rung:
    """One row of §14.3's table, and how to produce its scores.

    Named rather than anonymous because the results JSON keys on the name, and a
    rung that quietly disappeared would leave a table missing a row nobody would
    notice was missing.
    """

    name: str
    label: str
    score: Callable[[pl.DataFrame, int], pl.Series]


#: §14.3's six pure-baseline rows, in the order it lists them.
BASELINE_LADDER: tuple[Rung, ...] = (
    Rung("fixed_threshold", "Fixed threshold", lambda frame, seed: fixed_threshold(frame)),
    Rung("zscore", "Z-score", lambda frame, seed: zscore(frame)),
    Rung("iqr_fence", "IQR fence", lambda frame, seed: iqr_fence(frame)),
    Rung("rolling_mad", "Rolling MAD", lambda frame, seed: rolling_mad(frame)),
    Rung(
        "isolation_forest",
        "Isolation Forest alone",
        lambda frame, seed: isolation_forest(frame, seed=seed),
    ),
    Rung(
        "temporal_residual", "Temporal residual alone", lambda frame, seed: temporal_residual(frame)
    ),
)
