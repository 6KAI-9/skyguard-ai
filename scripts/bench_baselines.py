"""Run §14.3's baseline ladder and write the results JSON §14.6 requires.

    python scripts/bench_baselines.py --scenarios benchmarks/scenarios --out benchmarks/results

The ladder is the first five rows of §14.3's table: fixed threshold, z-score,
IQR fence, rolling MAD, Isolation Forest. Every one is scored by
`app.eval.metrics`, so no rung can be advantaged by how it was measured.

**The one rule this script exists to enforce.** Each rung's operating point is
chosen on `val` and then merely *applied* to `test`. §9.3: "if you look at [the
sealed suite] during development and tune against it, your numbers are a lie and
a judge who asks 'how did you pick your threshold?' will find it." A rule
executed by code survives a deadline; a rule written in a document does not.

**Provenance (§14.6).** The output records the git SHA, the seed, a config hash
over the ladder's own definition, the dataset manifest hash, the sealed suite
digest and a hardware string. Every number anywhere downstream — README, deck,
`docs/BENCHMARKS.md` — originates here and nowhere else.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import platform
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.eval.baselines import BASELINE_LADDER, Rung, select_threshold  # noqa: E402
from app.eval.metrics import (  # noqa: E402
    average_precision,
    false_alarm_rate_per_station_day,
    faulted_row_mask,
    pointwise_metrics,
    pool_event_metrics,
    pool_extreme_preservation,
)

logger = logging.getLogger(__name__)

#: The seed every stochastic rung is given. Fixed so the table is reproducible
#: (PROP-05): a benchmark whose numbers move between runs compares to nothing.
BENCHMARK_SEED = 20260903

#: Thresholds are chosen here and applied there. Never the other way round.
SELECTION_SUITE = "val"
SCORING_SUITE = "test"


def _git_sha() -> str:
    try:
        return subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
            cwd=_REPO_ROOT,
        ).stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        # Recorded as unknown rather than omitted: a results file that silently
        # lacks its provenance is worse than one that says it lacks it.
        return "unknown"


def _sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _config_hash() -> str:
    """A digest over the ladder's own definition.

    Changing which rungs run, or their order, changes the table. The hash makes
    that visible in the results file rather than only in a diff.
    """
    payload = json.dumps(
        {
            "rungs": [rung.name for rung in BASELINE_LADDER],
            "seed": BENCHMARK_SEED,
            "selection_suite": SELECTION_SUITE,
            "scoring_suite": SCORING_SUITE,
            "threshold_rule": "maximise F1 on the selection suite",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _hardware() -> str:
    """Section 14.5: no number is meaningful without the hardware line."""
    return f"{platform.processor() or platform.machine()} | {platform.platform()}"


def _load_holdout(suite_dir: Path) -> dict[str, list[tuple[dt.datetime, dt.datetime]]]:
    payload = json.loads((suite_dir / "HOLDOUT.json").read_text(encoding="utf-8"))
    windows: dict[str, list[tuple[dt.datetime, dt.datetime]]] = {}
    for entry in payload:
        windows.setdefault(entry["station_id"], []).append(
            (dt.datetime.fromisoformat(entry["start"]), dt.datetime.fromisoformat(entry["end"]))
        )
    return windows


def _stations(suite_dir: Path) -> list[str]:
    return sorted(
        path.stem
        for path in suite_dir.glob("AWS-*.parquet")
        if not path.name.endswith(".labels.parquet")
    )


def _flag(scores: pl.Series, threshold: float) -> pl.Series:
    """Flag at the operating point. An unscored row is not a flag.

    A `None` score means the detector said nothing about that row, and silence
    is not an alarm. It is also not a clean bill of health — that asymmetry is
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


def _score_suite(
    suite_dir: Path, stations: list[str], rung: Rung
) -> tuple[list[pl.Series], list[pl.Series], list[pl.DataFrame], list[pl.Series]]:
    """Score one suite with one rung, returning the per-station pieces."""
    scores: list[pl.Series] = []
    truths: list[pl.Series] = []
    labels_per_station: list[pl.DataFrame] = []
    times_per_station: list[pl.Series] = []

    for station in stations:
        observations = pl.read_parquet(suite_dir / f"{station}.parquet")
        labels = pl.read_parquet(suite_dir / f"{station}.labels.parquet")
        scores.append(rung.score(observations, BENCHMARK_SEED))
        truths.append(faulted_row_mask(observations["time"], labels))
        labels_per_station.append(labels)
        times_per_station.append(observations["time"])

    return scores, truths, labels_per_station, times_per_station


def _evaluate(
    scores: list[pl.Series],
    truths: list[pl.Series],
    labels: list[pl.DataFrame],
    times: list[pl.Series],
    holdout: dict[str, list[tuple[dt.datetime, dt.datetime]]],
    stations: list[str],
    threshold: float,
) -> dict[str, Any]:
    flags = [_flag(series, threshold) for series in scores]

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


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the section 14.3 baseline ladder.")
    parser.add_argument("--scenarios", default="benchmarks/scenarios")
    parser.add_argument("--out", default="benchmarks/results")
    parser.add_argument("--data-manifest", default="data/MANIFEST.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)

    scenarios = Path(args.scenarios)
    selection_dir = scenarios / SELECTION_SUITE
    scoring_dir = scenarios / SCORING_SUITE
    if not selection_dir.exists() or not scoring_dir.exists():
        print(f"bench-baselines: no suites in {scenarios} - run 'make faultlab' first")
        return 1

    stations = _stations(scoring_dir)
    if not stations:
        print(f"bench-baselines: no stations in {scoring_dir}")
        return 1

    holdout = _load_holdout(scoring_dir)
    seal = json.loads((scoring_dir / "SEAL.json").read_text(encoding="utf-8"))

    rows: dict[str, Any] = {}
    for rung in BASELINE_LADDER:
        logger.info("%s: selecting the operating point on %s", rung.name, SELECTION_SUITE)
        val_scores, val_truths, _, _ = _score_suite(selection_dir, stations, rung)
        threshold = select_threshold(pl.concat(val_scores), pl.concat(val_truths))

        logger.info("%s: scoring %s at threshold %.6g", rung.name, SCORING_SUITE, threshold)
        scores, truths, labels, times = _score_suite(scoring_dir, stations, rung)
        rows[rung.name] = {
            "label": rung.label,
            **_evaluate(scores, truths, labels, times, holdout, stations, threshold),
        }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        "kind": "baseline-ladder",
        "roadmap_section": "14.3",
        "generated_at": finished_at.isoformat(),
        "git_sha": _git_sha(),
        "seed": BENCHMARK_SEED,
        "config_hash": _config_hash(),
        "dataset_manifest_sha256": _sha256_of(Path(args.data_manifest)),
        "scenario_suite_digest": seal["digest"],
        "selection_suite": SELECTION_SUITE,
        "scoring_suite": SCORING_SUITE,
        "stations": stations,
        "hardware": _hardware(),
        "python": platform.python_version(),
        "results": rows,
    }

    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-baselines.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
