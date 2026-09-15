"""§12.1's comparison -- the rule tree against the supervised model (ADR-0045).

§12.1: "Report the confusion matrix on the sealed test set and compare against Stage 1.
If the tree wins, ship the tree -- and say that you measured it." This module is how
"compare" and "wins" are computed, fixed before either classifier was scored.

**Only single-type fault rows have a truth** (decision 1). A row under two different
fault types has no single right answer and is set aside, not guessed at.

**`UNKNOWN` is a miss, not a pass** (decision 4). It counts against recall for the row's
true class and is not a prediction of any class, so it cannot lift precision. Macro-F1
over the nine classes is the primary figure, because a row-weighted one would be a
calibration-offset score.

**Rows are resampled by fault window** (decision 5). The hours of one drift are not
independent evidence, so the bootstrap draws whole windows, and both classifiers are
scored on the same draw.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import polars as pl

from app.eval.harness import BENCHMARK_SEED
from app.schemas.common import FaultType, RootCauseType

__all__ = [
    "FAULT_CLASSES",
    "ClassScore",
    "RowTruth",
    "Scorecard",
    "WindowBootstrap",
    "as_root_cause",
    "bootstrap_difference",
    "row_truth",
    "scorecard",
]

IntArray = npt.NDArray[np.int64]
BoolArray = npt.NDArray[np.bool_]
FloatArray = npt.NDArray[np.float64]

#: The nine fault classes: every tree output except its `UNKNOWN` fallthrough.
FAULT_CLASSES: tuple[str, ...] = tuple(
    member.value for member in RootCauseType if member is not RootCauseType.UNKNOWN
)
_UNKNOWN = RootCauseType.UNKNOWN.value
_INDEX = {name: index for index, name in enumerate(FAULT_CLASSES)}

#: FaultLab injects the multivariate case under §9.1's spelling; §12.1 names it differently.
_SPELLING = {FaultType.MULTIVARIATE.value: RootCauseType.MULTIVARIATE_INCONSISTENCY.value}

#: One-sided 95%: the lower bound is the 5th percentile of the resampled differences.
#: <!-- threshold: ADR-0045 decision 5 -->
LOWER_QUANTILE = 0.05

#: <!-- threshold: ADR-0045 decision 5 -->
RESAMPLES = 2000


def as_root_cause(fault_type: str) -> str:
    """FaultLab's `fault_type` in §12.1's spelling."""
    if fault_type not in {member.value for member in FaultType}:
        raise ValueError(f"root_cause_eval: {fault_type} is not a FaultLab fault type")
    return _SPELLING.get(fault_type, fault_type)


@dataclass(frozen=True, slots=True)
class RowTruth:
    """Per row: the fault class, the window it belongs to, and whether it was ambiguous."""

    classes: list[str | None]
    windows: IntArray
    ambiguous: BoolArray


def row_truth(times: pl.Series, labels: pl.DataFrame) -> RowTruth:
    """Which fault class each row carries, and which labelled window it belongs to.

    Window ids are label row indices. Labels are applied earliest first, so a row under
    several windows of one type belongs to the earliest; a row under two different types
    is ambiguous and gets neither a class nor a window. `t_end` is inclusive.
    """
    rows = times.len()
    codes = np.full(rows, -1, dtype=np.int64)
    windows = np.full(rows, -1, dtype=np.int64)
    ambiguous = np.zeros(rows, dtype=np.bool_)
    ordered = labels.with_row_index("_label").sort(["t_start", "_label"])
    for label in ordered.iter_rows(named=True):
        code = _INDEX[as_root_cause(label["fault_type"])]
        inside = ((times >= label["t_start"]) & (times <= label["t_end"])).to_numpy()
        ambiguous |= inside & (codes >= 0) & (codes != code)
        fresh = inside & (codes < 0)
        codes[fresh] = code
        windows[fresh] = int(label["_label"])
    windows[ambiguous] = -1
    classes = [
        None if code < 0 or bool(unclear) else FAULT_CLASSES[int(code)]
        for code, unclear in zip(codes, ambiguous, strict=True)
    ]
    return RowTruth(classes=classes, windows=windows, ambiguous=ambiguous)


@dataclass(frozen=True, slots=True)
class ClassScore:
    """One class. `None` where the figure has no denominator, never a stand-in zero."""

    support: int
    predicted: int
    precision: float | None
    recall: float | None
    f1: float | None


@dataclass(frozen=True, slots=True)
class Scorecard:
    """Everything decision 4 reports beside the headline, so one figure hides nothing."""

    rows: int
    macro_f1: float | None
    per_class: dict[str, ClassScore]
    confusion: dict[str, dict[str, int]]
    unknown_rate: float | None
    answered_accuracy: float | None


def _codes(truth: Sequence[str], predicted: Sequence[str]) -> tuple[IntArray, IntArray]:
    if len(truth) != len(predicted):
        raise ValueError("root_cause_eval: truth and predictions differ in length")
    for name in truth:
        if name not in _INDEX:
            raise ValueError(f"root_cause_eval: {name} is not one of the nine fault classes")
    unknown = len(FAULT_CLASSES)
    for name in predicted:
        if name not in _INDEX and name != _UNKNOWN:
            raise ValueError(f"root_cause_eval: {name} is not a root-cause output")
    true_codes = np.array([_INDEX[name] for name in truth], dtype=np.int64)
    predicted_codes = np.array([_INDEX.get(name, unknown) for name in predicted], dtype=np.int64)
    return true_codes, predicted_codes


def _counts(
    true_codes: IntArray, predicted_codes: IntArray, groups: IntArray, width: int
) -> IntArray:
    """Per group, per class: true positives, predictions and support -- shape (groups, 3, K)."""
    classes = len(FAULT_CLASSES)
    counts = np.zeros((width, 3, classes), dtype=np.int64)
    hit = predicted_codes == true_codes
    np.add.at(counts[:, 0, :], (groups[hit], true_codes[hit]), 1)
    named = predicted_codes < classes
    np.add.at(counts[:, 1, :], (groups[named], predicted_codes[named]), 1)
    np.add.at(counts[:, 2, :], (groups, true_codes), 1)
    return counts


def _macro(totals: IntArray) -> FloatArray:
    """Macro-F1 per leading row of `(..., 3, K)` totals; NaN where no class has support.

    Uses F1 = 2 TP / (predicted + support), which is zero when TP is zero and is never
    divided by nothing for a class with support.
    """
    true_positives, predicted, support = totals[..., 0, :], totals[..., 1, :], totals[..., 2, :]
    present = support > 0
    f1 = np.where(present, 2.0 * true_positives / np.maximum(predicted + support, 1), 0.0)
    counted = present.sum(axis=-1)
    with np.errstate(invalid="ignore", divide="ignore"):
        macro = np.where(counted > 0, f1.sum(axis=-1) / np.maximum(counted, 1), np.nan)
    return np.asarray(macro, dtype=np.float64)


def scorecard(truth: Sequence[str], predicted: Sequence[str]) -> Scorecard:
    """Macro-F1, per-class figures, the confusion matrix, and the abstention figures."""
    true_codes, predicted_codes = _codes(truth, predicted)
    rows = len(truth)
    counts = _counts(true_codes, predicted_codes, np.zeros(rows, dtype=np.int64), 1)[0]
    macro = float(_macro(counts))

    per_class: dict[str, ClassScore] = {}
    for index, name in enumerate(FAULT_CLASSES):
        hits, said, support = (int(value) for value in counts[:, index])
        per_class[name] = ClassScore(
            support=support,
            predicted=said,
            precision=hits / said if said else None,
            recall=hits / support if support else None,
            f1=2.0 * hits / (said + support) if support else None,
        )

    columns = (*FAULT_CLASSES, _UNKNOWN)
    confusion = {name: dict.fromkeys(columns, 0) for name in FAULT_CLASSES}
    for true_name, predicted_name in zip(truth, predicted, strict=True):
        confusion[true_name][predicted_name] += 1

    answered = int(np.sum(predicted_codes < len(FAULT_CLASSES)))
    correct = int(np.sum(predicted_codes == true_codes))
    return Scorecard(
        rows=rows,
        macro_f1=None if np.isnan(macro) else macro,
        per_class=per_class,
        confusion=confusion,
        unknown_rate=(rows - answered) / rows if rows else None,
        answered_accuracy=correct / answered if answered else None,
    )


@dataclass(frozen=True, slots=True)
class WindowBootstrap:
    """Candidate minus incumbent macro-F1, and its one-sided lower bound over windows."""

    difference: float
    lower: float
    resamples: int
    windows: int


def bootstrap_difference(
    truth: Sequence[str],
    incumbent: Sequence[str],
    candidate: Sequence[str],
    windows: IntArray,
    *,
    resamples: int = RESAMPLES,
    seed: int = BENCHMARK_SEED,
) -> WindowBootstrap:
    """ADR-0045 decision 5: resample fault windows, score both classifiers on each draw."""
    if bool(np.any(windows < 0)):
        raise ValueError("root_cause_eval: every scored row must belong to a fault window")
    true_codes, incumbent_codes = _codes(truth, incumbent)
    _, candidate_codes = _codes(truth, candidate)
    _, inverse = np.unique(windows, return_inverse=True)
    groups = np.asarray(inverse, dtype=np.int64)
    width = int(groups.max()) + 1 if groups.size else 0

    incumbent_counts = _counts(true_codes, incumbent_codes, groups, width)
    candidate_counts = _counts(true_codes, candidate_codes, groups, width)
    difference = float(_macro(candidate_counts.sum(axis=0)) - _macro(incumbent_counts.sum(axis=0)))

    rng = np.random.default_rng(seed)
    draws = np.stack(
        [np.bincount(rng.integers(0, width, size=width), minlength=width) for _ in range(resamples)]
    )
    resampled = _macro(np.einsum("rw,wck->rck", draws, candidate_counts)) - _macro(
        np.einsum("rw,wck->rck", draws, incumbent_counts)
    )
    lower = float(np.quantile(resampled[np.isfinite(resampled)], LOWER_QUANTILE))
    return WindowBootstrap(difference=difference, lower=lower, resamples=resamples, windows=width)
