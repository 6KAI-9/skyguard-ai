"""§11.1's isotonic calibration -- what turns an anomaly score into a probability.

ROADMAP §11.1: "isotonic regression on val. Only after calibration may you use the
word **probability** in the UI. Before that, it is an *anomaly score*." §15's payload
carries `calibrated_probability` beside `score` precisely so the two can never be
confused, and this module is what makes the first of them legitimate.

**What makes this safe to add late** (ADR-0034 decision 6, as corrected by its own
tests). Isotonic regression is monotone non-decreasing, so it never **inverts** a pair
-- but it freely **merges** them, collapsing many distinct scores onto few distinct
probabilities. Order preservation is therefore strictly weaker than metric
preservation: average precision, which depends on resolution inside a tie, does move.

So the reason §14.3's *frozen* ablation baseline (ADR-0030), the guard row and §14.4's
real-label evaluation all stay valid is not that calibration cannot move a number. It
is that **they score the raw fused score and calibration does not replace it** -- §15's
payload carries `score` and `calibrated_probability` as two fields for exactly this
reason. A ranking metric computed on calibrated values is a different measurement from
the same metric on the raw score, and must never be reported as the same one.

**Why the fit is cross-fitted** (decision 3). The learned fusion's coefficients are
themselves fitted on `val`, so calibrating on `val` scores from that same fusion would
learn from in-sample, optimistically-separated scores and produce probabilities that
are over-confident on anything new -- the exact failure a calibrator exists to remove.
`time_blocks` provides the contiguous folds the runner uses to score each block with a
fusion that never saw it. Contiguous rather than random because neighbouring hours
share a fault window, a frozen run or a stretch of weather.

**Silence is not a probability.** A null score means the detector said nothing about
that row. It stays null through calibration -- mapping it to 0.0 would convert silence
into a confident claim that the row is almost certainly fine.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt
import polars as pl
from sklearn.isotonic import IsotonicRegression

__all__ = [
    "BANDS",
    "BAND_EDGES",
    "DEFAULT_BINS",
    "CalibrationReport",
    "IsotonicCalibrator",
    "ReliabilityBin",
    "band_occupancy",
    "band_of",
    "calibration_report",
    "time_blocks",
]

FloatArray = npt.NDArray[np.float64]
IntArray = npt.NDArray[np.int64]

#: §11.1's display band edges, verbatim. Lower-inclusive, upper-exclusive, with the
#: top band closed so that a calibrated 1.0 lands in "Critical" rather than falling
#: off the end of the scale.
#: <!-- threshold: ROADMAP §11.1's display bands, a product choice, not a measurement -->
BAND_EDGES: tuple[float, float, float, float, float] = (0.0, 0.30, 0.60, 0.80, 1.0)

#: The bands as `(name, lower, upper)`, in order.
BANDS: tuple[tuple[str, float, float], ...] = (
    ("Normal", BAND_EDGES[0], BAND_EDGES[1]),
    ("Watch", BAND_EDGES[1], BAND_EDGES[2]),
    ("Suspicious", BAND_EDGES[2], BAND_EDGES[3]),
    ("Critical", BAND_EDGES[3], BAND_EDGES[4]),
)

#: Bins for the reliability curve and the expected calibration error. Ten fixed-width
#: bins is the convention in the calibration literature and keeps the curve readable.
#: <!-- threshold: reliability-curve resolution, an input, not a measurement -->
DEFAULT_BINS = 10


@dataclass(frozen=True)
class ReliabilityBin:
    """One point on the reliability curve.

    `mean_predicted` and `observed_frequency` are `None` for an empty bin rather
    than `0.0`: nothing was measured there, and plotting a point at the origin
    would invent evidence.
    """

    lower: float
    upper: float
    count: int
    mean_predicted: float | None
    observed_frequency: float | None


@dataclass(frozen=True)
class CalibrationReport:
    """How well a set of probabilities matched what actually happened."""

    rows: int
    positives: int
    base_rate: float
    brier: float
    expected_calibration_error: float
    bins: list[ReliabilityBin]


def _usable(scores: pl.Series, truth: pl.Series) -> tuple[FloatArray, FloatArray]:
    """Scored rows only, as float arrays. An unscored row is not an opinion."""
    if len(scores) != len(truth):
        raise ValueError(
            f"calibration: scores and truth must be the same length; "
            f"got {len(scores)} and {len(truth)}"
        )
    frame = pl.DataFrame(
        {
            "score": scores.cast(pl.Float64).rename("score"),
            "truth": truth.cast(pl.Boolean).fill_null(value=False).rename("truth"),
        }
    ).drop_nulls("score")
    return (
        np.asarray(frame["score"].to_list(), dtype=np.float64),
        np.asarray(frame["truth"].to_list(), dtype=np.float64),
    )


class IsotonicCalibrator:
    """§11.1's calibrator: a monotone map from anomaly score to probability."""

    def __init__(self) -> None:
        self._model: IsotonicRegression | None = None

    @property
    def is_fitted(self) -> bool:
        return self._model is not None

    def fit(self, scores: pl.Series, truth: pl.Series) -> None:
        """Fit on `val`, per §11.1.

        The caller decides whether the scores handed in are out-of-fold;
        `time_blocks` exists so that it can make them so (ADR-0034 decision 3).
        """
        values, outcomes = _usable(scores, truth)
        if values.size == 0:
            raise ValueError("calibration: no scored rows to calibrate on")

        model = IsotonicRegression(y_min=0.0, y_max=1.0, increasing=True, out_of_bounds="clip")
        model.fit(values, outcomes)
        self._model = model

    def transform(self, scores: pl.Series) -> pl.Series:
        """Calibrated probabilities, with unscored rows left unscored."""
        if self._model is None:
            raise RuntimeError("calibration: the calibrator is not fitted")

        raw = scores.cast(pl.Float64)
        present = raw.is_not_null()
        if not bool(present.any()):
            return pl.Series("calibrated_probability", [None] * len(raw), dtype=pl.Float64)

        values = np.asarray(raw.fill_null(0.0).to_list(), dtype=np.float64)
        mapped = np.clip(np.asarray(self._model.predict(values), dtype=np.float64), 0.0, 1.0)
        return (
            pl.DataFrame({"mapped": mapped, "present": present})
            .select(
                pl.when(pl.col("present"))
                .then(pl.col("mapped"))
                .otherwise(None)
                .alias("calibrated_probability")
            )["calibrated_probability"]
            .cast(pl.Float64)
        )


def calibration_report(
    probabilities: pl.Series, truth: pl.Series, bins: int = DEFAULT_BINS
) -> CalibrationReport:
    """Brier score, expected calibration error and the full reliability curve.

    Brier is a **proper** scoring rule: it cannot be improved by shading every
    forecast toward the base rate, which an accuracy-style measure can. ECE is
    reported beside it because Brier folds calibration and discrimination together
    and a reader needs to see them apart.
    """
    if bins < 1:
        raise ValueError(f"calibration_report: needs at least one bin; got {bins}")

    values, outcomes = _usable(probabilities, truth)
    rows = int(values.size)
    if rows == 0:
        return CalibrationReport(0, 0, 0.0, 0.0, 0.0, [])

    edges = np.linspace(0.0, 1.0, bins + 1)
    # The top bin is closed, so a probability of exactly 1.0 is counted rather than
    # falling past the last edge.
    index = np.clip(np.digitize(values, edges[1:-1], right=False), 0, bins - 1)

    curve: list[ReliabilityBin] = []
    error = 0.0
    for position in range(bins):
        selected = index == position
        count = int(selected.sum())
        lower = float(edges[position])
        upper = float(edges[position + 1])
        if count == 0:
            curve.append(ReliabilityBin(lower, upper, 0, None, None))
            continue
        predicted = float(values[selected].mean())
        observed = float(outcomes[selected].mean())
        error += (count / rows) * abs(predicted - observed)
        curve.append(ReliabilityBin(lower, upper, count, predicted, observed))

    return CalibrationReport(
        rows=rows,
        positives=int(outcomes.sum()),
        base_rate=float(outcomes.mean()),
        brier=float(np.mean((values - outcomes) ** 2)),
        expected_calibration_error=error,
        bins=curve,
    )


def band_of(probability: float) -> str:
    """§11.1's display band for one calibrated probability."""
    for name, lower, upper in BANDS:
        if lower <= probability < upper:
            return name
    return BANDS[-1][0] if probability >= BAND_EDGES[-2] else BANDS[0][0]


def band_occupancy(probabilities: pl.Series, truth: pl.Series) -> dict[str, dict[str, Any]]:
    """How many rows landed in each §11.1 band, and how many were really faulted.

    A band is a claim made to an operator. "Critical" whose rows turn out faulted a
    third of the time is a broken promise, and no aggregate calibration number would
    show it (ADR-0034 decision 5).
    """
    values, outcomes = _usable(probabilities, truth)
    occupancy: dict[str, dict[str, Any]] = {}
    for name, lower, upper in BANDS:
        selected = (
            (values >= lower) & (values <= upper)
            if name == BANDS[-1][0]
            else (values >= lower) & (values < upper)
        )
        count = int(selected.sum())
        occupancy[name] = {
            "lower": lower,
            "upper": upper,
            "count": count,
            "observed_frequency": float(outcomes[selected].mean()) if count else None,
        }
    return occupancy


def time_blocks(times: pl.Series, folds: int) -> IntArray:
    """Contiguous fold indices in time order, for cross-fitted calibration.

    Contiguous rather than random (ADR-0034 decision 3): neighbouring hours share a
    fault window, a frozen run or a stretch of weather, so a random split would put
    a fault's own neighbours in the training half and understate the optimism the
    cross-fitting exists to measure.

    The returned array is in the caller's row order, not sorted order, so it can be
    used as a mask directly against the frame it came from.
    """
    if folds < 2:
        raise ValueError(f"time_blocks: cross-fitting needs at least two folds; got {folds}")

    rows = len(times)
    order = np.argsort(np.asarray(times.to_physical().to_list(), dtype=np.int64), kind="stable")
    blocks = np.empty(rows, dtype=np.int64)
    blocks[order] = np.minimum(np.arange(rows) * folds // max(rows, 1), folds - 1)
    return blocks
