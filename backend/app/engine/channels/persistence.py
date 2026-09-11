"""Channel E -- persistence/context (ROADMAP §10.5).

**This channel exists because of a measurement.** ADR-0024 recorded that Channel
D, the coherence channel, is structurally blind to two fault types, and that the
blindness is not a defect to tune away:

* `FROZEN` -- a stuck sensor emits first differences of exactly zero, and zero is
  **perfectly coherent**. Nothing about a held value violates thermodynamics.
* `MISSING` -- a sensor reporting nothing emits no differences at all, so every
  view Channel D has is null on precisely the rows that matter.

A coherence detector cannot see a fault that preserves coherence. Something else
has to, and §10.5 says what: run-lengths, variance collapse, missing-run length,
and CUSUM for step changes. That is this module, and it is why §11.1 fuses five
channels rather than choosing one.

**The one thing this channel must not do.** §10.5 hands Channel E a deliberate
ambiguity: persistence *raises* suspicion for drift and *lowers* it for genuine
extreme weather -- a real heatwave is persistent too, and so is a calibration
offset. **Channel E must not resolve that tension.** It emits the raw persistence
evidence and the extreme-event guard (§11.2, P5) decides what the evidence means.

That is a constraint on the code, not a note about intent: **no view here reads
any variable other than the one it is scoring.** Each variable's persistence is
computed from its own columns alone, so nothing in this channel can condition one
variable's evidence on another's behaviour -- which is exactly the reasoning that
would pre-empt the guard. Channel D is the channel allowed to ask whether the
variables agree.

**One rule is deliberately inverted from every other channel.** Elsewhere an
observation with nothing readable scores `None` -- "not scored" -- because
crediting a channel with a correct rejection it never made corrupts the metrics
(ADR-0016 §3). Here the absence **is** the evidence. During a missing run the
feature library leaves `identical_run` and `rollstd` null, so the missing-run
view is the only one that can speak; if it stayed silent too, `MISSING` would be
invisible to the entire channel set.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import polars as pl

from app.engine.channels.base import ChannelOutput, combine_max, saturate
from app.engine.channels.cusum import (
    CUSUM_DECISION_INTERVAL,
    CUSUM_SLACK,
    fit_whitening,
    whitened_cusum,
)
from app.schemas.common import EvidenceChannel

__all__ = [
    "COLLAPSE_PERCENTILE",
    "COLLAPSE_WINDOWS_HOURS",
    "CUSUM_DECISION_INTERVAL",
    "CUSUM_SLACK",
    "IDENTICAL_REPETITION_FLOOR",
    "MEASURED_VARIABLES",
    "MISSING_RUN_FLOOR",
    "SCALE_PERCENTILE",
    "PersistenceChannel",
    "VariableReference",
]

#: The three measured variables (§2's locked scope), each scored independently.
MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")

#: Windows for the variance-collapse view. A day is the robust statement, because
#: a working instrument's 24-hour spread is dominated by the diurnal cycle and
#: essentially never collapses. Three hours was meant to catch a short freeze while
#: it is still happening, and on higher-resolution data it would. **On the vendored
#: network it is silent** (ADR-0029): readings are rounded, so three identical hours
#: are ordinary, the clean low tail of the 3-hour spread is exactly zero, and a zero
#: reference silences the window by the rule `_collapse` states. It is kept because
#: the rule is right and the data, not the window, is what cannot support it; short
#: exact freezes are still caught by the identical-run view.
COLLAPSE_WINDOWS_HOURS: tuple[int, ...] = (3, 24)

#: Where a normalising scale is taken on the clean evidence distribution -- the
#: same percentile Channels A and D use, so scores mean comparable things before
#: the fusion weights them.
SCALE_PERCENTILE = 0.999

#: Variance collapse is the one view that fires on a *low* value, so its
#: reference comes from the other tail. Written as the mirror of
#: `SCALE_PERCENTILE` rather than as its own number, so the two tails are the
#: same size by construction and neither can be adjusted without the other.
#:
#: Taking the low tail rather than the middle is what keeps a calm night from
#: reading as a fault: a window merely quieter than average scores nothing, and
#: only a window quieter than the quietest clean tenth of a per cent scores at
#: all. A channel referenced to the median would fire on half the record.
COLLAPSE_PERCENTILE = 1.0 - SCALE_PERCENTILE

#: Floors under the fitted scales. Each is the first value at which its statistic
#: is evidence at all, which is a definition rather than a choice:
#:
#: * one **repetition** is the first repeat there can be -- every observation is
#:   a run of at least one, so a run of one carries no information;
#: * one **missing hour** is the first absence there can be.
IDENTICAL_REPETITION_FLOOR = 1.0
MISSING_RUN_FLOOR = 1.0


@dataclass(frozen=True)
class VariableReference:
    """Everything `fit` learned about one variable at one station.

    `z_mean`, `ar_coefficient` and `innovation_std` whiten the variable's clean
    climatology z as an AR(1) process for the CUSUM view (ADR-0029).
    `innovation_std` is `0.0` when the clean z never varied, which makes the
    CUSUM view silent rather than infinite -- no spread, no scale against which a
    shift could be called large.

    `collapse_reference` is `0.0` for a window whose clean low tail is itself
    zero, which silences that window's collapse view for the same reason.
    """

    z_mean: float
    ar_coefficient: float
    innovation_std: float
    repetition_scale: float
    missing_scale: float
    cusum_scale: float
    collapse_reference: Mapping[int, float]


class PersistenceChannel:
    """`s_E` -- the persistence/context evidence channel.

    Fitted on one station's **clean** feature frame, then applied. Both steps
    want the output of `features.build_features`: the channel composes the
    library's run-length and rolling columns rather than recomputing them.
    """

    def __init__(self, *, windows: tuple[int, ...] = COLLAPSE_WINDOWS_HOURS) -> None:
        self._windows = windows
        self._reference: dict[str, VariableReference] | None = None

    @property
    def channel(self) -> EvidenceChannel:
        return EvidenceChannel.PERSISTENCE

    @property
    def reference(self) -> Mapping[str, VariableReference]:
        """What `fit` learned. Raises if it has not been called."""
        if self._reference is None:
            raise RuntimeError(
                "PersistenceChannel has not been fitted. Call fit() on clean data "
                "for this station first -- an unnormalised score is not a score."
            )
        return self._reference

    # -- fitting ------------------------------------------------------------

    def fit(self, clean: pl.DataFrame) -> None:
        """Learn each variable's persistence scales from clean data.

        Args:
            clean: One station's feature frame, containing **no known faults**.

        Raises:
            ValueError: If a column the channel reads is absent -- which means
                raw observations were passed where a feature frame was wanted.
        """
        self._require_columns(clean)

        reference: dict[str, VariableReference] = {}
        for variable in MEASURED_VARIABLES:
            z = clean[f"{variable}_climatology_z"]
            z_mean, ar_coefficient, innovation_std = fit_whitening(z)

            reference[variable] = VariableReference(
                z_mean=z_mean,
                ar_coefficient=ar_coefficient,
                innovation_std=innovation_std,
                repetition_scale=_scale(_repetitions(clean, variable), IDENTICAL_REPETITION_FLOOR),
                missing_scale=_scale(_missing_run(clean, variable), MISSING_RUN_FLOOR),
                cusum_scale=_scale(
                    whitened_cusum(z, mean=z_mean, ar=ar_coefficient, sigma=innovation_std),
                    CUSUM_DECISION_INTERVAL,
                ),
                collapse_reference={
                    window: _low_tail(clean[f"{variable}_rollstd_{window}h"])
                    for window in self._windows
                },
            )
        # Replaced wholesale rather than merged: refitting is how one channel
        # object moves between stations.
        self._reference = reference

    # -- scoring ------------------------------------------------------------

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        """Score every row, one `s_E` per observation.

        Views combine by maximum, as everywhere else in the channel set: an
        observation is as suspicious as the loudest thing that can be said about
        it, and averaging would let three quiet views talk a fourth out of a
        finding.
        """
        reference = self.reference
        self._require_columns(frame)

        evidence: dict[str, pl.Series] = {}
        views: list[pl.Series] = []

        for variable in MEASURED_VARIABLES:
            learned = reference[variable]

            repetitions = _repetitions(frame, variable)
            missing = _missing_run(frame, variable)
            cusum = whitened_cusum(
                frame[f"{variable}_climatology_z"],
                mean=learned.z_mean,
                ar=learned.ar_coefficient,
                sigma=learned.innovation_std,
            )

            evidence[f"{variable}_repetitions"] = repetitions
            evidence[f"{variable}_missing_run"] = missing
            evidence[f"{variable}_cusum"] = cusum

            views.append(saturate(repetitions, scale=learned.repetition_scale))
            views.append(saturate(missing, scale=learned.missing_scale))
            views.append(saturate(cusum, scale=learned.cusum_scale))

            for window in self._windows:
                collapse = _collapse(
                    frame[f"{variable}_rollstd_{window}h"],
                    reference=learned.collapse_reference[window],
                )
                evidence[f"{variable}_collapse_{window}h"] = collapse
                views.append(collapse)

        return ChannelOutput(channel=self.channel, score=combine_max(views), evidence=evidence)

    # -- input checking -----------------------------------------------------

    def _required_columns(self) -> list[str]:
        columns: list[str] = []
        for variable in MEASURED_VARIABLES:
            columns.append(variable)
            columns.append(f"{variable}_climatology_z")
            columns.append(f"{variable}_identical_run")
            columns.append(f"{variable}_missing_run")
            columns.extend(f"{variable}_rollstd_{window}h" for window in self._windows)
        return columns

    def _require_columns(self, frame: pl.DataFrame) -> None:
        missing = [name for name in self._required_columns() if name not in frame.columns]
        if missing:
            raise ValueError(
                f"PersistenceChannel needs the feature library's columns and is "
                f"missing {missing}. Pass the output of build_features(), not raw "
                f"observations -- this channel composes the library's run-length "
                f"and rolling statistics rather than recomputing them."
            )


# ---------------------------------------------------------------------------
# the four views, shared by fit and score so both measure the same thing
# ---------------------------------------------------------------------------


def _repetitions(frame: pl.DataFrame, variable: str) -> pl.Series:
    """`identical_run - 1`: how many times this value has now repeated.

    The subtraction is the whole point. `identical_run` counts *members* and is
    one for a fresh value, so scoring it directly would put a floor under every
    clean observation in the record -- which is how a channel comes to look
    sensitive while saying nothing. Repetitions count *repeats*, and are zero
    until a value actually recurs.

    Null where the value was not observed, which is what the library emits during
    a missing run; the missing-run view covers those rows instead.
    """
    return frame.select(
        (pl.col(f"{variable}_identical_run").cast(pl.Float64) - 1.0)
        .clip(lower_bound=0.0)
        .alias("repetitions")
    )["repetitions"]


def _missing_run(frame: pl.DataFrame, variable: str) -> pl.Series:
    """Consecutive missing hours, zero on an observed row.

    Never null: this is the one view that must speak on a row where every
    measurement is absent, because the absence is the evidence.
    """
    return frame.select(
        pl.col(f"{variable}_missing_run").cast(pl.Float64).fill_null(0.0).alias("missing")
    )["missing"]


def _collapse(rolling_std: pl.Series, *, reference: float) -> pl.Series:
    """How far this window's spread has fallen below the clean low tail.

    `1 - std / reference`, clipped into `[0, 1]`. Already a score rather than an
    unbounded magnitude, because the quantity is a *fraction* of a reference
    spread: zero for any window at or above the reference, and exactly one only
    for a spread of exactly zero.

    A non-positive reference makes the view silent -- a station whose clean low
    tail is itself flat supplies no scale to measure a collapse against, the same
    treatment `saturate` gives a non-positive scale.
    """
    values = rolling_std.cast(pl.Float64)
    if not math.isfinite(reference) or reference <= 0.0:
        return pl.Series("collapse", [None] * values.len(), dtype=pl.Float64)

    column = pl.col("s")
    expr = (
        pl.when(column.is_null() | column.is_nan().fill_null(value=False))
        .then(None)
        .otherwise((1.0 - column / reference).clip(lower_bound=0.0, upper_bound=1.0))
    )
    return pl.DataFrame({"s": values}).select(expr.cast(pl.Float64).alias("collapse"))["collapse"]


# ---------------------------------------------------------------------------


def _low_tail(column: pl.Series) -> float:
    """The clean distribution's `COLLAPSE_PERCENTILE` -- its quiet extreme."""
    return _quantile(column, COLLAPSE_PERCENTILE, default=0.0)


def _scale(evidence: pl.Series, floor: float) -> float:
    """The clean distribution's `SCALE_PERCENTILE`, floored at `floor`.

    The percentile makes the scale station-relative, which is §10.3's point. The
    floor keeps a station whose clean record happens to contain no evidence at
    all -- no repeats, no gaps -- from producing a scale of zero, which would
    make the view either silent or saturated depending on the normaliser.
    """
    return max(_quantile(evidence, SCALE_PERCENTILE, default=floor), floor)


def _quantile(column: pl.Series, probability: float, *, default: float) -> float:
    measured: Any = column.cast(pl.Float64).drop_nulls()
    measured = measured.filter(~measured.is_nan())
    if measured.len() == 0:
        return default
    value = measured.quantile(probability, interpolation="linear")
    if not isinstance(value, int | float) or not math.isfinite(float(value)):
        return default
    return float(value)
