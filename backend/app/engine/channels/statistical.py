"""Channel A -- the statistical channel (ROADMAP §10.5).

§10.5 gives it three views of the same observation:

* the **robust modified z-score** `M_i = 0.6745(x_i - x~)/MAD` on rolling
  windows -- how far this value sits from its own recent past, in robust sigmas;
* **Tukey's IQR fence** -- how far outside the station's usual range it sits, in
  IQRs;
* the **station-climatological percentile position** -- how odd it is for this
  station at this hour of this month.

Three views because each is blind to something the others catch. The z-score
sees a spike against a calm window but not a value that is unremarkable locally
and absurd for the season. The fence sees the absurd value but nothing inside
the range. The climatology sees a mild May night reading 4 degC and calls it
strange even though it is well inside the annual range and only slightly off the
last day's median.

**Channel A composes; it does not reimplement.** The rolling median and MAD come
from `features/rolling.py`, which implements the *exact* two-pass MAD and warns
in its own docstring against the cheaper substitute; the climatology z-score
comes from `features/context.py`, which builds its reference causally so a value
never contributes to the statistic it is scored against. Recomputing either here
would mean two implementations that must agree forever, and would put a second
copy outside the reach of PROP-02's leakage test.

**What it shares with the baseline ladder, and where it goes further.** Channel A
overlaps the ladder's z-score, IQR and rolling-MAD rungs on purpose -- those
rungs are the comparator, and §14.3 requires the hybrid to be measured against
them by identical code in `app/eval/metrics.py`. Two differences are the reason
it should win, and both are structural rather than tuned:

1. **The fence is fitted on clean data.** The ladder's IQR rung takes its
   quartiles from the very frame it is scoring, so a contaminated frame widens
   its own fence and hides the contamination. Here the quartiles come from
   `fit`, on clean data, and are then applied unchanged.
2. **Everything is station-relative.** §10.3 is explicit -- "against that
   station's own climatology ... not a global threshold" -- so the normalising
   scales are fitted per station too.

**Why the windows are 24 and 168 hours and not §10.3's full set.** The library
also emits 3- and 6-hour windows, and they are wrong for this channel: over
three hours the diurnal cycle *is* the signal, so a sunrise deviates strongly
from its own 3-hour median while being entirely normal. A window has to be long
enough to contain the cycle it is meant to look past. A day does; a week adds
robustness against a fault that lasts a whole day.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

import polars as pl

from app.engine.channels.base import ChannelOutput, combine_max, saturate
from app.faultlab.residual_scale import MAD_TO_SIGMA
from app.schemas.common import EvidenceChannel

__all__ = [
    "CLIMATOLOGY_FLOOR",
    "FENCE_FLOOR",
    "FENCE_MULTIPLIER",
    "MEASURED_VARIABLES",
    "ROBUST_FLOOR",
    "ROBUST_WINDOWS_HOURS",
    "SCALE_PERCENTILE",
    "StatisticalChannel",
    "VariableReference",
]

#: The three measured variables (§2's locked scope). Derived quantities are not
#: scored here: they are functions of these, and Channel D is where their joint
#: behaviour is examined.
MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")

#: Rolling windows for the modified z-score. A day and a week -- long enough to
#: contain the diurnal cycle rather than measure it. See the module docstring.
ROBUST_WINDOWS_HOURS: tuple[int, ...] = (24, 168)

#: Tukey's constant. Published, not tuned.
FENCE_MULTIPLIER = 1.5

#: Where on the clean evidence distribution the normalising scale is taken. The
#: same percentile §10.4 names for Channel D, so the two channels' scores mean
#: comparable things before fusion weights them.
SCALE_PERCENTILE = 0.999

#: Floors under the fitted scales, so a very quiet station cannot make the
#: channel hypersensitive. Each is the published cutoff for its own statistic,
#: not a tuned number:
#:
#: * `ROBUST_FLOOR` -- Iglewicz and Hoaglin's modified z-score cutoff;
#: * `FENCE_FLOOR` -- Tukey's outer fence sits exactly this many IQRs beyond the
#:   inner fence, so one unit of excess is the step from "outlier" to "far out";
#: * `CLIMATOLOGY_FLOOR` -- the conventional three sigma.
#:
#: The fitted scale is the *larger* of the clean percentile and the floor, so a
#: genuinely noisy station widens its own scale but no station narrows it below
#: the point where the statistic is conventionally interesting.
ROBUST_FLOOR = 3.5
FENCE_FLOOR = 1.5
CLIMATOLOGY_FLOOR = 3.0


@dataclass(frozen=True)
class VariableReference:
    """Everything `fit` learned about one variable at one station."""

    fence_lower: float
    fence_upper: float
    fence_width: float
    robust_scale: float
    fence_scale: float
    climatology_scale: float


class StatisticalChannel:
    """`s_A` -- the statistical evidence channel.

    Fitted on one station's **clean** feature frame, then applied. Both steps
    want the output of `features.build_features`, not raw observations: the
    channel reads the rolling and climatology columns the library produces.
    """

    def __init__(self, *, windows: tuple[int, ...] = ROBUST_WINDOWS_HOURS) -> None:
        self._windows = windows
        self._reference: dict[str, VariableReference] | None = None

    @property
    def channel(self) -> EvidenceChannel:
        return EvidenceChannel.STATISTICAL

    @property
    def reference(self) -> Mapping[str, VariableReference]:
        """What `fit` learned. Raises if it has not been called."""
        if self._reference is None:
            raise RuntimeError(
                "StatisticalChannel has not been fitted. Call fit() on clean data "
                "for this station first -- an unnormalised score is not a score."
            )
        return self._reference

    # -- fitting ------------------------------------------------------------

    def fit(self, clean: pl.DataFrame) -> None:
        """Learn the fence and the three normalising scales from clean data.

        Args:
            clean: One station's feature frame, containing **no known faults**.
                A reference contaminated by the faults it is meant to reveal is
                a reference that hides them.

        Raises:
            ValueError: If a column the channel reads is absent -- which means
                raw observations were passed where a feature frame was wanted.
        """
        self._require_columns(clean)

        reference: dict[str, VariableReference] = {}
        for variable in MEASURED_VARIABLES:
            first, third = _quartiles(clean[variable])
            width = third - first
            lower = first - FENCE_MULTIPLIER * width
            upper = third + FENCE_MULTIPLIER * width

            reference[variable] = VariableReference(
                fence_lower=lower,
                fence_upper=upper,
                fence_width=width,
                robust_scale=_scale(self._robust_z(clean, variable), ROBUST_FLOOR),
                fence_scale=_scale(
                    _fence_excess(clean, variable, lower, upper, width), FENCE_FLOOR
                ),
                climatology_scale=_scale(_climatology(clean, variable), CLIMATOLOGY_FLOOR),
            )
        # Replaced wholesale rather than merged: refitting is how one channel
        # object moves between stations, and a blend of two stations' references
        # describes neither.
        self._reference = reference

    # -- scoring ------------------------------------------------------------

    def score(self, frame: pl.DataFrame) -> ChannelOutput:
        """Score every row of `frame`, one `s_A` per observation.

        The three views combine by maximum, the same way the three variables do
        and for the same reason: an observation is as anomalous as the loudest
        thing that can be said about it, and averaging would let two quiet views
        talk a third out of a finding.
        """
        reference = self.reference
        self._require_columns(frame)

        evidence: dict[str, pl.Series] = {}
        sub_scores: list[pl.Series] = []
        for variable in MEASURED_VARIABLES:
            learned = reference[variable]

            robust = self._robust_z(frame, variable)
            fence = _fence_excess(
                frame, variable, learned.fence_lower, learned.fence_upper, learned.fence_width
            )
            climatology = _climatology(frame, variable)

            evidence[f"{variable}_robust_z"] = robust
            evidence[f"{variable}_fence_excess"] = fence
            evidence[f"{variable}_climatology_z"] = climatology

            sub_scores.append(saturate(robust, scale=learned.robust_scale))
            sub_scores.append(saturate(fence, scale=learned.fence_scale))
            sub_scores.append(saturate(climatology, scale=learned.climatology_scale))

        return ChannelOutput(
            channel=self.channel,
            score=combine_max(sub_scores),
            evidence=evidence,
        )

    # -- the three views ----------------------------------------------------

    def _robust_z(self, frame: pl.DataFrame, variable: str) -> pl.Series:
        """`|x - median| / (MAD · MAD_TO_SIGMA)`, loudest window wins.

        `0.6745·(x - x~)/MAD` written with `MAD_TO_SIGMA`, whose reciprocal it is
        to four figures, so this and the residual-scale module cannot drift apart
        on a constant they both depend on.

        A window whose MAD is zero contributes `0.0`, not an infinity: a dead
        flat window carries no evidence about how unusual the next value is, and
        an infinity would swamp every combination it entered.
        """
        per_window: list[pl.Series] = []
        for window in self._windows:
            # Cast before arithmetic. A column that happens to be null all the
            # way down -- a sensor dead for the whole frame -- carries polars'
            # `Null` dtype, and `abs` is not defined on it, so the channel would
            # raise on exactly the input it most needs to survive.
            value = pl.col(variable).cast(pl.Float64)
            median = pl.col(f"{variable}_rollmedian_{window}h").cast(pl.Float64)
            spread = pl.col(f"{variable}_rollmad_{window}h").cast(pl.Float64)
            per_window.append(
                frame.select(
                    pl.when(value.is_null() | median.is_null() | spread.is_null())
                    .then(None)
                    .when(spread <= 0.0)
                    .then(0.0)
                    .otherwise((value - median).abs() / (spread * MAD_TO_SIGMA))
                    .alias("z")
                )["z"]
            )
        return combine_max(per_window)

    # -- input checking -----------------------------------------------------

    def _required_columns(self) -> list[str]:
        columns = []
        for variable in MEASURED_VARIABLES:
            columns.append(variable)
            columns.append(f"{variable}_climatology_z")
            for window in self._windows:
                columns.append(f"{variable}_rollmedian_{window}h")
                columns.append(f"{variable}_rollmad_{window}h")
        return columns

    def _require_columns(self, frame: pl.DataFrame) -> None:
        missing = [name for name in self._required_columns() if name not in frame.columns]
        if missing:
            raise ValueError(
                f"StatisticalChannel needs the feature library's columns and is "
                f"missing {missing}. Pass the output of build_features(), not raw "
                f"observations -- this channel composes the library rather than "
                f"recomputing it."
            )


# ---------------------------------------------------------------------------
# helpers shared by fit and score, so both measure the same thing
# ---------------------------------------------------------------------------


def _quartiles(column: pl.Series) -> tuple[float, float]:
    """Q1 and Q3, or a degenerate pair when the variable never varies."""
    first = column.quantile(0.25, interpolation="linear")
    third = column.quantile(0.75, interpolation="linear")
    if not isinstance(first, int | float) or not isinstance(third, int | float):
        return 0.0, 0.0
    return float(first), float(third)


def _fence_excess(
    frame: pl.DataFrame, variable: str, lower: float, upper: float, width: float
) -> pl.Series:
    """How far outside Tukey's fence a value sits, in IQRs.

    Graded rather than boolean, so the channel has a curve rather than a single
    operating point. A zero-width fence -- a variable that never moved in the
    clean data -- scores `0.0` rather than declaring every subsequent value
    infinitely far outside a fence with no width.
    """
    column = pl.col(variable).cast(pl.Float64)
    if width <= 0.0:
        expr = pl.when(column.is_null()).then(None).otherwise(0.0)
    else:
        below = (pl.lit(lower) - column).clip(lower_bound=0.0)
        above = (column - pl.lit(upper)).clip(lower_bound=0.0)
        expr = pl.max_horizontal(below, above) / width
    return frame.select(expr.cast(pl.Float64).alias("excess"))["excess"]


def _climatology(frame: pl.DataFrame, variable: str) -> pl.Series:
    """`|z|` against the station's own hour-of-day, month climatology.

    Absolute because direction is not abnormality: four sigma below the seasonal
    norm is as odd as four sigma above it. Null where the cell has not yet
    accumulated `MINIMUM_CLIMATOLOGY_SAMPLES` prior observations -- that is "no
    climatology yet", which must not be read as "nothing unusual".
    """
    return frame[f"{variable}_climatology_z"].cast(pl.Float64).abs().rename("climatology")


def _scale(evidence: pl.Series, floor: float) -> float:
    """The clean distribution's `SCALE_PERCENTILE`, floored at `floor`.

    The percentile makes the scale station-relative, which is §10.3's whole
    point. The floor keeps a very quiet station -- or a degenerate clean frame
    with no evidence in it at all -- from producing a scale so small that
    ordinary variation saturates the channel.
    """
    measured = evidence.drop_nulls()
    if measured.len() == 0:
        return floor
    percentile = measured.quantile(SCALE_PERCENTILE, interpolation="linear")
    if not isinstance(percentile, int | float):
        return floor
    return max(float(percentile), floor)
