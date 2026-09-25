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
import sys
from pathlib import Path
from typing import Any

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.eval.baselines import BASELINE_LADDER, Rung, select_threshold  # noqa: E402
from app.eval.harness import (  # noqa: E402
    BENCHMARK_SEED,
    evaluate,
    load_holdout,
    on_regular_hourly_grid,
    provenance,
    stations_in,
)
from app.eval.metrics import faulted_row_mask  # noqa: E402

logger = logging.getLogger(__name__)

#: Thresholds are chosen here and applied there. Never the other way round.
SELECTION_SUITE = "val"
SCORING_SUITE = "test"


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


def _score_suite(
    suite_dir: Path, stations: list[str], rung: Rung
) -> tuple[list[pl.Series], list[pl.Series], list[pl.DataFrame], list[pl.Series]]:
    """Score one suite with one rung, returning the per-station pieces."""
    scores: list[pl.Series] = []
    truths: list[pl.Series] = []
    labels_per_station: list[pl.DataFrame] = []
    times_per_station: list[pl.Series] = []

    for station in stations:
        # STATE item 10: the same complete hourly grid bench_channels scores.
        observations = on_regular_hourly_grid(pl.read_parquet(suite_dir / f"{station}.parquet"))
        labels = pl.read_parquet(suite_dir / f"{station}.labels.parquet")
        scores.append(rung.score(observations, BENCHMARK_SEED))
        truths.append(faulted_row_mask(observations["time"], labels))
        labels_per_station.append(labels)
        times_per_station.append(observations["time"])

    return scores, truths, labels_per_station, times_per_station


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

    stations = stations_in(scoring_dir)
    if not stations:
        print(f"bench-baselines: no stations in {scoring_dir}")
        return 1

    holdout = load_holdout(scoring_dir)

    rows: dict[str, Any] = {}
    for rung in BASELINE_LADDER:
        logger.info("%s: selecting the operating point on %s", rung.name, SELECTION_SUITE)
        val_scores, val_truths, _, _ = _score_suite(selection_dir, stations, rung)
        threshold = select_threshold(pl.concat(val_scores), pl.concat(val_truths))

        logger.info("%s: scoring %s at threshold %.6g", rung.name, SCORING_SUITE, threshold)
        scores, truths, labels, times = _score_suite(scoring_dir, stations, rung)
        rows[rung.name] = {
            "label": rung.label,
            **evaluate(scores, truths, labels, times, holdout, stations, threshold),
        }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="baseline-ladder",
            roadmap_section="14.3",
            repo_root=_REPO_ROOT,
            data_manifest=Path(args.data_manifest),
            scoring_dir=scoring_dir,
            stations=stations,
            config_hash=_config_hash(),
            generated_at=finished_at,
            suites={"selection_suite": SELECTION_SUITE, "scoring_suite": SCORING_SUITE},
        ),
        "results": rows,
    }

    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-baselines.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
