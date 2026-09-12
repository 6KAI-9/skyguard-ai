"""Shared plumbing for the §14.6 benchmark runners.

Two runners now write results files -- the §14.3 baseline ladder and the §10.5
evidence channels -- and a third arrives at P5 for the ablation table. They must
agree on every part of the measurement that is not the thing being measured: the
same provenance block, the same "an unscored row is not a flag" rule, the same
pooling, the same metric calls in the same order. If they drift, the tables stop
being comparable and §14.3's whole purpose -- prove the hybrid beats the
baselines -- quietly evaporates.

So the plumbing lives here once, and it lives under `backend/app/eval/` rather
than in `scripts/` for two concrete reasons: `[tool.mypy] files` covers this
package, and the coverage floors apply to it. A runner's plumbing is exactly
where a silent mistake is most expensive and least visible.

**What is deliberately *not* here.** The choice of what to score, how to fit it,
and which suite plays which role stays in each runner. Those are the decisions
that differ between a stateless rung and a fitted channel, and hiding them in a
shared helper would make two different protocols look like one.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import platform
import subprocess
from dataclasses import asdict
from pathlib import Path
from typing import Any

import polars as pl

from app.eval.metrics import (
    average_precision,
    false_alarm_rate_per_station_day,
    pointwise_metrics,
    pool_event_metrics,
    pool_extreme_preservation,
)

__all__ = [
    "BENCHMARK_SEED",
    "evaluate",
    "flag_at",
    "git_sha",
    "hardware",
    "load_holdout",
    "on_regular_hourly_grid",
    "provenance",
    "seal_digest",
    "sha256_of",
    "stations_in",
]

#: The seed every stochastic component is given. Fixed so a table is
#: reproducible (PROP-05): a benchmark whose numbers move between runs compares
#: to nothing. Shared across runners so two tables measured on the same suites
#: are measured under the same randomness.
BENCHMARK_SEED = 20260903


def git_sha(repo_root: Path) -> str:
    """The commit the numbers were produced at, or `"unknown"`.

    Recorded as unknown rather than omitted: a results file that silently lacks
    its provenance is worse than one that says it lacks it.
    """
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=repo_root,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "unknown"


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def hardware() -> str:
    """§14.5: no throughput or latency number is meaningful without this line."""
    return f"{platform.processor() or platform.machine()} | {platform.platform()}"


def load_holdout(suite_dir: Path) -> dict[str, list[tuple[dt.datetime, dt.datetime]]]:
    """The real-extreme windows EEPR is measured over, per station."""
    payload = json.loads((suite_dir / "HOLDOUT.json").read_text(encoding="utf-8"))
    windows: dict[str, list[tuple[dt.datetime, dt.datetime]]] = {}
    for entry in payload:
        windows.setdefault(entry["station_id"], []).append(
            (dt.datetime.fromisoformat(entry["start"]), dt.datetime.fromisoformat(entry["end"]))
        )
    return windows


def seal_digest(suite_dir: Path) -> str:
    """The sealed suite's digest, recorded so a later re-seal is detectable."""
    seal: dict[str, Any] = json.loads((suite_dir / "SEAL.json").read_text(encoding="utf-8"))
    return str(seal["digest"])


def stations_in(suite_dir: Path) -> list[str]:
    return sorted(
        path.stem
        for path in suite_dir.glob("AWS-*.parquet")
        if not path.name.endswith(".labels.parquet")
    )


def on_regular_hourly_grid(observations: pl.DataFrame) -> pl.DataFrame:
    """Reindex one station onto the complete hourly grid it spans.

    An hour the station never reported becomes a row whose `time` and
    `station_id` are filled and whose measurements are **null** -- which is the
    truthful encoding: the station existed that hour and said nothing.

    This is needed because `build_features` deliberately *raises* on a gapped
    grid rather than papering over one (`features/temporal.py`), and it is right
    to: every lag, rolling window and pressure tendency is defined by position,
    so a silently missing hour would make `lag_1h` mean two hours for the rows
    after it and nothing would fail. Regularising is therefore the **caller's**
    job, done once, explicitly, here.

    It is not hypothetical. One of the nine vendored stations is short of a
    complete four-year record by a few dozen hours, and the FaultLab suites
    inherit the same gap -- the baseline ladder never noticed because its rungs
    call `add_rolling` directly and never go through `build_features`. The first
    thing that did go through it failed immediately, which is the check working.

    Rows are only ever *added*. A frame already on a complete grid comes back
    unchanged, so applying this is safe everywhere and load-bearing in one place.
    """
    if observations.height == 0:
        return observations

    times = observations["time"]
    first, last = times.min(), times.max()
    # `min`/`max` are typed across every dtype polars allows; this column is a
    # UTC datetime, so anything else means the frame is not a station record and
    # there is no grid to build.
    if not isinstance(first, dt.datetime) or not isinstance(last, dt.datetime):
        return observations

    grid = pl.datetime_range(first, last, interval="1h", time_zone="UTC", eager=True).alias("time")
    if grid.len() == observations.height:
        return observations

    completed = pl.DataFrame({"time": grid}).join(observations, on="time", how="left")
    return completed.select(observations.columns).with_columns(
        pl.col("station_id").fill_null(observations["station_id"][0])
    )


def flag_at(scores: pl.Series, threshold: float) -> pl.Series:
    """Flag at the operating point. An unscored row is not a flag.

    A `None` score means the detector said nothing about that row, and silence
    is not an alarm. It is also not a clean bill of health -- that asymmetry is
    why `average_precision` drops those rows entirely rather than ranking them.
    """
    return (
        pl.DataFrame({"score": scores.cast(pl.Float64).rename("score")})
        .select(
            pl.when(pl.col("score").is_null())
            .then(pl.lit(value=False))
            .otherwise(pl.col("score") >= threshold)
            .alias("flagged")
        )["flagged"]
        .cast(pl.Boolean)
    )


def evaluate(
    scores: list[pl.Series],
    truths: list[pl.Series],
    labels: list[pl.DataFrame],
    times: list[pl.Series],
    holdout: dict[str, list[tuple[dt.datetime, dt.datetime]]],
    stations: list[str],
    threshold: float,
) -> dict[str, Any]:
    """Every §14.2 metric for one detector at one operating point.

    Metrics pool across stations by event and by row, never by averaging station
    rates (ADR-0018 §3): a station with three events and one with three hundred
    are not two equal votes.
    """
    flags = [flag_at(series, threshold) for series in scores]

    pooled_scores = pl.concat(scores)
    pooled_truth = pl.concat(truths)
    pooled_flags = pl.concat(flags)

    pointwise = pointwise_metrics(pooled_flags, pooled_truth)
    events = pool_event_metrics(list(zip(times, flags, labels, strict=True)))
    extremes = pool_extreme_preservation(
        [
            (station_times, station_flags, holdout.get(station, []))
            for station, station_times, station_flags in zip(stations, times, flags, strict=True)
        ]
    )

    return {
        "threshold": threshold,
        "pointwise": asdict(pointwise),
        "average_precision": average_precision(pooled_scores, pooled_truth),
        "false_alarm_rate_per_station_day": false_alarm_rate_per_station_day(
            pooled_flags, pooled_truth
        ),
        "event": {
            "events": events.events,
            "detected": events.detected,
            "detection_rate": events.detection_rate,
            "median_detection_delay_samples": events.median_detection_delay_samples,
            "by_severity_band": {
                band: asdict(group) for band, group in sorted(events.by_severity_band.items())
            },
            "by_fault_type": {
                fault: asdict(group) for fault, group in sorted(events.by_fault_type.items())
            },
        },
        "extreme_preservation": asdict(extremes),
    }


def provenance(
    *,
    kind: str,
    roadmap_section: str,
    repo_root: Path,
    data_manifest: Path,
    scoring_dir: Path,
    stations: list[str],
    config_hash: str,
    generated_at: dt.datetime,
    suites: dict[str, str],
    suite_digest: str | None = None,
) -> dict[str, Any]:
    """The §14.6 header every results file carries.

    Every number anywhere downstream -- README, deck, `docs/BENCHMARKS.md` --
    originates in a file with this block on it and nowhere else. `suites` names
    which suite played which role, because that differs between runners: the
    ladder selects and scores, a channel runner also fits.

    `suite_digest` overrides the sealed-suite digest for a runner that scores
    something other than a sealed scenario suite. §14.4's real-label evaluation is
    the case: it scores the *real* record against NOAA's flags and touches `test`
    at no point, so recording `test`'s seal would be a provenance claim about a
    suite the run never read. The default is unchanged, so every existing runner
    keeps the block it already writes byte-for-byte.
    """
    return {
        "kind": kind,
        "roadmap_section": roadmap_section,
        "generated_at": generated_at.isoformat(),
        "git_sha": git_sha(repo_root),
        "seed": BENCHMARK_SEED,
        "config_hash": config_hash,
        "dataset_manifest_sha256": sha256_of(data_manifest),
        "scenario_suite_digest": suite_digest or seal_digest(scoring_dir),
        **suites,
        "stations": stations,
        "hardware": hardware(),
        "python": platform.python_version(),
    }
