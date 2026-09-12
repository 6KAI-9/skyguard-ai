"""§14.4's real-label agreement layer -- NOAA's verdict against SkyGuard's.

ROADMAP §14.4 calls this "the differentiating move": ISD ships per-observation QC
flags assigned by an operational system to *real* observations, which converts the
hardest judge question ("your faults are synthetic, so how do you know it works?")
from a weakness into a prepared strength. The protocol is fixed in **ADR-0033**,
written before the first number existed.

**Why enrichment and not precision.** NOAA flags a very small fraction of a percent
of this network's rows, and the detector's operating point was chosen to maximise F1
against FaultLab's injected fault rate, which is far higher by construction.
Precision against a label set of that prevalence is therefore near zero by
arithmetic whatever the detector does, and F1 inherits that. Quoting either as the
headline would be a misleading answer to the question this evaluation exists to
answer. The quantity that carries information is whether SkyGuard's flags are
*concentrated* among the rows NOAA called suspect -- the detection rate on
ISD-positive rows against the detector's own flag rate on the same record.

**What this module deliberately does not know.** NOAA's quality-code alphabet lives
in `scripts/isd_format.py`, where it was transcribed from the format document
(ADR-0014 decision 2). Everything here works on **boolean masks**: the runner
translates codes to booleans and this module does statistics. Importing `scripts/`
from `backend/app/` would invert the layering and put the translation outside the
type-checked, coverage-floored surface.

**What it also does not do: adjudicate.** `sample_disagreements` prepares rows for a
human. §14.4's audit of disagreements is the one item in §14 that deliberately needs
human judgement, and an agent grading its own detector's disagreements against its
own yardstick would be worth nothing (ADR-0033 decision 7).
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import polars as pl

from app.eval.significance import ALPHA

__all__ = [
    "AUDIT_CELLS",
    "EnrichmentResult",
    "SourceAgreement",
    "any_positive",
    "fisher_enrichment",
    "sample_disagreements",
    "source_agreement",
]

#: The two directions of disagreement §14.4 asks to be hand-classified.
#: `missed` is NOAA-suspect and SkyGuard-silent; `extra` is SkyGuard-flagged and
#: NOAA-clean. Named rather than inlined because both the runner and the results
#: file key off them, and a typo in one of those is a silently empty audit.
AUDIT_CELLS: tuple[str, ...] = ("missed", "extra")


@dataclass(frozen=True)
class EnrichmentResult:
    """Agreement between two independent verdicts on the same rows.

    `enrichment` is `detection_rate / base_rate`: how much more often SkyGuard
    flags a row NOAA called suspect than it flags a row at all. It is `None`
    rather than `0.0` whenever it is undefined -- no positives to detect, or a
    detector that flagged nothing -- because a station with no flags must
    contribute no rate, and a zero would drag a pooled figure down with a number
    that was never measured.
    """

    rows: int
    positives: int
    flagged: int
    flagged_positives: int
    detection_rate: float | None
    base_rate: float
    enrichment: float | None
    p_value: float
    significant: bool


@dataclass(frozen=True)
class SourceAgreement:
    """How closely two records of the same variable agree where both are present.

    ADR-0033 decision 1 joins NOAA's flags onto the Meteostat record by
    `(station, time)`. That join is only meaningful if the two sources carry the
    same observation, so the runner **measures** this on every run and writes it
    into the results file rather than asserting it once in prose.
    """

    variable: str
    compared: int
    identical: int
    within_tolerance: int
    tolerance: float
    max_abs_difference: float | None
    mean_abs_difference: float | None


def _as_flags(series: pl.Series) -> pl.Series:
    """A null verdict is not a flag -- the rule every other runner here uses."""
    return series.cast(pl.Boolean).fill_null(value=False)


def any_positive(masks: Mapping[str, pl.Series]) -> pl.Series:
    """ADR-0033 decision 2: a row is positive if **any** variable is flagged.

    A disjunction, not a sum. A row NOAA flagged on both temperature and dew point
    is one bad row, and counting it twice would inflate the positive base that
    every rate here is computed against.
    """
    if not masks:
        raise ValueError("any_positive: needs at least one variable mask")

    lengths = {name: len(series) for name, series in masks.items()}
    if len(set(lengths.values())) > 1:
        raise ValueError(f"any_positive: every mask must be the same length; got {lengths}")

    combined: pl.Series | None = None
    for _, series in sorted(masks.items()):
        flags = _as_flags(series)
        combined = flags if combined is None else (combined | flags)
    if combined is None:  # pragma: no cover -- the empty mapping is rejected above
        raise ValueError("any_positive: needs at least one variable mask")
    return combined.rename("positive")


def _hypergeometric_upper_tail(rows: int, positives: int, flagged: int, observed: int) -> float:
    """`P(X >= observed)` for `X ~ Hypergeometric(rows, positives, flagged)`.

    Computed in exact integers, the same way `mcnemar_drop` computes its binomial
    tail, so the p-value carries no floating-point accumulation and a reader can
    check it against the fraction by hand. scipy is not a dependency of this
    project and is not being added for one test.
    """
    ceiling = min(positives, flagged)
    tail = sum(
        math.comb(positives, i) * math.comb(rows - positives, flagged - i)
        for i in range(observed, ceiling + 1)
    )
    return tail / math.comb(rows, flagged)


def fisher_enrichment(flagged: pl.Series, positive: pl.Series) -> EnrichmentResult:
    """One-sided Fisher exact test for "SkyGuard's flags concentrate on NOAA's".

    The null is independence: SkyGuard flags ISD-positive rows at the same rate it
    flags anything. The alternative is one-sided because the claim being tested is
    agreement, and a detector that *avoids* NOAA's flags is a finding to report
    rather than a hypothesis to pass.
    """
    if len(flagged) != len(positive):
        raise ValueError(
            f"fisher_enrichment: masks must be the same length; "
            f"got {len(flagged)} and {len(positive)}"
        )
    if len(flagged) == 0:
        raise ValueError("fisher_enrichment: cannot measure agreement on an empty record")

    flags = _as_flags(flagged)
    truths = _as_flags(positive)

    rows = len(flags)
    positives = int(truths.sum())
    flagged_rows = int(flags.sum())
    flagged_positives = int((flags & truths).sum())

    base_rate = flagged_rows / rows
    detection_rate = flagged_positives / positives if positives else None
    enrichment = (
        detection_rate / base_rate if detection_rate is not None and base_rate > 0 else None
    )
    p_value = _hypergeometric_upper_tail(rows, positives, flagged_rows, flagged_positives)

    return EnrichmentResult(
        rows=rows,
        positives=positives,
        flagged=flagged_rows,
        flagged_positives=flagged_positives,
        detection_rate=detection_rate,
        base_rate=base_rate,
        enrichment=enrichment,
        p_value=p_value,
        significant=p_value < ALPHA,
    )


def source_agreement(
    left: pl.Series, right: pl.Series, *, variable: str, tolerance: float
) -> SourceAgreement:
    """Evidence for ADR-0033 decision 1's join, measured rather than assumed.

    Rows missing on either side are **excluded**, not counted as agreement. Sparse
    coverage scoring as a validated join is exactly the failure this guards: the
    join would look perfect precisely where there is nothing to compare.
    """
    if len(left) != len(right):
        raise ValueError(
            f"source_agreement: series must be the same length; got {len(left)} and {len(right)}"
        )

    both = pl.DataFrame({"left": left, "right": right}).drop_nulls()
    compared = both.height
    if compared == 0:
        return SourceAgreement(
            variable=variable,
            compared=0,
            identical=0,
            within_tolerance=0,
            tolerance=tolerance,
            max_abs_difference=None,
            mean_abs_difference=None,
        )

    difference = (both["left"] - both["right"]).abs()
    return SourceAgreement(
        variable=variable,
        compared=compared,
        identical=int((difference == 0.0).sum()),
        within_tolerance=int((difference <= tolerance).sum()),
        tolerance=tolerance,
        max_abs_difference=float(difference.max()),  # type: ignore[arg-type]
        mean_abs_difference=float(difference.mean()),  # type: ignore[arg-type]
    )


def sample_disagreements(
    frame: pl.DataFrame, *, per_cell: int, seed: int
) -> dict[str, pl.DataFrame]:
    """Draw §14.4's hand-audit sample from both directions of disagreement.

    Returns whole rows, not indices, so the human classifying them sees the
    observation and its context rather than a row number. The draw is seeded and
    the result is returned **in the frame's own order**, because §14.6 byte-compares
    results files across runs and a shuffled sample would fail a reproduction for a
    reason that is not a defect.
    """
    missing = {"flagged", "positive"} - set(frame.columns)
    if missing:
        raise ValueError(f"sample_disagreements: frame is missing {sorted(missing)}")
    if per_cell < 0:
        raise ValueError(f"sample_disagreements: per_cell must not be negative; got {per_cell}")

    flags = _as_flags(frame["flagged"])
    truths = _as_flags(frame["positive"])
    cells = {
        "missed": truths & ~flags,
        "extra": flags & ~truths,
    }

    rng = np.random.default_rng(seed)
    sampled: dict[str, pl.DataFrame] = {}
    for cell in AUDIT_CELLS:
        candidates = frame.filter(cells[cell])
        if candidates.height <= per_cell:
            sampled[cell] = candidates
            continue
        chosen = np.sort(rng.choice(candidates.height, size=per_cell, replace=False))
        sampled[cell] = candidates[chosen]
    return sampled
