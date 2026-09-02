"""The nine injections of §9.1 — FaultLab's ground truth generator.

FaultLab is a product component, not a test utility (§9): it is what makes the
demo deterministic, what produces the labels every benchmark is scored against,
and what a judge watches on a button press. That standing has consequences this
module takes seriously.

**Magnitudes scale with the station, never with a constant.** Every injection
is expressed in multiples of `sigma_r`, the station's own residual scale
(`residual_scale.py`), because eight degrees is a gross fault at Srinagar in
January and an ordinary afternoon at Ahmedabad. `sigma_r` is passed in and
never computed here — see ADR-0015 for why that seam exists and what P3 owes
it.

**The window says where; severity says how hard.** `FaultWindow` is half-open
`[start, end)`, so a duration is exactly `end - start` with no off-by-one to
argue about. §9.1 parameterises FROZEN, MISSING and COMMUNICATION by *duration*
rather than magnitude; for those, severity selects `D` when the scenario layer
builds the window (`duration_for`), and the window it produces is authoritative
here. An injector never second-guesses the window it was handed.

**Nothing is mutated and nothing is random without a seed.** Polars frames are
returned new, and every stochastic injector draws from a generator seeded per
call, because §9.2 requires scenario plus seed to produce byte-identical
output. A scenario that cannot be replayed is not a fixture, and a demo that
cannot be rehearsed is not a demo.
"""

from __future__ import annotations

import datetime as dt
import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import polars as pl

from app.engine.physics import saturation_vapour_pressure, vapour_pressure
from app.schemas.common import FaultType, SeverityBand, Variable

__all__ = [
    "CALIBRATION_C",
    "COMMUNICATION_D_HOURS",
    "FROZEN_D_HOURS",
    "INJECTORS",
    "MISSING_D_HOURS",
    "MULTIVARIATE_E_FACTOR",
    "NOISE_M",
    "SPIKE_K",
    "FaultWindow",
    "InjectionResult",
    "duration_for",
    "inject",
]

# --------------------------------------------------------------------------
# §9.1's severity parameterisation, transcribed. These numbers are the
# benchmark's entire severity axis, so each table names the row it comes from.
# --------------------------------------------------------------------------

#: SPIKE and DROP: `k in {3, 6, 12, 25}` -> mild / moderate / severe / gross.
SPIKE_K: Mapping[SeverityBand, int] = {
    SeverityBand.MILD: 3,
    SeverityBand.MODERATE: 6,
    SeverityBand.SEVERE: 12,
    SeverityBand.GROSS: 25,
}

#: DRIFT reaches `k*sigma_r` in total, using the same `k` ladder as SPIKE — the
#: difference between them is the shape, not the size.
DRIFT_K: Mapping[SeverityBand, int] = SPIKE_K

#: CALIBRATION_OFFSET: `c in {1, 3, 8}*sigma_r`. Three magnitudes for four
#: bands, so MILD and MODERATE share the smallest step; the alternative is
#: inventing a fourth constant §9.1 does not give.
CALIBRATION_C: Mapping[SeverityBand, int] = {
    SeverityBand.MILD: 1,
    SeverityBand.MODERATE: 3,
    SeverityBand.SEVERE: 3,
    SeverityBand.GROSS: 8,
}

#: NOISE: `m in {2, 5, 10}`. Three multipliers, four bands — same treatment.
NOISE_M: Mapping[SeverityBand, int] = {
    SeverityBand.MILD: 2,
    SeverityBand.MODERATE: 2,
    SeverityBand.SEVERE: 10,
    SeverityBand.GROSS: 10,
}

#: FROZEN: `D in {3, 6, 12, 48} h` — the one duration ladder with four values.
FROZEN_D_HOURS: Mapping[SeverityBand, int] = {
    SeverityBand.MILD: 3,
    SeverityBand.MODERATE: 6,
    SeverityBand.SEVERE: 12,
    SeverityBand.GROSS: 48,
}

#: MISSING: `D in {1, 3, 12} h`.
MISSING_D_HOURS: Mapping[SeverityBand, int] = {
    SeverityBand.MILD: 1,
    SeverityBand.MODERATE: 3,
    SeverityBand.SEVERE: 3,
    SeverityBand.GROSS: 12,
}

#: COMMUNICATION: `D in {1, 6, 24} h`.
COMMUNICATION_D_HOURS: Mapping[SeverityBand, int] = {
    SeverityBand.MILD: 1,
    SeverityBand.MODERATE: 6,
    SeverityBand.SEVERE: 6,
    SeverityBand.GROSS: 24,
}

#: MULTIVARIATE: §9.1 grades this one "subtle / obvious" rather than in four
#: bands, so the four map onto two. The number is the factor by which derived
#: vapour pressure `e` is made to jump — §9.1's own "e jumps 3x" for the
#: obvious case.
MULTIVARIATE_E_FACTOR: Mapping[SeverityBand, float] = {
    SeverityBand.MILD: 1.5,
    SeverityBand.MODERATE: 1.5,
    SeverityBand.SEVERE: 3.0,
    SeverityBand.GROSS: 3.0,
}

_DURATION_TABLES: Mapping[FaultType, Mapping[SeverityBand, int]] = {
    FaultType.FROZEN: FROZEN_D_HOURS,
    FaultType.MISSING: MISSING_D_HOURS,
    FaultType.COMMUNICATION: COMMUNICATION_D_HOURS,
}

#: How long a non-duration fault occupies when a scenario needs a window for
#: one. SPIKE and DROP are single-sample by definition; the rest are given a
#: modest default the scenario layer may override. Stated here so no caller has
#: to guess, and marked as the judgement it is rather than a §9.1 value.
_DEFAULT_D_HOURS: Mapping[FaultType, int] = {
    FaultType.SPIKE: 1,
    FaultType.DROP: 1,
    FaultType.DRIFT: 12,
    FaultType.NOISE: 6,
    FaultType.MULTIVARIATE: 3,
    FaultType.CALIBRATION_OFFSET: 6,
}


@dataclass(frozen=True, slots=True)
class FaultWindow:
    """Half-open `[start, end)`. Duration is exactly `end - start`."""

    start: dt.datetime
    end: dt.datetime

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError(f"fault window must be non-empty: {self.start} to {self.end}")

    @property
    def duration(self) -> dt.timedelta:
        return self.end - self.start


@dataclass(frozen=True, slots=True)
class InjectionResult:
    """The faulted frame plus exactly which rows were touched.

    `first_affected`/`last_affected` become the label's `t_start`/`t_end`. They
    are reported by the injector rather than inferred by the caller because an
    injector that changed rows it did not report would produce ground truth
    that is wrong — and a benchmark scored against wrong ground truth is worse
    than no benchmark.
    """

    frame: pl.DataFrame
    affected_rows: int
    first_affected: dt.datetime | None
    last_affected: dt.datetime | None
    injected_magnitude: float


def duration_for(fault_type: FaultType, severity: SeverityBand) -> dt.timedelta:
    """How long this fault runs at this severity (§9.1's duration ladders).

    The scenario layer calls this to build a window; the injector then treats
    that window as authoritative. Keeping the tables here and the window
    construction there is what stops the two from disagreeing.
    """
    table = _DURATION_TABLES.get(fault_type)
    hours = table[severity] if table is not None else _DEFAULT_D_HOURS[fault_type]
    return dt.timedelta(hours=hours)


def _window_mask(frame: pl.DataFrame, window: FaultWindow) -> pl.Series:
    return (pl.col("time") >= window.start) & (pl.col("time") < window.end)


def _first_index_in(frame: pl.DataFrame, window: FaultWindow) -> int | None:
    times = frame["time"].to_list()
    for index, moment in enumerate(times):
        if window.start <= moment < window.end:
            return index
    return None


def _affected_times(frame: pl.DataFrame, window: FaultWindow) -> list[dt.datetime]:
    return [t for t in frame["time"].to_list() if window.start <= t < window.end]


# --------------------------------------------------------------------------
# The nine injectors. Each returns (faulted frame, magnitude actually applied).
# --------------------------------------------------------------------------


def _offset_first_sample(
    frame: pl.DataFrame, column: str, window: FaultWindow, delta: float
) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """SPIKE and DROP: one sample, moved by `delta`.

    Reports exactly that one sample. Reporting the whole window instead would
    label five clean observations as faulted, and every one of them would then
    be scored as a miss — quietly depressing recall for a detector that did
    nothing wrong.
    """
    index = _first_index_in(frame, window)
    if index is None:
        return frame, 0.0, []
    values = frame[column].to_list()
    values[index] = None if values[index] is None else values[index] + delta
    touched = [frame["time"].to_list()[index]]
    return frame.with_columns(pl.Series(column, values)), delta, touched


def _inject_spike(ctx: _Context) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    return _offset_first_sample(
        ctx.frame, ctx.column, ctx.window, SPIKE_K[ctx.severity] * ctx.sigma_r
    )


def _inject_drop(ctx: _Context) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    return _offset_first_sample(
        ctx.frame, ctx.column, ctx.window, -SPIKE_K[ctx.severity] * ctx.sigma_r
    )


def _inject_frozen(ctx: _Context) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """Hold the last valid value from *before* the window across it.

    Freezing to the window's own first value would be a no-op wherever the
    series happens to be flat, which is exactly where a frozen-sensor bug would
    hide.
    """
    values = ctx.frame[ctx.column].to_list()
    index = _first_index_in(ctx.frame, ctx.window)
    if index is None:
        return ctx.frame, 0.0, []

    held = next((values[i] for i in range(index - 1, -1, -1) if values[i] is not None), None)
    if held is None:
        held = values[index]

    times = ctx.frame["time"].to_list()
    for i, moment in enumerate(times):
        if ctx.window.start <= moment < ctx.window.end:
            values[i] = held
    return (
        ctx.frame.with_columns(pl.Series(ctx.column, values)),
        0.0,
        _affected_times(ctx.frame, ctx.window),
    )


def _inject_drift(ctx: _Context) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """A linear ramp reaching `k*sigma_r` over the window's full duration.

    Zero excursion at `t0`: a drift that begins with a jump is a calibration
    offset wearing a ramp, and TM-07 depends on the two being distinguishable.
    """
    total = DRIFT_K[ctx.severity] * ctx.sigma_r
    seconds = ctx.window.duration.total_seconds()
    values = ctx.frame[ctx.column].to_list()
    for i, moment in enumerate(ctx.frame["time"].to_list()):
        if ctx.window.start <= moment < ctx.window.end and values[i] is not None:
            elapsed = (moment - ctx.window.start).total_seconds()
            values[i] = values[i] + total * elapsed / seconds
    return (
        ctx.frame.with_columns(pl.Series(ctx.column, values)),
        total,
        _affected_times(ctx.frame, ctx.window),
    )


def _inject_noise(ctx: _Context) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """Additive Gaussian noise of scale `m*sigma_r` across the window."""
    scale = NOISE_M[ctx.severity] * ctx.sigma_r
    rng = random.Random(ctx.seed)
    values = ctx.frame[ctx.column].to_list()
    for i, moment in enumerate(ctx.frame["time"].to_list()):
        if ctx.window.start <= moment < ctx.window.end and values[i] is not None:
            values[i] = values[i] + rng.gauss(0.0, scale)
    return (
        ctx.frame.with_columns(pl.Series(ctx.column, values)),
        scale,
        _affected_times(ctx.frame, ctx.window),
    )


def _inject_missing(ctx: _Context) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """Null one variable across the window, leaving the others present.

    MISSING is one variable absent; COMMUNICATION is all of them. Collapsing
    the distinction would make TM-09's "one alert, not three" untestable.
    """
    return (
        ctx.frame.with_columns(
            pl.when(_window_mask(ctx.frame, ctx.window))
            .then(None)
            .otherwise(pl.col(ctx.column))
            .alias(ctx.column)
        ),
        0.0,
        _affected_times(ctx.frame, ctx.window),
    )


def _inject_communication(
    ctx: _Context,
) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """Every measured variable absent at once — no heartbeat (§9.1)."""
    mask = _window_mask(ctx.frame, ctx.window)
    return (
        ctx.frame.with_columns(
            *(
                pl.when(mask).then(None).otherwise(pl.col(variable)).alias(variable)
                for variable in (v.value for v in Variable)
            )
        ),
        0.0,
        _affected_times(ctx.frame, ctx.window),
    )


def _inject_calibration_offset(
    ctx: _Context,
) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """A permanent step from the window start to the end of the series.

    Permanence is the defining property. §9.1 calls this the most common real
    AWS failure and the hardest to catch precisely because it never returns to
    baseline — an offset that ends is a bump, and a detector tuned on bumps
    will miss the real thing.
    """
    step = CALIBRATION_C[ctx.severity] * ctx.sigma_r
    return (
        ctx.frame.with_columns(
            pl.when(pl.col("time") >= ctx.window.start)
            .then(pl.col(ctx.column) + step)
            .otherwise(pl.col(ctx.column))
            .alias(ctx.column)
        ),
        step,
        # Permanent: every sample from the window start to the end of the
        # series is faulted, which is more rows than the window names. The
        # label has to say so, or the tail reads as clean data the detector
        # keeps alarming on.
        [t for t in ctx.frame["time"].to_list() if t >= ctx.window.start],
    )


def _inject_multivariate(
    ctx: _Context,
) -> tuple[pl.DataFrame, float, list[dt.datetime]]:
    """Move humidity alone so derived vapour pressure `e` jumps by a factor.

    §9.1 offers two examples; the first ("force RH so derived `Td > T`") is
    unreachable here, because `Td` is derived from `(T, RH)` and never
    ingested, so `Td > T` needs `RH > 100` — a plain range violation Layer 0
    catches without any multivariate reasoning. This implements the second:
    `e` is an air-mass property that does not change by a factor of three in an
    hour while the temperature holds still, yet every individual value stays
    unremarkable and no single-variable check can see it. ADR-0015 records the
    divergence.

    Direction is chosen deterministically, not randomly: raising `e` is
    preferred, but when that would push RH past 100 the factor is applied
    downward instead, so the injection never manufactures the range violation
    it is designed to avoid.
    """
    factor = MULTIVARIATE_E_FACTOR[ctx.severity]
    temperatures = ctx.frame[Variable.TEMPERATURE.value].to_list()
    humidities = ctx.frame[Variable.HUMIDITY.value].to_list()

    for i, moment in enumerate(ctx.frame["time"].to_list()):
        if not (ctx.window.start <= moment < ctx.window.end):
            continue
        temperature, humidity = temperatures[i], humidities[i]
        if temperature is None or humidity is None:
            continue
        target = vapour_pressure(temperature, humidity) * factor
        saturation = saturation_vapour_pressure(temperature)
        if 100.0 * target / saturation > 100.0:
            target = vapour_pressure(temperature, humidity) / factor
        humidities[i] = 100.0 * target / saturation

    return (
        ctx.frame.with_columns(pl.Series(Variable.HUMIDITY.value, humidities)),
        factor,
        _affected_times(ctx.frame, ctx.window),
    )


@dataclass(frozen=True, slots=True)
class _Context:
    """Everything an injector needs, so each has one uniform signature."""

    frame: pl.DataFrame
    column: str
    window: FaultWindow
    severity: SeverityBand
    sigma_r: float
    seed: int


INJECTORS: Mapping[
    FaultType, Callable[[_Context], tuple[pl.DataFrame, float, list[dt.datetime]]]
] = {
    FaultType.SPIKE: _inject_spike,
    FaultType.DROP: _inject_drop,
    FaultType.FROZEN: _inject_frozen,
    FaultType.DRIFT: _inject_drift,
    FaultType.NOISE: _inject_noise,
    FaultType.MISSING: _inject_missing,
    FaultType.COMMUNICATION: _inject_communication,
    FaultType.MULTIVARIATE: _inject_multivariate,
    FaultType.CALIBRATION_OFFSET: _inject_calibration_offset,
}


def inject(
    frame: pl.DataFrame,
    *,
    fault_type: FaultType,
    variable: Variable | None,
    severity: SeverityBand,
    window: FaultWindow,
    sigma_r: float,
    seed: int,
) -> InjectionResult:
    """Apply one §9.1 fault to a copy of `frame`.

    Args:
        frame: Clean observations, with `time` plus the three measured
            variables. Never mutated.
        fault_type: Which of the nine.
        variable: Which variable it acts on. Must be `None` for COMMUNICATION,
            which removes every variable at once, and must be named otherwise —
            the same rule `FaultInjectionRequest` enforces on the wire, because
            an injector more permissive than its own API contract is a bug
            waiting to reach the demo.
        severity: Selects the magnitude or duration parameter from §9.1's
            tables.
        window: Half-open `[start, end)`. Authoritative — the injector does not
            re-derive it from `severity`.
        sigma_r: The station's residual scale. Passed in, never computed here.
        seed: Seeds any stochastic component, so scenario plus seed reproduces
            byte-identical output (§9.2).

    Returns:
        The faulted frame and exactly which rows were touched.
    """
    if fault_type is FaultType.COMMUNICATION and variable is not None:
        raise ValueError(
            "COMMUNICATION removes every variable at once (§9.1); naming one "
            "misrepresents what the injection does"
        )
    if fault_type is not FaultType.COMMUNICATION and variable is None:
        raise ValueError(f"{fault_type} acts on a single variable and needs one named")
    if sigma_r <= 0.0:
        raise ValueError(
            f"sigma_r must be positive; got {sigma_r}. A zero scale makes every "
            "injected magnitude zero, which is a fault suite that changes nothing"
        )

    context = _Context(
        frame=frame,
        column=(variable or Variable.TEMPERATURE).value,
        window=window,
        severity=severity,
        sigma_r=sigma_r,
        seed=seed,
    )
    faulted, magnitude, affected = INJECTORS[fault_type](context)

    return InjectionResult(
        frame=faulted,
        affected_rows=len(affected),
        first_affected=affected[0] if affected else None,
        last_affected=affected[-1] if affected else None,
        injected_magnitude=magnitude,
    )
