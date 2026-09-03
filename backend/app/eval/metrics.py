"""The metrics every reported number is made of (ROADMAP §14.2).

§14.3's ablation table has fourteen rows and five columns, and every cell in it
comes through this module. That is the point: a metric implemented once and
scored identically for the fixed threshold and for the full hybrid is a fair
comparison, and a metric reimplemented per model is not a comparison at all.

Four conventions are stated here rather than left to each call site, because
each one changes what a number *means*:

**An undefined metric is `None`, never `0.0`.** Precision with nothing flagged
is not "perfectly bad", it is not measurable, and the two read identically in a
table a judge is scanning. `None` forces the report to say "n/a" and forces the
reader to notice.

**Fault windows are inclusive of `t_end`; extreme-event windows are half-open.**
The asymmetry is not an oversight -- the two come from different producers.
FaultLab labels record the rows the injection actually touched, so `t_end` is
the last faulted row (`labels.py`). The holdout windows in `HOLDOUT.json` are
written on day boundaries, so an inclusive end would pull in the first
observation of the next day and make consecutive windows overlap by one row.

**The median detection delay is taken over detected events only**, with the
detected count reported beside it. Scoring a miss as a very large delay blends
"slow" and "missed" into one number that means neither, and the misses are
already reported by the detection rate.

**A window covering no observation is an error, not an empty result.** It means
the labels and the observations do not correspond, and both directions of that
mistake are silent: an unmatched fault window depresses the detection rate of a
detector that was never shown the rows, and an unmatched extreme window counts
as preserved and inflates EEPR -- §14.2's signature metric -- in the one
direction nobody would think to check.
"""

from __future__ import annotations

import datetime as dt
import statistics
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import polars as pl

__all__ = [
    "SAMPLES_PER_STATION_DAY",
    "EventGroup",
    "EventMetrics",
    "ExtremePreservation",
    "PointwiseMetrics",
    "average_precision",
    "event_metrics",
    "extreme_preservation",
    "false_alarm_rate_per_station_day",
    "faulted_row_mask",
    "pointwise_metrics",
    "pool_event_metrics",
    "pool_extreme_preservation",
]

#: Rows per station-day at the hourly sampling the vendored network uses (§6.2).
#: Exposed as a default rather than buried inside the false-alarm rate, because
#: the same twenty-four rows are one day at hourly sampling and four hours at
#: the ten-minute sampling a real AWS may deliver.
SAMPLES_PER_STATION_DAY = 24


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _as_bool(series: pl.Series, name: str) -> pl.Series:
    """Coerce to a Boolean column, rejecting nulls.

    A null flag is neither a detection nor a rejection, and every metric below
    would have to invent an answer for it. The caller decides -- by filling or
    by excluding the row -- rather than the metric deciding silently.
    """
    if series.null_count():
        raise ValueError(f"{name} contains {series.null_count()} null values; fill or drop them")
    return series.cast(pl.Boolean)


def _require_same_length(left: pl.Series, right: pl.Series, names: tuple[str, str]) -> None:
    if left.len() != right.len():
        raise ValueError(
            f"{names[0]} has length {left.len()} but {names[1]} has length {right.len()}; "
            "they must describe the same observations"
        )


def _ratio(numerator: int, denominator: int) -> float | None:
    """`None` when the denominator is empty -- see the module docstring."""
    return numerator / denominator if denominator else None


def _label_windows(labels: pl.DataFrame) -> Iterator[tuple[dt.datetime, dt.datetime]]:
    if labels.height == 0:
        return
    yield from zip(labels["t_start"], labels["t_end"], strict=True)


def _closed_window(times: pl.Series, start: dt.datetime, end: dt.datetime) -> pl.Series:
    """Rows in `[start, end]` -- FaultLab's inclusive labelling convention."""
    return (times >= start) & (times <= end)


def _half_open_window(times: pl.Series, start: dt.datetime, end: dt.datetime) -> pl.Series:
    """Rows in `[start, end)` -- the day-boundary convention of the holdout."""
    return (times >= start) & (times < end)


def _positions(mask: pl.Series) -> np.ndarray[Any, Any]:
    return np.flatnonzero(mask.to_numpy())


# ---------------------------------------------------------------------------
# Ground truth
# ---------------------------------------------------------------------------


def faulted_row_mask(times: pl.Series, labels: pl.DataFrame) -> pl.Series:
    """Which observations FaultLab injected into.

    Overlapping windows are a union, not a sum: a row touched by two injections
    is one faulted row, and counting it twice would inflate the denominator of
    every rate computed from it.
    """
    mask = pl.Series("faulted", [False] * times.len(), dtype=pl.Boolean)
    for start, end in _label_windows(labels):
        mask = mask | _closed_window(times, start, end)
    return mask.rename("faulted")


# ---------------------------------------------------------------------------
# Point-wise metrics
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PointwiseMetrics:
    """Per-observation precision, recall and F1, with the counts behind them.

    The three counts are reported alongside the three rates because a rate
    computed from four events and a rate computed from four thousand read the
    same on a slide.
    """

    true_positives: int
    false_positives: int
    false_negatives: int
    precision: float | None
    recall: float | None
    f1: float | None


def pointwise_metrics(flagged: pl.Series, truth: pl.Series) -> PointwiseMetrics:
    """Score a flag column against a faulted-row mask, row for row."""
    _require_same_length(flagged, truth, ("flagged", "truth"))
    calls = _as_bool(flagged, "flagged")
    actual = _as_bool(truth, "truth")

    true_positives = int((calls & actual).sum())
    false_positives = int((calls & ~actual).sum())
    false_negatives = int((~calls & actual).sum())

    precision = _ratio(true_positives, true_positives + false_positives)
    recall = _ratio(true_positives, true_positives + false_negatives)
    f1: float | None
    if precision is None or recall is None:
        # Undefined, not zero: one of the two halves was never measurable.
        f1 = None
    elif precision + recall == 0.0:
        # Both halves are defined and both are zero -- the detector flagged,
        # and flagged nothing right. That is a measured zero, and it stays one.
        f1 = 0.0
    else:
        f1 = 2 * precision * recall / (precision + recall)

    return PointwiseMetrics(
        true_positives=true_positives,
        false_positives=false_positives,
        false_negatives=false_negatives,
        precision=precision,
        recall=recall,
        f1=f1,
    )


def average_precision(scores: pl.Series, truth: pl.Series) -> float | None:
    """PR-AUC by the interpolation-free definition: the mean of the precision
    at every rank holding a positive.

    Rows with a **null score are excluded from the ranking entirely**, not
    ranked last. A null score means the detector said nothing -- its features
    are still inside a warm-up window (`rolling.py`) -- and a row it was never
    shown should neither reward nor penalise it.

    Ties are broken by original row order, so the number is reproducible.
    """
    _require_same_length(scores, truth, ("scores", "truth"))
    frame = pl.DataFrame(
        {
            "score": scores.cast(pl.Float64).rename("score"),
            "truth": _as_bool(truth, "truth").rename("truth"),
        }
    )
    scored = frame.drop_nulls("score")

    positives = int(scored["truth"].sum())
    if positives == 0:
        return None

    ranked = scored.sort("score", descending=True, maintain_order=True)
    hits = 0
    total = 0.0
    for rank, is_positive in enumerate(ranked["truth"], start=1):
        if is_positive:
            hits += 1
            total += hits / rank
    return total / positives


# ---------------------------------------------------------------------------
# Event-level metrics
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class EventGroup:
    """Event-level results for one stratum -- or, unstratified, for all of them.

    §14.2: an event counts as detected if at least one point inside its window
    is flagged, because point-wise F1 rewards a long drift unfairly and
    event-level is what an operator actually experiences.
    """

    events: int
    detected: int
    detection_rate: float | None
    median_detection_delay_samples: float | None


@dataclass(frozen=True, slots=True)
class EventMetrics:
    """`EventGroup` over every event, plus §14.3's mandatory stratifications.

    §14.3: "a gross-fault F1 of 0.98 and a mild-fault F1 of 0.41 is a real and
    interesting result; a single averaged number that hides both is not." The
    stratified views are therefore returned beside the headline, never instead
    of it, so a report cannot quote the headline without them being to hand.
    """

    events: int
    detected: int
    detection_rate: float | None
    median_detection_delay_samples: float | None
    by_severity_band: dict[str, EventGroup]
    by_fault_type: dict[str, EventGroup]


def _summarise(delays: Sequence[float | None]) -> EventGroup:
    detected = [delay for delay in delays if delay is not None]
    return EventGroup(
        events=len(delays),
        detected=len(detected),
        detection_rate=_ratio(len(detected), len(delays)),
        median_detection_delay_samples=statistics.median(detected) if detected else None,
    )


def _stratify(delays: Sequence[float | None], keys: Sequence[str]) -> dict[str, EventGroup]:
    grouped: dict[str, list[float | None]] = {}
    for key, delay in zip(keys, delays, strict=True):
        grouped.setdefault(key, []).append(delay)
    return {key: _summarise(group) for key, group in grouped.items()}


def _detection_delay(
    times: pl.Series,
    flagged: pl.Series,
    start: dt.datetime,
    end: dt.datetime,
) -> float | None:
    """Samples from the first row of the window to the first flag inside it.

    Counted in rows rather than in wall-clock time because §14.2 defines it in
    samples, and because a gap in the record would otherwise report a delay the
    detector never had the opportunity to spend.
    """
    inside = _closed_window(times, start, end)
    window_positions = _positions(inside)
    if window_positions.size == 0:
        raise ValueError(
            f"label window {start.isoformat()}..{end.isoformat()} covers no observation; "
            "the labels and the observations do not correspond"
        )

    flagged_positions = _positions(inside & flagged)
    if flagged_positions.size == 0:
        return None
    return float(flagged_positions[0] - window_positions[0])


def _event_delays(
    times: pl.Series, flagged: pl.Series, labels: pl.DataFrame
) -> tuple[list[float | None], list[str], list[str]]:
    """One station's per-event delays, with the strata each event belongs to."""
    _require_same_length(times, flagged, ("times", "flagged"))
    calls = _as_bool(flagged, "flagged")

    delays: list[float | None] = []
    bands: list[str] = []
    fault_types: list[str] = []
    for row in labels.iter_rows(named=True):
        delays.append(_detection_delay(times, calls, row["t_start"], row["t_end"]))
        bands.append(row["severity_band"])
        fault_types.append(row["fault_type"])
    return delays, bands, fault_types


def event_metrics(times: pl.Series, flagged: pl.Series, labels: pl.DataFrame) -> EventMetrics:
    """Detection rate and delay per event, stratified by band and fault type."""
    delays, bands, fault_types = _event_delays(times, flagged, labels)

    overall = _summarise(delays)
    return EventMetrics(
        events=overall.events,
        detected=overall.detected,
        detection_rate=overall.detection_rate,
        median_detection_delay_samples=overall.median_detection_delay_samples,
        by_severity_band=_stratify(delays, bands),
        by_fault_type=_stratify(delays, fault_types),
    )


# ---------------------------------------------------------------------------
# False alarms
# ---------------------------------------------------------------------------


def false_alarm_rate_per_station_day(
    flagged: pl.Series,
    truth: pl.Series,
    *,
    samples_per_day: int = SAMPLES_PER_STATION_DAY,
) -> float | None:
    """Flags on clean rows, per clean station-day.

    §14.2 calls this "the single most operationally important number": an
    operator drowning in false alarms turns the system off, and no F1 on any
    slide survives that.

    The denominator counts **clean** station-days only. Charging false alarms
    against days that were mostly faulted would let a noisy detector look
    quieter simply by being evaluated on a heavily injected suite.
    """
    _require_same_length(flagged, truth, ("flagged", "truth"))
    if samples_per_day <= 0:
        raise ValueError(f"samples_per_day must be positive, got {samples_per_day}")

    calls = _as_bool(flagged, "flagged")
    clean = ~_as_bool(truth, "truth")

    clean_rows = int(clean.sum())
    if clean_rows == 0:
        return None
    return int((calls & clean).sum()) / (clean_rows / samples_per_day)


# ---------------------------------------------------------------------------
# Extreme-event preservation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ExtremePreservation:
    """EEPR (§14.2) and the graded companion the strict rate collapses.

    `preservation_rate` is strict by construction, exactly as §14.2 defines it:
    the share of real extreme events "not flagged as faults", with no allowance
    for a stray point. `observation_flag_rate` is reported beside it because
    the strict rate cannot tell a detector that grazed one hour of a cyclone
    from one that condemned the whole event -- both score zero -- and that
    difference is the entire argument of §11.
    """

    events: int
    preserved: int
    preservation_rate: float | None
    observation_flag_rate: float | None


def extreme_preservation(
    times: pl.Series,
    flagged: pl.Series,
    windows: Sequence[tuple[dt.datetime, dt.datetime]],
) -> ExtremePreservation:
    """Score a flag column against the real-extreme holdout windows.

    `windows` are the `(start, end)` pairs of one station's `HOLDOUT.json`
    entries; filtering that file by station is the caller's job, because a
    window from another station would silently contribute rows to the
    denominator here.

    The observation flag rate is taken over the **union** of the windows, so
    overlapping windows cannot count a row twice.
    """
    _require_same_length(times, flagged, ("times", "flagged"))
    calls = _as_bool(flagged, "flagged")

    union = pl.Series("in_window", [False] * times.len(), dtype=pl.Boolean)
    preserved = 0
    for start, end in windows:
        inside = _half_open_window(times, start, end)
        if not bool(inside.any()):
            raise ValueError(
                f"extreme window {start.isoformat()}..{end.isoformat()} covers no observation; "
                "an empty window would count as preserved and inflate EEPR"
            )
        if not bool((inside & calls).any()):
            preserved += 1
        union = union | inside

    return ExtremePreservation(
        events=len(windows),
        preserved=preserved,
        preservation_rate=_ratio(preserved, len(windows)),
        observation_flag_rate=_ratio(int((union & calls).sum()), int(union.sum())),
    )


def pool_event_metrics(
    parts: Sequence[tuple[pl.Series, pl.Series, pl.DataFrame]],
) -> EventMetrics:
    """Event metrics over many stations, pooled from the events themselves.

    Nine stations cannot be scored by concatenating their frames: they share a
    time range, so a label window from one station would match rows in another
    and report detections that never happened.

    Nor can a pooled median delay be recovered from per-station medians. The
    median of medians is a different statistic, and it weighs a station with one
    event as heavily as a station with forty. So every event's delay is
    collected first and summarised once, which is the same arithmetic
    `event_metrics` performs for a single station.

    Args:
        parts: One `(times, flagged, labels)` triple per station.
    """
    delays: list[float | None] = []
    bands: list[str] = []
    fault_types: list[str] = []
    for times, flagged, labels in parts:
        part_delays, part_bands, part_types = _event_delays(times, flagged, labels)
        delays.extend(part_delays)
        bands.extend(part_bands)
        fault_types.extend(part_types)

    overall = _summarise(delays)
    return EventMetrics(
        events=overall.events,
        detected=overall.detected,
        detection_rate=overall.detection_rate,
        median_detection_delay_samples=overall.median_detection_delay_samples,
        by_severity_band=_stratify(delays, bands),
        by_fault_type=_stratify(delays, fault_types),
    )


def pool_extreme_preservation(
    parts: Sequence[tuple[pl.Series, pl.Series, Sequence[tuple[dt.datetime, dt.datetime]]]],
) -> ExtremePreservation:
    """EEPR over many stations, pooled from the windows themselves.

    The strict rate pools by counting: an event preserved at one station and an
    event lost at another are two events, one preserved.

    The graded companion pools by **row**, not by averaging station rates. A
    station with eight window-rows and a station with four are not equal
    evidence, and a mean of their rates would silently say they were.
    """
    events = 0
    preserved = 0
    flagged_rows = 0
    window_rows = 0

    for times, flagged, windows in parts:
        _require_same_length(times, flagged, ("times", "flagged"))
        calls = _as_bool(flagged, "flagged")
        union = pl.Series("in_window", [False] * times.len(), dtype=pl.Boolean)
        for start, end in windows:
            inside = _half_open_window(times, start, end)
            if not bool(inside.any()):
                raise ValueError(
                    f"extreme window {start.isoformat()}..{end.isoformat()} covers no "
                    "observation; an empty window would count as preserved and inflate EEPR"
                )
            if not bool((inside & calls).any()):
                preserved += 1
            union = union | inside
            events += 1
        flagged_rows += int((union & calls).sum())
        window_rows += int(union.sum())

    return ExtremePreservation(
        events=events,
        preserved=preserved,
        preservation_rate=_ratio(preserved, events),
        observation_flag_rate=_ratio(flagged_rows, window_rows),
    )
