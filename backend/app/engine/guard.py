"""The extreme-event guard -- a post-fusion gate that protects real weather (§11.2).

Every channel in §10.5 asks some form of "is this value unusual?", and ADR-0022
measured the consequence: Channel A detects genuine extreme events almost as
readily as it detects faults, because a genuine extreme *is* statistically
extreme. No refitting closes that gap, because it is not an error -- it is the
question being wrong. §4 names the different question, and §11.2 is where it is
asked of the fused score: **is this excursion physically plausible?**

The answer is a gate `G in [0, 1]` that *reduces* the anomaly score:

    F* = F * (1 - lambda*G)

With `G` and `lambda` both bounded in `[0, 1]`, this can only ever move a score
**down**. That is a promise the rest of the engine already relies on --
`channels/base.py` makes channel scores bounded by construction partly to keep
this multiplicand bounded -- so it is enforced here rather than assumed.

**Silence is not protection.** A row the guard could not judge gets `None`, and a
`None` gate leaves the score untouched. The conservative direction is deliberate:
a guard that goes quiet must fail towards alarming, never towards silence.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass

import numpy as np
import numpy.typing as npt
import polars as pl

from app.engine.channels.base import saturate
from app.engine.channels.coherence import SCALE_PERCENTILE

__all__ = [
    "MINIMUM_EXCURSION_HOURS",
    "RATE_VARIABLES",
    "RUN_WINDOW_HOURS",
    "SATURATION_HUMIDITY_PERCENT",
    "SIGNATURES",
    "ExtremeEventGuard",
    "GuardReference",
    "coherence_intact",
    "combine_terms",
    "corroboration",
    "damp",
    "rate_plausibility",
    "structured_persistence",
]

#: The variables whose first difference the rate term reads -- §10.3's four, the
#: same set §10.4 differences for Channel D, so "at the scale" means the same
#: thing in the guard as it does in the channel.
RATE_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity", "vapour_pressure")

#: Above this relative humidity `e > e_s(T)`, i.e. `Td > T` -- thermodynamically
#: impossible. Strictly above, for the reason `channels/coherence.py` states: RH
#: at exactly 100 per cent is ordinary fog and monsoon weather, not a violation.
SATURATION_HUMIDITY_PERCENT = 100.0

#: The trailing window whose median defines "a deviation" for the run-length
#: state. Fixed by `features/context.py`; named here so the guard reads the
#: column that library actually produces rather than a plausible-looking one.
RUN_WINDOW_HOURS = 24

#: §11.2's `N` -- the excursion length at which the persistence term reads 0.5.
#:
#: Three hourly observations. §11.2 fixes the shape ("lasts >= N intervals") and
#: not the number, and the counterexample it names is "a single sample returning
#: to baseline", so `N` has to be the smallest length that is unambiguously not
#: that. Three is also WMO's pressure-tendency interval, already in this codebase
#: as `PRESSURE_TENDENCY_HOURS`, so the guard measures duration on the same clock
#: the pressure feature does. A judgement, exposed rather than buried, and the
#: first thing to revise if the guard turns out to protect too little.
MINIMUM_EXCURSION_HOURS = 3

FloatArray = npt.NDArray[np.float64]


def damp(fused: pl.Series, gate: pl.Series, *, lam: float) -> pl.Series:
    """§11.2's damping law: `F* = F * (1 - lambda*G)`, per row.

    Args:
        fused: The fused anomaly score in `[0, 1]`, `None` where unscored.
        gate: The guard's gate `G` in `[0, 1]`, `None` where the guard had no
            opinion. A `None` gate protects nothing.
        lam: `lambda` in `[0, 1]`, the strength of the protection. Tuned on
            `val`, never on `test`.

    Returns:
        The damped score, `None` exactly where `fused` was `None`.

    Raises:
        ValueError: If `lam` is outside `[0, 1]` or the two series disagree in
            length -- either would break the promise that the guard only reduces.
    """
    if not 0.0 <= lam <= 1.0:
        raise ValueError(f"guard: lambda must lie in [0, 1], got {lam}")
    if fused.len() != gate.len():
        raise ValueError(
            f"guard: fused has length {fused.len()}, the gate {gate.len()}; they must match"
        )

    scores = np.asarray(fused.cast(pl.Float64).to_numpy(), dtype=np.float64)
    gates = np.asarray(gate.cast(pl.Float64).to_numpy(), dtype=np.float64)
    unscored = ~np.isfinite(scores)
    protection = np.where(np.isfinite(gates), gates, 0.0)

    damped = scores * (1.0 - lam * protection)
    return pl.Series(
        fused.name,
        [None if skip else float(value) for skip, value in zip(unscored, damped, strict=True)],
        dtype=pl.Float64,
    )


def rate_plausibility(frame: pl.DataFrame, *, scales: Mapping[str, float]) -> pl.Series:
    """§11.2 term 2: does every variable move at a speed this station has shown before?

    "Real weather moves fast; it does not teleport." Each variable's `|delta|` is
    read against that station's clean 99.9th percentile -- the scale §10.4 already
    normalises against -- through the same `saturate` the channels use, and then
    inverted: `1 - saturate(|delta|, scale)`. So a motionless row reads 1.0, a row
    moving exactly at the clean percentile reads 0.5, and a teleport tends to 0.

    **The worst variable decides, not the average.** One variable moving impossibly
    is what makes an excursion impossible; averaging would let three calm variables
    vote a teleport back into plausibility, which is the sensor fault this guard
    exists to refuse to protect. It is the mirror of `combine_max` on the anomaly
    side (`channels/base.py`): most anomalous variable wins there, least plausible
    wins here.

    Args:
        frame: Rows carrying `{variable}_diff_1h` for each key of `scales`.
        scales: Per-variable clean 99.9th percentile of `|delta|`.

    Returns:
        Plausibility in `[0, 1]` per row, `None` on a row where no variable has a
        first difference yet -- silence, which `damp` treats as no protection.

    Raises:
        ValueError: If a variable named in `scales` has no difference column.
    """
    missing = [name for name in scales if f"{name}_diff_1h" not in frame.columns]
    if missing:
        raise ValueError(f"guard: frame has no first-difference column(s) for {missing}")

    per_variable = {
        name: (
            1.0 - saturate(frame[f"{name}_diff_1h"].abs(), scale=float(scale)).cast(pl.Float64)
        ).rename(name)
        for name, scale in scales.items()
    }
    return (
        pl.DataFrame(per_variable)
        .select(pl.min_horizontal(pl.all()).alias("rate_plausibility"))
        .to_series()
    )


def _all_of(name: str, **parts: pl.Series) -> pl.Series:
    """`min` over required properties, **null-strict**: any unknown makes the whole unknown.

    This is the difference between aggregating *within* one property and combining
    *distinct required* ones. Across variables inside a single term, a variable with
    nothing to say may abstain and the others still speak. Across §11.2's separate
    clauses -- "lasts >= N intervals **and** its trajectory is smooth" -- an unknown
    clause must not be carried by a known one, because the result would grant
    protection on evidence that was never checked, and `damp` reads a high gate as
    "this is real weather".
    """
    frame = pl.DataFrame(dict(parts))
    unknown = pl.any_horizontal(pl.all().is_null())
    return frame.select(
        pl.when(unknown).then(None).otherwise(pl.min_horizontal(pl.all())).alias(name)
    ).to_series()


def _plausible(values: pl.Series, scale: float) -> pl.Series:
    """`1 - saturate(|values|, scale)`: 1.0 at rest, 0.5 at the clean percentile."""
    return (1.0 - saturate(values.abs(), scale=float(scale)).cast(pl.Float64)).rename(values.name)


def coherence_intact(frame: pl.DataFrame, *, scales: Mapping[str, float]) -> pl.Series:
    """§11.2 term 3, the decisive one: do T, P and RH still agree with each other?

    Built from the three quantities §11.2 names rather than by inverting Channel
    D's composite score. The channel and the guard ask the same physical question
    in opposite directions, but the guard has to be able to *say why it protected
    a row* (§11.3), and "Channel D was quiet" is not a reason a forecaster can
    check.

    * **`Td <= T` holds.** A hard violation, so a hard zero: above saturation the
      row is not weather and no amount of smoothness earns it protection. Read from
      raw `humidity`, because `add_derived` clamps the derived `dew_point` to `T`
      and a term written against that column could never fire.
    * **`Delta e` small *or* smoothly varying.** §11.2's clause is a disjunction and
      is implemented as one: a front can move `e` a long way every hour and remain
      perfectly coherent provided it does so at a steady rate. `max` of the two
      halves, so either alone suffices.
    * **`Td` evolving continuously.** The curvature of the dew point -- a dew point
      that teleports is an instrument, not an air mass.

    The three combine by `min`: this is the term §11.2 calls decisive, and a
    decisive term that could be averaged back up by its own sub-clauses would not
    be decisive.

    Args:
        frame: One station's rows on an ascending hourly grid, carrying
            `humidity`, `vapour_pressure` and `dew_point`.
        scales: Clean scales for `vapour_pressure_change`,
            `vapour_pressure_curvature` and `dew_point_curvature`.

    Returns:
        Coherence in `[0, 1]` per row; `None` on rows too early to have a
        curvature and not supersaturated, where the term has nothing to say.

    Raises:
        ValueError: If a required column or scale is absent.
    """
    required = ("humidity", "vapour_pressure", "dew_point")
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"guard: frame has no column(s) {missing}")
    needed = ("vapour_pressure_change", "vapour_pressure_curvature", "dew_point_curvature")
    absent = [name for name in needed if name not in scales]
    if absent:
        raise ValueError(f"guard: no scale(s) for {absent}")

    vapour = frame["vapour_pressure"].cast(pl.Float64)
    dew_point = frame["dew_point"].cast(pl.Float64)

    change = _plausible(vapour.diff().rename("e"), scales["vapour_pressure_change"])
    curvature = _plausible(vapour.diff().diff().rename("e2"), scales["vapour_pressure_curvature"])
    dew_point_curvature = _plausible(
        dew_point.diff().diff().rename("td2"), scales["dew_point_curvature"]
    )

    # "small OR smoothly varying" -- either half alone carries the clause.
    vapour_term = pl.DataFrame({"a": change, "b": curvature}).select(
        pl.max_horizontal(pl.all()).alias("e")
    )["e"]

    intact = _all_of("intact", e=vapour_term, td=dew_point_curvature)

    supersaturated = (frame["humidity"].cast(pl.Float64) > SATURATION_HUMIDITY_PERCENT).fill_null(
        value=False
    )
    return (
        pl.DataFrame({"intact": intact, "bad": supersaturated})
        .select(
            pl.when(pl.col("bad")).then(0.0).otherwise(pl.col("intact")).alias("coherence_intact")
        )
        .to_series()
    )


def structured_persistence(
    frame: pl.DataFrame,
    *,
    minimum_hours: int,
    curvature_scales: Mapping[str, float],
    deviation_scales: Mapping[str, float],
) -> pl.Series:
    """§11.2 term 1: is there an excursion, has it lasted, and does it have a trajectory?

    Three parts, and §11.2 requires all of them. **Magnitude** is how far the
    variable sits from its own trailing median, against that station's clean scale --
    §11.2 says "**the excursion** lasts >= N intervals", and the definite article is
    load-bearing: the clause presupposes that there is an excursion at all.
    **Duration** is the longest same-sign run across the variables, scaled so a run
    of exactly `minimum_hours` reads 0.5. **Structure** is the curvature of every
    variable, worst one deciding, because one variable jumping means the system is
    not moving smoothly.

    All three combine by `min`. A long run that jumps around is not a trajectory; a
    smooth single sample is not an excursion, which §11.2 names explicitly --
    "rather than a single sample returning to baseline"; and **calm weather is not an
    excursion either**, which §11.2 does not spell out because it did not occur to
    anyone that it needed saying.

    *That omission was a real defect, found by measurement rather than by review.*
    Without the magnitude part, a station drifting a hair above its own median for
    three hours scored as fully persistent, so the gate read near-constant over every
    row of every station -- and a near-constant multiplicative damping followed by a
    re-chosen threshold is arithmetically a no-op. The guard's first measured
    `lambda` was zero on both fusion variants for exactly that reason (ADR-0032).

    Args:
        frame: One station's rows, carrying each variable and its
            `{variable}_same_sign_run_{RUN_WINDOW_HOURS}h` column.
        minimum_hours: §11.2's `N`, the duration at which the term reads 0.5.
        curvature_scales: Per-variable clean scale for `|second difference|`.
        deviation_scales: Per-variable clean scale for `|value - trailing median|`.

    Returns:
        Persistence in `[0, 1]` per row, `None` where no variable yet has both a
        run and a curvature.

    Raises:
        ValueError: If a run column or a value column is absent, or
            `minimum_hours` is not positive.
    """
    if minimum_hours <= 0:
        raise ValueError(f"guard: minimum_hours must be positive, got {minimum_hours}")

    runs = {}
    curvatures = {}
    deviations = {}
    for name in curvature_scales:
        run_column = f"{name}_same_sign_run_{RUN_WINDOW_HOURS}h"
        median_column = f"{name}_rollmedian_{RUN_WINDOW_HOURS}h"
        for column in (name, run_column, median_column):
            if column not in frame.columns:
                raise ValueError(f"guard: frame has no column {column!r}")
        values = frame[name].cast(pl.Float64)
        runs[name] = saturate(
            frame[run_column].cast(pl.Float64).rename(name), scale=float(minimum_hours)
        )
        curvatures[name] = _plausible(values.diff().diff().rename(name), curvature_scales[name])
        deviations[name] = saturate(
            (values - frame[median_column].cast(pl.Float64)).abs().rename(name),
            scale=float(deviation_scales[name]),
        )

    # The excursion is in whichever variable is excursing, so the largest deviation
    # and the longest run both carry it; smoothness is required of all of them.
    magnitude = pl.DataFrame(deviations).select(pl.max_horizontal(pl.all()).alias("m"))["m"]
    duration = pl.DataFrame(runs).select(pl.max_horizontal(pl.all()).alias("d"))["d"]
    structure = pl.DataFrame(curvatures).select(pl.min_horizontal(pl.all()).alias("s"))["s"]
    return _all_of(
        "structured_persistence", magnitude=magnitude, duration=duration, structure=structure
    )


#: §11.2's three named signatures, as conditions on the co-movement. Each entry is
#: a tuple of `(column, comparison)` where the comparison is `">"`, `"<"` or
#: `"~"` -- the last meaning "steady", i.e. small against its clean scale.
#:
#: Written as data rather than as three branches so that §11.3's narrative can
#: name the signature that matched, and so that adding a fourth (§11.2 permits it)
#: is a table entry rather than a code path.
SIGNATURES: Mapping[str, tuple[tuple[str, str], ...]] = {
    # T drops, P jumps, RH jumps, all within minutes.
    "convective_downburst": (
        ("temperature_diff_1h", "<"),
        ("pressure_diff_1h", ">"),
        ("humidity_diff_1h", ">"),
    ),
    # T high and sustained, RH low, e steady, P steady-high.
    "heatwave": (
        ("temperature_climatology_z", ">"),
        ("humidity_climatology_z", "<"),
        ("vapour_pressure_diff_1h", "~"),
        ("pressure_diff_1h", "~"),
    ),
    # P falls sustained and monotonically, RH rises, T falls.
    "cyclone_approach": (
        ("pressure_diff_1h", "<"),
        ("humidity_diff_1h", ">"),
        ("temperature_diff_1h", "<"),
    ),
}


def _condition(frame: pl.DataFrame, column: str, comparison: str, scale: float) -> pl.Expr:
    """One signature condition as a 0/1 expression, null where the column is null."""
    value = pl.col(column)
    if comparison == ">":
        met = value > 0.0
    elif comparison == "<":
        met = value < 0.0
    else:
        # "steady": inside half the clean change scale, so "steady" is measured
        # against what this station does while healthy rather than a constant.
        met = value.abs() <= (scale / 2.0)
    return pl.when(value.is_null()).then(None).otherwise(met.cast(pl.Float64))


def corroboration(frame: pl.DataFrame, *, scales: Mapping[str, float]) -> pl.Series:
    """§11.2 term 4: does the co-movement match a known physical signature?

    Each of `SIGNATURES` scores as the fraction of its conditions that hold, and
    the **best-matching** signature decides -- they are alternatives, not
    requirements, and matching any one of them is corroboration.

    **Partial matches earn partial credit.** Real weather rarely matches a textbook
    signature on every variable at once; a term returning only 0 or 1 would turn a
    gate §11.2 defines as continuous into a step function, and would make `lambda`
    impossible to tune smoothly.

    Args:
        frame: Rows carrying the difference and climatology-z columns the
            signatures name.
        scales: Clean scales, used for the "steady" conditions.

    Returns:
        Corroboration in `[0, 1]` per row, `None` where no signature had a single
        readable condition.

    Raises:
        ValueError: If a column a signature names is absent.
    """
    named = {column for conditions in SIGNATURES.values() for column, _ in conditions}
    missing = sorted(column for column in named if column not in frame.columns)
    if missing:
        raise ValueError(f"guard: frame has no column(s) {missing}")

    steady_scale = float(scales.get("vapour_pressure_change", 1.0))
    per_signature = {}
    for signature, conditions in SIGNATURES.items():
        columns = {
            f"{signature}__{column}": _condition(frame, column, comparison, steady_scale)
            for column, comparison in conditions
        }
        scored = frame.select(**columns)
        # A signature abstains only when every one of its conditions is unreadable;
        # otherwise an unreadable condition simply counts as unmet.
        unreadable = scored.select(pl.all_horizontal(pl.all().is_null())).to_series()
        fraction = scored.select(
            (pl.sum_horizontal(pl.all().fill_null(0.0)) / float(len(conditions))).alias("f")
        ).to_series()
        per_signature[signature] = (
            pl.DataFrame({"f": fraction, "u": unreadable})
            .select(pl.when(pl.col("u")).then(None).otherwise(pl.col("f")).alias(signature))
            .to_series()
        )

    return (
        pl.DataFrame(per_signature)
        .select(pl.max_horizontal(pl.all()).alias("corroboration"))
        .to_series()
    )


def combine_terms(
    *,
    coherence: pl.Series,
    persistence: pl.Series,
    rate: pl.Series,
    corroboration: pl.Series,
) -> pl.Series:
    """`G = C * M` -- §11.2's terms into one gate in `[0, 1]`.

    **Coherence multiplies; the rest average.** §11.2 calls term 3 "the decisive
    term", and multiplication is what makes that structural: an incoherent
    excursion earns no protection however persistent, however smooth, however
    textbook its co-movement. A weighted sum would let three agreeable terms
    outvote physics, which is precisely how a sensor fault dressed as weather gets
    itself protected -- the one outcome §11.2 exists to prevent.

    The other three are contributors -- §11.2 says only that "G rises with" them --
    so they average, and one with nothing to say abstains rather than voting zero.
    Coherence cannot abstain: an unknown decisive term leaves the whole gate
    unknown, and `damp` protects nothing on an unknown gate.

    Returns:
        The gate per row, `None` where coherence is unknown or no contributor
        spoke.
    """
    contributors = pl.DataFrame(
        {"persistence": persistence, "rate": rate, "corroboration": corroboration}
    )
    silent = contributors.select(pl.all_horizontal(pl.all().is_null())).to_series()
    mean = contributors.select(pl.mean_horizontal(pl.all()).alias("m")).to_series()

    return (
        pl.DataFrame({"c": coherence, "m": mean, "silent": silent})
        .select(
            pl.when(pl.col("c").is_null() | pl.col("silent"))
            .then(None)
            .otherwise(pl.col("c") * pl.col("m"))
            .alias("gate")
        )
        .to_series()
    )


@dataclass(frozen=True)
class GuardReference:
    """The per-station clean scales every §11.2 term is measured against."""

    rate_scales: Mapping[str, float]
    curvature_scales: Mapping[str, float]
    deviation_scales: Mapping[str, float]
    coherence_scales: Mapping[str, float]


class ExtremeEventGuard:
    """§11.2's gate, fitted on one station's clean record and applied to its rows.

    Fitted-then-applied for the reason `channels/base.py` gives: every scale here is
    a per-station property of clean data, and a guard scored before it is fitted
    would be silently unnormalised rather than loudly wrong.
    """

    def __init__(self, *, minimum_hours: int = MINIMUM_EXCURSION_HOURS) -> None:
        self._minimum_hours = minimum_hours
        self._reference: GuardReference | None = None

    @property
    def reference(self) -> GuardReference:
        return self._fitted()

    def fit(self, clean: pl.DataFrame) -> None:
        """Take every scale from one station's clean record at the 99.9th percentile.

        The same percentile and the same `saturate` the channels use (§10.4), so
        "at the scale" means the same thing everywhere in the engine.
        """
        rate_scales = {name: _clean_scale(clean[f"{name}_diff_1h"]) for name in RATE_VARIABLES}
        curvature_scales = {
            name: _clean_scale(clean[name].cast(pl.Float64).diff().diff())
            for name in RATE_VARIABLES
        }
        deviation_scales = {
            name: _clean_scale(
                clean[name].cast(pl.Float64)
                - clean[f"{name}_rollmedian_{RUN_WINDOW_HOURS}h"].cast(pl.Float64)
            )
            for name in RATE_VARIABLES
        }
        coherence_scales = {
            "vapour_pressure_change": _clean_scale(
                clean["vapour_pressure"].cast(pl.Float64).diff()
            ),
            "vapour_pressure_curvature": curvature_scales["vapour_pressure"],
            "dew_point_curvature": _clean_scale(clean["dew_point"].cast(pl.Float64).diff().diff()),
        }
        self._reference = GuardReference(
            rate_scales=rate_scales,
            curvature_scales=curvature_scales,
            deviation_scales=deviation_scales,
            coherence_scales=coherence_scales,
        )

    def terms(self, frame: pl.DataFrame) -> dict[str, pl.Series]:
        """Each §11.2 term separately -- what §11.3's narrative quotes."""
        reference = self._fitted()
        return {
            "coherence": coherence_intact(frame, scales=reference.coherence_scales),
            "persistence": structured_persistence(
                frame,
                minimum_hours=self._minimum_hours,
                curvature_scales=reference.curvature_scales,
                deviation_scales=reference.deviation_scales,
            ),
            "rate": rate_plausibility(frame, scales=reference.rate_scales),
            "corroboration": corroboration(frame, scales=reference.coherence_scales),
        }

    def gate(self, frame: pl.DataFrame) -> pl.Series:
        """`G` per row, in `[0, 1]`, `None` where the guard had no opinion."""
        return combine_terms(**self.terms(frame))

    def _fitted(self) -> GuardReference:
        if self._reference is None:
            raise RuntimeError("ExtremeEventGuard has not been fitted. Call fit() on clean data.")
        return self._reference


def _clean_scale(values: pl.Series) -> float:
    """The 99.9th percentile of `|values|` over the clean record, or 0.0 if unusable."""
    magnitude = values.cast(pl.Float64).abs().drop_nulls().drop_nans()
    if magnitude.len() == 0:
        return 0.0
    scale = magnitude.quantile(SCALE_PERCENTILE)
    return float(scale) if scale is not None and math.isfinite(scale) else 0.0
