"""Channel D -- thermodynamic coherence (ROADMAP §10.4). The differentiator.

Every other channel asks a question about one number: is this value unusual
against its own past, its own station, its own distribution? Channel A asks it
three ways at once, and ADR-0022 records what happened when that was measured --
it detects genuine extreme weather almost as readily as it detects sensor
faults. That is not a defect in Channel A and no amount of refitting removes it.
**Genuine extreme weather is statistically extreme.** A channel that only knows
how to say "unusual" cannot say which kind of unusual it found.

Channel D asks a different question: *do the variables still agree with each
other?* A cyclone drives temperature, pressure and humidity together, along the
relationships thermodynamics imposes on them. A failing humidity sensor moves
one of them alone. Both look extreme; only one is coherent. That distinction is
§4's central claim, §11.2's guard depends on it, and this module is where it is
computed.

**Three views, one of which is not like the others.**

1. **The hard violation.** `Td > T` is impossible, not improbable, so it scores
   exactly `1.0` -- no saturating approach to it, no dependence on how large the
   excess was.
2. **`|Δe|` against the station's clean 99.9th percentile.** Vapour pressure is
   an air-mass property. It does not triple in an hour while the temperature
   holds still; a humidity sensor's output can.
3. **Robust Mahalanobis distance over `[ΔT, ΔP, ΔRH, Δe]`.** The multivariate
   case none of the single-variable views can reach: every delta individually
   unremarkable, the combination impossible. `MinCovDet` rather than a classical
   covariance because a covariance fitted on data containing even a few faults
   is dragged toward them, and the reference would then hide what it exists to
   reveal.

**How the hard violation is actually detected, and why not the obvious way.**
§10.4 words it as `Td > T`, and writing that literally -- comparing this
codebase's `dew_point` column against `temperature` -- produces a term that can
never fire on any input in the system. `features/derive.py` clamps `td` to `t`
below saturation and nulls the entire derived block above it, both for good
reasons of their own. So the channel reads **raw `humidity`** and tests
`RH > 100`. That is not an approximation of §10.4's condition; it is the same
condition, by exact algebra: `e = e_s(T)·RH/100`, so `Td > T` iff `e > e_s(T)`
iff `RH > 100`. `test_the_derived_dew_point_column_can_never_show_the_violation`
holds this in place.

**And a measurement note that belongs next to the code, not only in the deck --
corrected, because the first version of it was wrong** (ADR-0029). It said this
term cannot fire anywhere in the FaultLab suites, reasoning from ADR-0015: the
*multivariate* injector deliberately reverses direction rather than manufacture
`RH > 100`. That reasoning covered one injector. The humidity calibration-offset,
drift, noise and spike injectors do not clamp at saturation, and the `val` suite
contains `RH > 100` rows inside labelled humidity faults at every station. So
the hard violation **does** contribute to Channel D's benchmarked result, on
faults a Layer-0 range check would also catch, and "exactly zero" was a claim the
suites never supported. How much of D's result it accounts for is not measured.
"""

from __future__ import annotations

import logging
import math
import warnings
from dataclasses import dataclass
from typing import Any

import numpy as np
import polars as pl
from sklearn.covariance import MinCovDet

from app.engine.channels.base import ChannelOutput, combine_max, saturate
from app.schemas.common import EvidenceChannel

__all__ = [
    "COHERENCE_DELTA_COLUMNS",
    "MAHALANOBIS_CHI2_CUTOFF",
    "MAHALANOBIS_FLOOR",
    "MINIMUM_COVARIANCE_SAMPLES",
    "SATURATION_HUMIDITY_PERCENT",
    "SCALE_PERCENTILE",
    "CoherenceChannel",
    "CoherenceReference",
]

logger = logging.getLogger(__name__)

#: The four first differences §10.4 names, in a fixed order so the fitted
#: covariance and the scored matrix cannot disagree about which column is which.
COHERENCE_DELTA_COLUMNS: tuple[str, ...] = (
    "temperature_diff_1h",
    "pressure_diff_1h",
    "humidity_diff_1h",
    "vapour_pressure_diff_1h",
)

#: Saturation. Relative humidity above this is `e > e_s`, i.e. `Td > T`.
#:
#: The comparison is strict. Exactly 100 per cent is ordinary weather -- fog and
#: monsoon cloud hold RH there for hours at a time -- and `physics.dew_point`
#: documents the same boundary for the same reason.
SATURATION_HUMIDITY_PERCENT = 100.0

#: Where on the clean evidence distribution a normalising scale is taken. The
#: percentile §10.4 names, and the same one Channel A uses, so the two channels'
#: scores mean comparable things before the fusion weights them.
SCALE_PERCENTILE = 0.999


def _chi_squared_quantile_four_df(probability: float) -> float:
    """The `probability` quantile of a chi-squared distribution with 4 df.

    Derived rather than quoted. For even degrees of freedom the chi-squared
    survival function is elementary, and at `df = 4` it is

        P(X > x) = exp(-x/2)·(1 + x/2)

    which is inverted here by bisection. Computing it beats copying `18.467` out
    of a table for the reason §1.1 gives about hardcoded expected values: a
    transcription error in a constant is invisible, and this one sets the
    sensitivity floor of the project's differentiating channel.
    """
    target = 1.0 - probability
    low, high = 0.0, 1000.0
    for _ in range(200):
        middle = (low + high) / 2.0
        if math.exp(-middle / 2.0) * (1.0 + middle / 2.0) > target:
            low = middle
        else:
            high = middle
    return (low + high) / 2.0


#: The 99.9th percentile of the *squared* Mahalanobis distance under
#: multivariate normality over the four deltas -- the conventional cutoff for
#: "this point is not from that distribution".
MAHALANOBIS_CHI2_CUTOFF = _chi_squared_quantile_four_df(SCALE_PERCENTILE)

#: The floor under the fitted Mahalanobis scale, in distance rather than squared
#: distance. Published, not tuned -- it is the cutoff above, square-rooted. A
#: station whose clean deltas are unusually tight cannot make this view
#: hypersensitive; a noisy one still widens its own scale.
MAHALANOBIS_FLOOR = math.sqrt(MAHALANOBIS_CHI2_CUTOFF)

#: The fewest complete clean rows a robust covariance may be fitted from.
#:
#: `MinCovDet` searches for the subset of `(n + p + 1) / 2` points with the
#: smallest determinant, so below `2p + 1` that subset is no larger than `p`
#: itself and the covariance it produces is singular by construction. This is
#: the smallest sample size at which the estimator can return something
#: invertible, not a preference about how much data is enough.
MINIMUM_COVARIANCE_SAMPLES = 2 * len(COHERENCE_DELTA_COLUMNS) + 1


@dataclass(frozen=True)
class CoherenceReference:
    """Everything `fit` learned from one station's clean record.

    `covariance` is `None` when the robust fit was not possible -- too few
    complete rows, or a degenerate cloud with no invertible covariance. The
    Mahalanobis view is then silent rather than wrong, and `fit` says so in the
    log, because a differentiating channel that has quietly stopped
    differentiating is the most expensive silent failure this project could
    have.
    """

    delta_e_scale: float
    mahalanobis_scale: float
    covariance: MinCovDet | None


class CoherenceChannel:
    """`s_D` -- the thermodynamic coherence channel.

    Fitted on one station's **clean** feature frame, then applied. Both steps
    want the output of `features.build_features`: the channel reads the first
    differences the library already computes rather than differencing again.
    """

    def __init__(self, *, random_state: int = 0) -> None:
        # `MinCovDet` subsamples, so it needs a seed to be reproducible. PROP-05
        # requires a fixed seed to give byte-identical output, and a benchmark
        # whose numbers move between runs compares to nothing.
        self._random_state = random_state
        self._reference: CoherenceReference | None = None

    @property
    def channel(self) -> EvidenceChannel:
        return EvidenceChannel.COHERENCE

    @property
    def reference(self) -> CoherenceReference:
        """What `fit` learned. Raises if it has not been called."""
        if self._reference is None:
            raise RuntimeError(
                "CoherenceChannel has not been fitted. Call fit() on clean data "
                "for this station first -- an unnormalised score is not a score."
            )
        return self._reference

    # -- fitting ------------------------------------------------------------

    def fit(self, clean: pl.DataFrame) -> None:
        """Learn the `|Δe|` scale and the robust covariance from clean data.

        Args:
            clean: One station's feature frame, containing **no known faults**.
                A reference contaminated by the faults it is meant to reveal is
                a reference that hides them.

        Raises:
            ValueError: If a column the channel reads is absent -- which means
                raw observations were passed where a feature frame was wanted.
        """
        self._require_columns(clean)

        delta_e_scale = _clean_percentile(_delta_e(clean))
        covariance = self._fit_covariance(clean)

        if covariance is None:
            mahalanobis_scale = MAHALANOBIS_FLOOR
        else:
            mahalanobis_scale = max(
                _clean_percentile(_mahalanobis(clean, covariance)), MAHALANOBIS_FLOOR
            )

        # Replaced wholesale rather than merged: refitting is how one channel
        # object moves between stations, and a blend of two stations' references
        # describes neither.
        self._reference = CoherenceReference(
            delta_e_scale=delta_e_scale,
            mahalanobis_scale=mahalanobis_scale,
            covariance=covariance,
        )

    def _fit_covariance(self, clean: pl.DataFrame) -> MinCovDet | None:
        """The robust covariance of the four deltas, or `None` if unobtainable.

        Every failure here is degeneracy in the clean record rather than a bug,
        and every one of them is logged at warning level. A silently disabled
        differentiator would be indistinguishable from a working one right up
        until the results table.
        """
        matrix = _delta_matrix(clean)
        if matrix.shape[0] < MINIMUM_COVARIANCE_SAMPLES:
            logger.warning(
                "coherence: %d complete clean rows is below the %d a robust "
                "covariance needs; the Mahalanobis view will be silent",
                matrix.shape[0],
                MINIMUM_COVARIANCE_SAMPLES,
            )
            return None

        try:
            # A degenerate cloud makes `MinCovDet` warn rather than raise, and
            # that warning is the only signal its output is meaningless. Turning
            # warnings into errors here makes the promise in production code
            # rather than relying on pytest's `filterwarnings = error` to catch
            # it, which would leave the runtime path unprotected.
            with warnings.catch_warnings():
                warnings.simplefilter("error")
                estimator = MinCovDet(random_state=self._random_state).fit(matrix)
            distances = estimator.mahalanobis(matrix)
        except (ValueError, Warning, np.linalg.LinAlgError) as error:
            logger.warning(
                "coherence: no robust covariance could be fitted (%s); the "
                "Mahalanobis view will be silent",
                error,
            )
            return None

        if not bool(np.all(np.isfinite(distances))):
            logger.warning(
                "coherence: the fitted covariance produces non-finite distances "
                "on its own training rows; the Mahalanobis view will be silent"
            )
            return None
        return estimator

    # -- scoring ------------------------------------------------------------

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        """Score every row, one `s_D` per observation.

        The three views combine by maximum, so the hard violation short-circuits
        without needing a branch: `1.0` is already the largest value any view can
        return. Averaging would let two quiet views talk an impossible reading
        down, which is the failure §10.4 builds a multivariate detector to avoid.
        """
        reference = self.reference
        self._require_columns(frame)

        violation = _supersaturation(frame)
        delta_e = _delta_e(frame)

        evidence: dict[str, pl.Series] = {"supersaturation": violation, "delta_e": delta_e}
        views = [violation, saturate(delta_e, scale=reference.delta_e_scale)]

        if reference.covariance is not None:
            distance = _mahalanobis(frame, reference.covariance)
            evidence["mahalanobis"] = distance
            views.append(saturate(distance, scale=reference.mahalanobis_scale))

        return ChannelOutput(channel=self.channel, score=combine_max(views), evidence=evidence)

    # -- input checking -----------------------------------------------------

    def _require_columns(self, frame: pl.DataFrame) -> None:
        required = ["humidity", *COHERENCE_DELTA_COLUMNS]
        missing = [name for name in required if name not in frame.columns]
        if missing:
            raise ValueError(
                f"CoherenceChannel needs the feature library's columns and is "
                f"missing {missing}. Pass the output of build_features(), not raw "
                f"observations -- this channel reads the first differences the "
                f"library computes rather than differencing again."
            )


# ---------------------------------------------------------------------------
# the three views, shared by fit and score so both measure the same thing
# ---------------------------------------------------------------------------


def _supersaturation(frame: pl.DataFrame) -> pl.Series:
    """`1.0` where `RH > 100`, `0.0` where it is readable and not, else `None`.

    Already a score rather than an unbounded magnitude, because the condition is
    categorical: the observation is either thermodynamically possible or it is
    not, and how far past 100 per cent a broken sensor read says nothing more.
    """
    humidity = pl.col("humidity").cast(pl.Float64)
    expr = (
        pl.when(humidity.is_null() | humidity.is_nan().fill_null(value=False))
        .then(None)
        .when(humidity > SATURATION_HUMIDITY_PERCENT)
        .then(1.0)
        .otherwise(0.0)
    )
    return frame.select(expr.cast(pl.Float64).alias("supersaturation"))["supersaturation"]


def _delta_e(frame: pl.DataFrame) -> pl.Series:
    """`|Δe|`, the hourly change in vapour pressure, in hPa.

    Absolute because direction is not incoherence: vapour vanishing is as
    impossible as vapour appearing. Cast before `abs` -- a column that is null
    all the way down, a sensor dead for the whole frame, carries polars' `Null`
    dtype, on which `abs` is undefined, and the channel would raise on exactly
    the input it most needs to survive (ADR-0021 found this in Channel A).
    """
    return frame.select(pl.col("vapour_pressure_diff_1h").cast(pl.Float64).abs().alias("delta_e"))[
        "delta_e"
    ]


def _delta_matrix(clean: pl.DataFrame) -> Any:
    """The four deltas as a dense matrix, keeping only fully-observed rows.

    A row missing one delta cannot be placed in a four-dimensional cloud at all,
    and imputing the gap would invent the very coherence the channel measures.
    """
    selected = clean.select([pl.col(name).cast(pl.Float64) for name in COHERENCE_DELTA_COLUMNS])
    matrix = np.asarray(selected.to_numpy(), dtype=np.float64)
    if matrix.size == 0:
        return np.empty((0, len(COHERENCE_DELTA_COLUMNS)), dtype=np.float64)
    return matrix[np.all(np.isfinite(matrix), axis=1)]


def _mahalanobis(frame: pl.DataFrame, covariance: MinCovDet) -> pl.Series:
    """Robust Mahalanobis distance per row; `None` where a delta is missing.

    Distance rather than squared distance, so the scale it is normalised against
    shares units with the chi-squared floor it is compared with, and so that
    doubling the distance doubles the evidence rather than quadrupling it.
    """
    selected = frame.select([pl.col(name).cast(pl.Float64) for name in COHERENCE_DELTA_COLUMNS])
    matrix = np.asarray(selected.to_numpy(), dtype=np.float64)
    complete = np.all(np.isfinite(matrix), axis=1)

    distances = np.full(frame.height, np.nan, dtype=np.float64)
    if bool(np.any(complete)):
        squared = covariance.mahalanobis(matrix[complete])
        distances[complete] = np.sqrt(np.clip(squared, 0.0, None))

    scored: list[float | None] = [
        float(value) if ok and math.isfinite(value) else None
        for ok, value in zip(complete, distances, strict=True)
    ]
    return pl.Series("mahalanobis", scored, dtype=pl.Float64)


def _clean_percentile(evidence: pl.Series) -> float:
    """The clean distribution's `SCALE_PERCENTILE`, or `0.0` if there is none.

    No floor is applied here, and that is a deliberate difference from Channel
    A. Each of A's views is a dimensionless statistic with a published
    "interesting" value to floor at -- 3.5 modified sigmas, 1.5 IQRs, 3 sigma.
    `|Δe|` has no such cutoff: it is a physical magnitude in hPa, and any floor
    under it would be a number chosen rather than derived, which §1.1 forbids. A
    station whose clean `Δe` never moves is handled by `saturate`'s documented
    degenerate branch instead, which scores no evidence rather than infinite
    sensitivity. The Mahalanobis scale *is* floored, by its caller, because
    chi-squared supplies the cutoff `|Δe|` lacks.
    """
    measured = evidence.drop_nulls()
    if measured.len() == 0:
        return 0.0
    percentile = measured.quantile(SCALE_PERCENTILE, interpolation="linear")
    if not isinstance(percentile, int | float):
        return 0.0
    return max(float(percentile), 0.0)
