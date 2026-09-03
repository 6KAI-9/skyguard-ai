"""§9.2's realism rules and §9.3's three suites — the part that matters most.

§9.2 says it outright: "Injection realism rules — these matter more than the
injectors." Each rule guards a failure that makes the benchmark look *better*
rather than broken, which is why none of them can be left to care at call sites:

- **Base rate.** Real AWS fault prevalence is 0.5-5 per cent of observations.
  Inject at 20 per cent and every metric improves because the prior moved, not
  the detector.
- **Severity stratification.** A suite missing the mild band reports a
  flattering F1 because the hard cases are simply absent.
- **The extreme-event holdout.** Real extremes stay clean so EEPR measures
  preservation. One injection inside a holdout window turns the metric that
  makes this project distinctive into an ordinary detection score.

**Permanent faults and the base rate.** CALIBRATION_OFFSET is permanent by
definition (§9.1), so it faults every observation from its start to the end of
the record. Placed early in a four-year series it alone would fault most of the
data and make 0.5-5 per cent unreachable. It is therefore placed late enough
that its tail fits inside the remaining budget — which is not a fudge but the
honest reading of "0.5-5 per cent **of observations**": a permanent offset in
the middle of the record really would fault half of it, and such a record is
not the 0.5-5 per cent regime §9.2 describes. ADR-0015 records this.

**Coverage is the suite; the base rate is a ceiling.** §9.2 makes
stratification mandatory and the base rate a range, and the two pull against
each other: one pass of every declared fault type, band and variable is 92
injections, which on a four-year hourly series lands near 1.4 per cent — inside
§9.2's 0.5-5 per cent — but on a three-month series would be 17 per cent. So a
suite is exactly one full coverage pass, and `max_base_rate` is the ceiling that
pass must fit under. A series too short to hold a stratified suite inside the
ceiling is rejected, because the alternative is dropping a severity band to fit,
which violates the rule that matters more.
"""

from __future__ import annotations

import datetime as dt
import itertools
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

import polars as pl
import yaml

from app.faultlab.injectors import FaultWindow, duration_for, inject
from app.faultlab.labels import FaultLabel, label_from_injection
from app.faultlab.residual_scale import seasonal_persistence_scale
from app.schemas.common import FaultType, SeverityBand, Variable
from app.schemas.faultlab import FaultScenario

__all__ = [
    "BASE_RATE_RANGE",
    "SCENARIOS_PATH",
    "SUITES",
    "HoldoutWindow",
    "SuiteResult",
    "SuiteSpec",
    "build_suite",
    "load_scenarios",
    "select_extreme_holdout",
]

#: §9.2: "Real AWS fault prevalence is roughly 0.5-5% of observations."
BASE_RATE_RANGE: tuple[float, float] = (0.005, 0.05)

_REPO_ROOT = Path(__file__).resolve().parents[3]

#: The shipped scenario definitions. §9.3 puts the suites under
#: `benchmarks/scenarios/`; §1.1's forbidden list spells the same directory
#: `faultlab/scenarios/`. The code block in §9.3 is the more specific of the
#: two, so it wins, and ADR-0015 records the divergence.
SCENARIOS_PATH = _REPO_ROOT / "benchmarks" / "scenarios" / "scenarios.yaml"


@dataclass(frozen=True, slots=True)
class SuiteSpec:
    """One of §9.3's three suites, and the seed range that identifies it."""

    name: str
    seed_start: int
    seed_end: int
    sealed: bool

    def seeds(self) -> range:
        return range(self.seed_start, self.seed_end + 1)


#: §9.3's three suites, verbatim. Non-overlapping seed ranges are what stops a
#: threshold tuned on val from being "validated" against the same injections.
SUITES: dict[str, SuiteSpec] = {
    "dev": SuiteSpec("dev", 1000, 1099, sealed=False),
    "val": SuiteSpec("val", 2000, 2099, sealed=False),
    "test": SuiteSpec("test", 3000, 3099, sealed=True),
}


@dataclass(frozen=True, slots=True)
class HoldoutWindow:
    """A stretch of real extreme weather that must never be injected into.

    `reason` is required rather than decorative: a holdout window without a
    stated basis is a hole in the benchmark that nobody can audit afterwards,
    and "we held out the extremes" stops being a falsifiable claim.
    """

    station_id: str
    start: dt.datetime
    end: dt.datetime
    reason: str


@dataclass(frozen=True, slots=True)
class SuiteResult:
    """One built suite, and the parameters it was built with.

    `sigma_r` is reported rather than left implicit because every injected
    magnitude is `k * sigma_r` of it (§9.1), so a suite whose sigma is recorded
    nowhere cannot be audited against the artefact it produced. It is written
    into the suite MANIFEST, which is what §14.6 means by a number originating
    in a generated file rather than in prose. ADR-0017 changed the estimator;
    recording it is what stops the next change being invisible.
    """

    frame: pl.DataFrame
    labels: tuple[FaultLabel, ...]
    base_rate: float
    faulted_rows: int
    total_rows: int
    sigma_r: dict[str, float]


def load_scenarios(path: Path | None = None) -> tuple[FaultScenario, ...]:
    """Load the scenario definitions, validated through the frozen contract.

    Parsing into `FaultScenario` rather than raw dicts means a scenario file
    that disagrees with the Day-2 API contract fails here, at build time,
    instead of at the demo.
    """
    source = path or SCENARIOS_PATH
    payload = yaml.safe_load(source.read_text(encoding="utf-8"))
    return tuple(FaultScenario(**entry) for entry in payload["scenarios"])


def select_extreme_holdout(
    frame: pl.DataFrame,
    *,
    station_id: str,
    percentile: float = 0.995,
    pad: dt.timedelta = dt.timedelta(days=1),
) -> tuple[HoldoutWindow, ...]:
    """Derive the extreme-event holdout from the data, by a stated rule.

    Two rules, both computed from this station's own distribution rather than
    from absolute thresholds — a 42 degC day is unremarkable in Ahmedabad and
    unheard of in Srinagar:

    1. **Heat.** Days whose maximum temperature exceeds the station's
       `percentile` of daily maxima.
    2. **Pressure collapse.** Days whose 24-hour pressure fall exceeds the same
       percentile of falls — the cyclone-approach signature §11.2 names.

    Each window is padded either side so the run-up and recovery stay clean
    too; a detector that fires on the shoulder of a real heatwave is failing
    the same test as one that fires on its peak.

    Returns an empty tuple when the series is too short to establish a
    distribution, which the caller must treat as "no holdout established" and
    not as "no extremes exist".
    """
    if frame.height < 24 * 30:
        return ()

    daily = (
        frame.select("time", "temperature", "pressure")
        .group_by_dynamic("time", every="1d")
        .agg(
            pl.col("temperature").max().alias("t_max"),
            pl.col("pressure").min().alias("p_min"),
            pl.col("pressure").max().alias("p_max"),
        )
        .with_columns((pl.col("p_max") - pl.col("p_min")).alias("p_fall"))
        .drop_nulls()
    )
    if daily.height < 30:
        return ()

    windows: list[HoldoutWindow] = []
    hot_cut = daily["t_max"].quantile(percentile)
    fall_cut = daily["p_fall"].quantile(percentile)

    for row in daily.iter_rows(named=True):
        day: dt.datetime = row["time"]
        if hot_cut is not None and row["t_max"] >= hot_cut:
            windows.append(
                HoldoutWindow(
                    station_id=station_id,
                    start=day - pad,
                    end=day + dt.timedelta(days=1) + pad,
                    reason=(
                        f"daily maximum {row['t_max']:.1f} degC at or above this "
                        f"station's {percentile:.1%} percentile of daily maxima"
                    ),
                )
            )
        elif fall_cut is not None and row["p_fall"] >= fall_cut:
            windows.append(
                HoldoutWindow(
                    station_id=station_id,
                    start=day - pad,
                    end=day + dt.timedelta(days=1) + pad,
                    reason=(
                        f"intraday pressure fall {row['p_fall']:.1f} hPa at or above "
                        f"this station's {percentile:.1%} percentile of falls"
                    ),
                )
            )
    return tuple(windows)


def _overlaps_holdout(
    start: dt.datetime, end: dt.datetime, holdout: Sequence[HoldoutWindow], station_id: str
) -> bool:
    return any(
        window.station_id == station_id and start < window.end and end > window.start
        for window in holdout
    )


def _combinations(
    scenarios: Iterable[FaultScenario],
) -> list[tuple[FaultScenario, SeverityBand, Variable | None]]:
    """Every (scenario, band, variable) triple the scenario set declares.

    Enumerated up front and walked in order, so severity coverage is a
    structural property of the walk rather than something a random draw is
    hoped to achieve.
    """
    triples: list[tuple[FaultScenario, SeverityBand, Variable | None]] = []
    for scenario in scenarios:
        variables: list[Variable | None] = (
            [None] if scenario.fault_type is FaultType.COMMUNICATION else list(scenario.variables)
        )
        for band, variable in itertools.product(scenario.severity_bands, variables):
            triples.append((scenario, band, variable))
    return triples


def _sigma_by_variable(frame: pl.DataFrame) -> dict[Variable, float]:
    """`sigma_r` per variable, from seasonally-adjusted persistence residuals.

    ADR-0017: the estimator is `x(t-1) + x(t-24) - x(t-25)`, a one-step naive
    forecast that annihilates a linear trend and any 24-hour periodic shape, so
    what it leaves is much closer to what a temporal model could not have
    predicted. It measured 27-46 per cent tighter than the second-difference
    estimator it replaces, across all nine vendored stations — and tighter is
    the honest direction, because a larger `sigma_r` makes every injected fault
    larger and therefore easier to catch.
    """
    return {
        variable: seasonal_persistence_scale(
            frame[variable.value].to_list(), allow_degenerate=False
        )
        for variable in Variable
    }


def build_suite(
    frame: pl.DataFrame,
    *,
    suite: SuiteSpec,
    scenarios: Sequence[FaultScenario],
    holdout: Sequence[HoldoutWindow],
    max_base_rate: float = BASE_RATE_RANGE[1],
) -> SuiteResult:
    """Build one sealed-or-working suite over a station's clean series.

    The suite is one full coverage pass over every (scenario, band, variable)
    the scenario set declares, which is what makes §9.2's mandatory severity
    stratification a structural property rather than something a random draw is
    hoped to achieve. `max_base_rate` is the ceiling that pass must fit under,
    not a target to converge on — see the module docstring for why those cannot
    both be satisfied.

    Windows are placed by a generator seeded from the suite's own seed range,
    so `(suite, frame)` reproduces byte-identical output (§9.2, PROP-05) while
    dev, val and test get genuinely different injections.

    Raises:
        ValueError: If `max_base_rate` sits outside §9.2's range; if the
            holdout leaves nowhere to inject; or if one stratified pass cannot
            fit inside the ceiling, which means the series is too short for a
            valid suite rather than that a band should be dropped.
    """
    low, high = BASE_RATE_RANGE
    if not low <= max_base_rate <= high:
        raise ValueError(
            f"max base rate {max_base_rate:.3f} is outside §9.2's "
            f"{low:.3f}-{high:.3f}: an inflated positive rate makes every metric "
            "look better and invalidates the whole benchmark"
        )

    times: list[dt.datetime] = frame["time"].to_list()
    station_id = str(frame["station_id"][0])
    total_rows = frame.height
    budget = round(max_base_rate * total_rows)

    sigma = _sigma_by_variable(frame)
    triples = _combinations(scenarios)
    rng = random.Random(suite.seed_start)
    seeds = itertools.cycle(suite.seeds())

    faulted = frame
    labels: list[FaultLabel] = []
    faulted_times: set[dt.datetime] = set()

    for scenario, band, variable in triples:
        duration = duration_for(scenario.fault_type, band)
        placed = _place(
            times=times,
            duration=duration,
            holdout=holdout,
            station_id=station_id,
            rng=rng,
            permanent=scenario.fault_type is FaultType.CALIBRATION_OFFSET,
            tail_budget=max(1, budget - len(faulted_times)),
        )
        if placed is None:
            continue

        seed = next(seeds)
        result = inject(
            faulted,
            fault_type=scenario.fault_type,
            variable=variable,
            severity=band,
            window=placed,
            sigma_r=sigma[variable or Variable.TEMPERATURE],
            seed=seed,
        )
        if result.first_affected is None:
            continue

        faulted = result.frame
        labels.append(
            label_from_injection(
                result,
                station_id=station_id,
                fault_type=scenario.fault_type,
                variable=variable,
                severity=band,
                scenario_id=f"{suite.name}-{scenario.id}-{band.value}",
                seed=seed,
            )
        )
        faulted_times.update(t for t in times if result.first_affected <= t <= result.last_affected)

    if not labels:
        raise ValueError(
            "no injection could be placed: the extreme-event holdout covers the "
            "whole series, so this suite would be empty rather than clean"
        )

    base_rate = len(faulted_times) / total_rows
    if base_rate > max_base_rate:
        raise ValueError(
            f"one stratified pass faults {base_rate:.1%} of this series, above "
            f"the {max_base_rate:.1%} ceiling. The series is too short for a "
            "valid suite — dropping a severity band to fit would violate §9.2's "
            "stratification rule, which matters more than the ceiling"
        )
    if base_rate < low:
        raise ValueError(
            f"one stratified pass faults only {base_rate:.2%} of this series, "
            f"below §9.2's {low:.1%} floor — too sparse to be the 0.5-5 per cent "
            "regime §9.2 describes"
        )

    return SuiteResult(
        frame=faulted,
        labels=tuple(labels),
        base_rate=base_rate,
        faulted_rows=len(faulted_times),
        total_rows=total_rows,
        sigma_r={variable.value: value for variable, value in sigma.items()},
    )


def _place(
    *,
    times: Sequence[dt.datetime],
    duration: dt.timedelta,
    holdout: Sequence[HoldoutWindow],
    station_id: str,
    rng: random.Random,
    permanent: bool,
    tail_budget: int,
    attempts: int = 200,
) -> FaultWindow | None:
    """Find a window that fits and touches no holdout, or `None`.

    A permanent fault is placed in the tail, close enough to the end that the
    rows it faults fit `tail_budget`. Placing it centrally would fault half the
    record and put the suite far outside §9.2's base rate.
    """
    if len(times) < 3:
        return None

    if permanent:
        earliest = max(0, len(times) - tail_budget)
        latest = len(times) - 2
        if earliest > latest:
            return None
        for _ in range(attempts):
            index = rng.randint(earliest, latest)
            start = times[index]
            if not _overlaps_holdout(start, times[-1], holdout, station_id):
                return FaultWindow(start=start, end=start + duration)
        return None

    for _ in range(attempts):
        index = rng.randint(0, len(times) - 2)
        start = times[index]
        end = start + duration
        if end > times[-1]:
            continue
        if not _overlaps_holdout(start, end, holdout, station_id):
            return FaultWindow(start=start, end=end)
    return None
