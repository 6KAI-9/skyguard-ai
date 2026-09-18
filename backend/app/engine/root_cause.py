"""§12.1 stage 1 -- the interpretable root-cause tree.

ROADMAP §12.1 ships root cause in two stages and is explicit about their order:
stage 1 is an "interpretable rule tree. **No labels needed, fully auditable**";
stage 2 is a supervised LightGBM multiclass, "if time", to be compared against
stage 1 on the sealed test set -- "**if the tree wins, ship the tree, and say that
you measured it.**" So this is the incumbent, not a placeholder (ADR-0039).

**The order of the rules is the specification.** They are evaluated as an ordered
cascade, first match wins, in the order §12.1 writes them, because the order
carries meaning that independent predicates would lose:

* the outage rule precedes the gap rule, so a station-wide dropout is **one**
  `COMMUNICATION` alert rather than three coincident `MISSING` ones;
* `MISSING` precedes `FROZEN`, because a window of nulls has no variance either
  and a variance test alone would call a gap a stuck sensor;
* `SPIKE`/`DROP` precede `DRIFT` and `CALIBRATION_OFFSET`, because a lone
  excursion satisfies "persistent same-sign residual" over a short window unless
  something tested isolation first -- and a sustained step is *not* a spike only
  because the spike rule also requires the series to **return**.

**No labels, anywhere.** That is what makes this runnable on real observations,
which is where it is actually wanted: §14.4's clean-data audit has no labels, and
§11.3's narrative wants a root cause for every alert it explains.

**`UNKNOWN` is an answer.** §12.1's last branch, and the tree is never pushed into
guessing a class to avoid it: a confident wrong root cause is worse than an
admitted unknown, exactly as ADR-0036 refuses to let the narrative invent one.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import numpy.typing as npt
import polars as pl

from app.engine.units import (
    HUMIDITY_RANGE_PERCENT,
    PRESSURE_RANGE_HPA,
    TEMPERATURE_RANGE_CELSIUS,
)
from app.schemas.common import EvidenceChannel, RootCauseType

__all__ = [
    "COHERENCE_HIGH",
    "FROZEN_RUN_HOURS",
    "MEASURED_VARIABLES",
    "NOISE_RATIO",
    "OUTAGE_RUN_HOURS",
    "SIGMA_R_MULTIPLE",
    "classify",
]

MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")

_RANGES: Mapping[str, tuple[float, float]] = {
    "temperature": TEMPERATURE_RANGE_CELSIUS,
    "pressure": PRESSURE_RANGE_HPA,
    "humidity": HUMIDITY_RANGE_PERCENT,
}

#: §12.1's "missing run >= 2" for the station-wide outage rule.
#: <!-- threshold: ROADMAP §12.1's own rule text, an input, not a measurement -->
OUTAGE_RUN_HOURS = 2

#: §12.1's repeat count `N`. Taken from FaultLab's **mildest** frozen duration
#: (`FROZEN_D_HOURS[MILD]`), so the detector's notion of "frozen" and the one §9.1
#: injects are the same number rather than two that happen to be close.
#: <!-- threshold: §9.1's mildest FROZEN duration, an input, not a measurement -->
FROZEN_RUN_HOURS = 3

#: §12.1's `k` in `|dx| > k*sigma_r`. FaultLab's mildest spike (`SPIKE_K[MILD]`),
#: for the same reason: anything smaller was never injected as a fault.
#: <!-- threshold: §9.1's mildest SPIKE magnitude, an input, not a measurement -->
SIGMA_R_MULTIPLE = 3.0

#: §12.1's rolling-std `ratio` `m`. A **ratio against the sensor's own preceding
#: variability**, not a multiple of `sigma_r` -- which the first draft had, and which
#: makes the rule unreachable: a window whose increment spread exceeds `4*sigma_r`
#: must contain increments beyond the `3*sigma_r` spike threshold, so SPIKE would
#: always match first and NOISE could never fire. §12.1 says "rolling std *ratio*",
#: and a ratio is what makes "this sensor got noisier than it used to be" expressible
#: without every sample being an excursion.
#: <!-- threshold: §12.1's rule text; a chosen ratio, not a measurement -->
NOISE_RATIO = 4.0

#: Where `s_D` counts as "high" for §12.1's multivariate rule.
#: <!-- threshold: a rule-tree cut point, an input, not a measurement -->
COHERENCE_HIGH = 0.8

#: Window for the drift rule. One day of hourly data, the same span §10.3's rolling
#: features use.
#: <!-- threshold: the diurnal period of the data, a property of it -->
_WINDOW = 24

#: Window for the noise rule, and the length of the baseline it is compared against.
#: Half a day, so a burst is measured against the half-day before it rather than
#: against a baseline the burst itself has already contaminated.
#: <!-- threshold: half the diurnal period, an input, not a measurement -->
_NOISE_WINDOW = 12

BoolArray = npt.NDArray[np.bool_]
FloatArray = npt.NDArray[np.float64]


def _column(frame: pl.DataFrame, name: str) -> FloatArray:
    return np.asarray(frame[name].cast(pl.Float64).to_numpy(), dtype=np.float64)


def _run_lengths(mask: BoolArray) -> npt.NDArray[np.int64]:
    """For each row, the length of the contiguous `True` run containing it."""
    lengths = np.zeros(mask.size, dtype=np.int64)
    start = 0
    while start < mask.size:
        if not mask[start]:
            start += 1
            continue
        end = start
        while end < mask.size and mask[end]:
            end += 1
        lengths[start:end] = end - start
        start = end
    return lengths


def _validate(frame: pl.DataFrame, scales: Mapping[str, float]) -> None:
    missing = [name for name in MEASURED_VARIABLES if name not in frame.columns]
    if missing:
        raise ValueError(f"root_cause.classify: frame is missing {missing}")
    for variable in MEASURED_VARIABLES:
        scale = scales.get(variable)
        if scale is None or scale <= 0.0:
            raise ValueError(
                f"root_cause.classify: sigma_r for {variable} must be positive; got {scale}"
            )


def _per_variable_flags(
    values: Mapping[str, FloatArray], scales: Mapping[str, float], rows: int
) -> dict[str, BoolArray]:
    """Every §12.1 shape test, evaluated per variable and OR-ed across them."""
    flags = {
        name: np.zeros(rows, dtype=np.bool_)
        for name in ("frozen", "spike", "drop", "drift", "step", "noise")
    }

    for variable in MEASURED_VARIABLES:
        column = values[variable]
        scale = float(scales[variable])
        present = ~np.isnan(column)
        threshold = SIGMA_R_MULTIPLE * scale

        # FROZEN: the value repeated for at least N intervals.
        unchanged = np.zeros(rows, dtype=np.bool_)
        unchanged[1:] = present[1:] & present[:-1] & (column[1:] == column[:-1])
        flags["frozen"] |= _run_lengths(unchanged) >= (FROZEN_RUN_HOURS - 1)

        # SPIKE / DROP: a big step that *returns* on the next sample. A sustained
        # step fails the return test, which is what leaves it for CALIBRATION_OFFSET.
        change = np.full(rows, np.nan, dtype=np.float64)
        change[1:] = column[1:] - column[:-1]
        large = np.abs(change) > threshold

        reverses = np.zeros(rows, dtype=np.bool_)
        if rows > 1:
            back = change[1:]
            forward = change[:-1]
            reverses[:-1] = (np.abs(back) > threshold) & (np.sign(back) == -np.sign(forward))

        isolated = large & reverses
        flags["spike"] |= isolated & (change > 0)
        flags["drop"] |= isolated & (change < 0)

        # The hour an isolated excursion returns is a large change that does not
        # itself reverse, and is not a step either: the series is back where it was
        # (ADR-0048 finding 2).
        returning = np.zeros(rows, dtype=np.bool_)
        returning[1:] = isolated[:-1] & (np.sign(change[1:]) == -np.sign(change[:-1]))
        flags["step"] |= large & ~isolated & ~returning

        # DRIFT and NOISE, over the trailing window ending at each row.
        for index in range(rows):
            window = column[max(0, index - _WINDOW) : index + 1]
            usable = window[~np.isnan(window)]
            if usable.size < _WINDOW // 2:
                continue
            increments = np.diff(usable)
            if increments.size == 0:
                continue
            monotone = bool(np.all(increments > 0) or np.all(increments < 0))
            if monotone and abs(float(usable[-1] - usable[0])) > threshold:
                flags["drift"][index] = True

        # NOISE: this window's increment spread against the preceding window's.
        for index in range(2 * _NOISE_WINDOW, rows):
            recent = np.diff(column[index - _NOISE_WINDOW : index + 1])
            baseline = np.diff(column[index - 2 * _NOISE_WINDOW : index - _NOISE_WINDOW + 1])
            recent = recent[~np.isnan(recent)]
            baseline = baseline[~np.isnan(baseline)]
            if recent.size < 2 or baseline.size < 2:
                continue
            quiet = float(np.std(baseline))
            if quiet <= 0.0:
                continue
            if float(np.std(recent)) > NOISE_RATIO * quiet:
                flags["noise"][index] = True

    return flags


def classify(
    frame: pl.DataFrame,
    *,
    scales: Mapping[str, float],
    channel_scores: Mapping[EvidenceChannel, pl.Series] | None = None,
) -> pl.Series:
    """§12.1's rule tree, one `RootCause` per row, first match wins.

    `scales` is `sigma_r` per variable, supplied by the caller from the same frozen
    source FaultLab parameterises against -- an input to the rules, never fitted
    here. `channel_scores` carries `s_D` for the multivariate rule; without it that
    rule cannot fire, and it does not.
    """
    _validate(frame, scales)

    rows = frame.height
    values = {name: _column(frame, name) for name in MEASURED_VARIABLES}
    absent = {name: np.isnan(values[name]) for name in MEASURED_VARIABLES}
    all_absent = np.logical_and.reduce([absent[name] for name in MEASURED_VARIABLES])
    any_absent = np.logical_or.reduce([absent[name] for name in MEASURED_VARIABLES])
    outage_runs = _run_lengths(all_absent)

    coherence: FloatArray | None = None
    if channel_scores is not None and EvidenceChannel.COHERENCE in channel_scores:
        coherence = np.asarray(
            channel_scores[EvidenceChannel.COHERENCE].cast(pl.Float64).fill_null(0.0).to_numpy(),
            dtype=np.float64,
        )

    in_range = np.ones(rows, dtype=np.bool_)
    for variable, (low, high) in _RANGES.items():
        column = values[variable]
        in_range &= np.isnan(column) | ((column >= low) & (column <= high))

    flags = _per_variable_flags(values, scales, rows)

    verdicts: list[str] = []
    for index in range(rows):
        if all_absent[index] and outage_runs[index] >= OUTAGE_RUN_HOURS:
            verdicts.append(RootCauseType.COMMUNICATION)
        elif any_absent[index]:
            verdicts.append(RootCauseType.MISSING)
        elif flags["frozen"][index]:
            verdicts.append(RootCauseType.FROZEN)
        elif flags["spike"][index]:
            verdicts.append(RootCauseType.SPIKE)
        elif flags["drop"][index]:
            verdicts.append(RootCauseType.DROP)
        elif flags["drift"][index]:
            verdicts.append(RootCauseType.DRIFT)
        elif flags["step"][index]:
            verdicts.append(RootCauseType.CALIBRATION_OFFSET)
        elif flags["noise"][index]:
            verdicts.append(RootCauseType.NOISE)
        elif coherence is not None and coherence[index] >= COHERENCE_HIGH and bool(in_range[index]):
            verdicts.append(RootCauseType.MULTIVARIATE_INCONSISTENCY)
        else:
            verdicts.append(RootCauseType.UNKNOWN)

    return pl.Series("root_cause", verdicts, dtype=pl.String)
