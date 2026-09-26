"""§14.3's "+ Extreme-Event Guard" row -- what the guard costs and what it buys.

    python scripts/bench_guard.py --scenarios benchmarks/scenarios --out benchmarks/results

§11.2: "**Both effects must be reported** -- a guard that preserves extremes by
going blind to faults is worthless, and the ablation table (§14.3) is where you
prove it doesn't." This runner is that proof, and it is built so the proof cannot
be quietly skipped: every guarded row is emitted beside its own ungated twin, for
both fusion variants.

**Why this is a separate runner from `bench_ablation.py`.** The ablation table is
the guard's baseline, and it has been measured and reproduced byte-for-byte
(ADR-0030). Adding guard configurations to that runner would change its
`config_hash` and put the baseline and the thing measured against it in the same
moving file. Here they stay separate: the ablation is frozen, and this runner's
ungated row is checked against the ablation's `full` row by a test, so a drift in
either is a failure rather than a silent inconsistency.

**Protocol, fixed in ADR-0031 before the first run.**

* Channels and guard are both fitted on `data/raw`, per station, by the same code
  the other benchmarks use.
* `lambda` is tuned on the pooled `val` suite to maximise EEPR subject to a recall
  floor expressed as retention of ungated recall, and applied unchanged to `test`.
* Both rows are scored at **one** operating point, chosen on the ungated `val`
  scores and held (ADR-0032). ADR-0031 decision 8 re-thresholded each row by
  analogy with ADR-0030 decision 4; the analogy was wrong, and the guard's first
  benchmark proved it -- re-optimising F1 after damping lowers the bar until
  everything the guard unflagged is flagged again, and `lambda` comes out at zero.

No number from this run belongs in a document except by generated copy (§14.6).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))
if str(_REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import bench_channels  # noqa: E402

from app.engine.fusion import FIXED_CHANNELS, LearnedFusion, fixed_weight_fusion  # noqa: E402
from app.engine.guard import MINIMUM_EXCURSION_HOURS, ExtremeEventGuard, damp  # noqa: E402
from app.eval.baselines import select_threshold  # noqa: E402
from app.eval.guard_tuning import (  # noqa: E402
    DEFAULT_RECALL_RETENTION,
    LAMBDA_GRID,
    tune_lambda,
)
from app.eval.harness import (  # noqa: E402
    BENCHMARK_SEED,
    evaluate,
    load_holdout,
    provenance,
    stations_in,
)
from app.eval.metrics import faulted_row_mask  # noqa: E402
from app.schemas.common import EvidenceChannel  # noqa: E402

logger = logging.getLogger(__name__)

#: The learned fusion's channels follow the registry, not the enum: Channel F is in
#: the contract's vocabulary but unenabled (ADR-0089).
ALL_CHANNELS: tuple[EvidenceChannel, ...] = bench_channels.ENABLED_CHANNELS
VARIANTS: tuple[str, ...] = ("fixed", "learned")


@dataclass(frozen=True)
class SuiteScores:
    """One suite's per-station channel scores, gates and the labels to judge them by."""

    scores: list[dict[EvidenceChannel, pl.Series]]
    gates: list[pl.Series]
    truths: list[pl.Series]
    labels: list[pl.DataFrame]
    times: list[pl.Series]


def _config_hash() -> str:
    payload = json.dumps(
        {
            "variants": list(VARIANTS),
            "seed": BENCHMARK_SEED,
            "lambda_grid": list(LAMBDA_GRID),
            "recall_retention": DEFAULT_RECALL_RETENTION,
            "minimum_excursion_hours": MINIMUM_EXCURSION_HOURS,
            "fit_source": bench_channels.FIT_SOURCE,
            "selection_suite": bench_channels.SELECTION_SUITE,
            "scoring_suite": bench_channels.SCORING_SUITE,
            "threshold_rule": "maximise F1 on the selection suite, per row set",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def fit_guards(raw_dir: Path, stations: list[str]) -> dict[str, ExtremeEventGuard]:
    """One guard per station, fitted on that station's clean record."""
    guards: dict[str, ExtremeEventGuard] = {}
    for station in stations:
        clean = bench_channels.features_for(raw_dir / f"{station}.parquet")
        guard = ExtremeEventGuard()
        guard.fit(clean)
        guards[station] = guard
        logger.info("fitted the guard on the clean record for %s", station)
    return guards


def score_suite(
    suite_dir: Path,
    stations: list[str],
    fitted: Any,
    guards: dict[str, ExtremeEventGuard],
) -> SuiteScores:
    """Channel scores and the guard's gate, from one pass over each station's features."""
    scores: list[dict[EvidenceChannel, pl.Series]] = []
    gates: list[pl.Series] = []
    truths: list[pl.Series] = []
    labels_per_station: list[pl.DataFrame] = []
    times_per_station: list[pl.Series] = []

    for station in stations:
        features = bench_channels.features_for(suite_dir / f"{station}.parquet")
        labels = pl.read_parquet(suite_dir / f"{station}.labels.parquet")
        times = features["time"]

        scores.append(
            {
                EvidenceChannel(spec.name): fitted[spec.name][station].score(features).score
                for spec in bench_channels.CHANNELS
            }
        )
        gates.append(guards[station].gate(features))
        truths.append(faulted_row_mask(times, labels))
        labels_per_station.append(labels)
        times_per_station.append(times)

    return SuiteScores(scores, gates, truths, labels_per_station, times_per_station)


def fuse(
    variant: str, val: SuiteScores, test: SuiteScores
) -> tuple[list[pl.Series], list[pl.Series]]:
    """The full five-channel fusion on `val` and `test`, in one variant."""
    if variant == "fixed":
        return (
            [fixed_weight_fusion(scores, channels=FIXED_CHANNELS) for scores in val.scores],
            [fixed_weight_fusion(scores, channels=FIXED_CHANNELS) for scores in test.scores],
        )

    pooled = {
        channel: pl.concat([scores[channel] for scores in val.scores]) for channel in ALL_CHANNELS
    }
    fusion = LearnedFusion(channels=ALL_CHANNELS)
    fusion.fit(pooled, pl.concat(val.truths))
    return (
        [fusion.score(scores) for scores in val.scores],
        [fusion.score(scores) for scores in test.scores],
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The section 14.3 extreme-event guard row.")
    parser.add_argument("--scenarios", default="benchmarks/scenarios")
    parser.add_argument("--raw", default="data/raw")
    parser.add_argument("--out", default="benchmarks/results")
    parser.add_argument("--data-manifest", default="data/MANIFEST.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)

    scenarios = Path(args.scenarios)
    raw_dir = Path(args.raw)
    selection_dir = scenarios / bench_channels.SELECTION_SUITE
    scoring_dir = scenarios / bench_channels.SCORING_SUITE
    if not selection_dir.exists() or not scoring_dir.exists():
        print(f"bench-guard: no suites in {scenarios} - run 'make faultlab' first")
        return 1
    if not raw_dir.exists():
        print(f"bench-guard: no clean record in {raw_dir} - run 'make data' first")
        return 1
    stations = stations_in(scoring_dir)
    if not stations:
        print(f"bench-guard: no stations in {scoring_dir}")
        return 1

    holdout = load_holdout(scoring_dir)
    selection_holdout = load_holdout(selection_dir)
    logger.info("fitting every channel and the guard on the clean record in %s", raw_dir)
    fitted = bench_channels.fit_channels(raw_dir, stations)
    guards = fit_guards(raw_dir, stations)
    logger.info("scoring %s and %s", selection_dir, scoring_dir)
    val = score_suite(selection_dir, stations, fitted, guards)
    test = score_suite(scoring_dir, stations, fitted, guards)
    pooled_val_truth = pl.concat(val.truths)

    results: dict[str, dict[str, Any]] = {}
    chosen: dict[str, Any] = {}
    for variant in VARIANTS:
        val_fused, test_fused = fuse(variant, val, test)

        # One operating point for both rows (ADR-0032). The guard is a correction
        # applied *at* an operating point, not a different detector, so re-choosing
        # the threshold after damping would let the detector undo the guard.
        ungated_threshold = select_threshold(pl.concat(val_fused), pooled_val_truth)
        choice = tune_lambda(
            val_fused,
            val.gates,
            val.truths,
            val.times,
            [selection_holdout.get(station, []) for station in stations],
        )
        assert choice.threshold == ungated_threshold, (
            "the guarded row must be scored at the ungated operating point (ADR-0032)"
        )
        logger.info(
            "%s: lambda %.2f chosen on val at the held operating point %.6g "
            "(EEPR %.4f -> %.4f, recall %.4f -> %.4f, refused %d)",
            variant,
            choice.lam,
            choice.threshold,
            choice.ungated_preservation_rate or 0.0,
            choice.preservation_rate or 0.0,
            choice.ungated_recall or 0.0,
            choice.recall or 0.0,
            len(choice.refused),
        )
        damped_test = [
            damp(scores, gates, lam=choice.lam)
            for scores, gates in zip(test_fused, test.gates, strict=True)
        ]

        results[variant] = {
            "ungated": evaluate(
                test_fused,
                test.truths,
                test.labels,
                test.times,
                holdout,
                stations,
                ungated_threshold,
            ),
            "guarded": evaluate(
                damped_test,
                test.truths,
                test.labels,
                test.times,
                holdout,
                stations,
                ungated_threshold,
            ),
        }
        chosen[variant] = asdict(choice)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="guard",
            roadmap_section="11.2",
            repo_root=_REPO_ROOT,
            data_manifest=Path(args.data_manifest),
            scoring_dir=scoring_dir,
            stations=stations,
            config_hash=_config_hash(),
            generated_at=finished_at,
            suites={
                "fit_source": bench_channels.FIT_SOURCE,
                "selection_suite": bench_channels.SELECTION_SUITE,
                "scoring_suite": bench_channels.SCORING_SUITE,
            },
        ),
        "protocol": {
            "lambda_grid": list(LAMBDA_GRID),
            "recall_retention": DEFAULT_RECALL_RETENTION,
            "minimum_excursion_hours": MINIMUM_EXCURSION_HOURS,
            "tuning_objective": (
                "maximise pooled EEPR on val subject to retaining the stated fraction "
                "of ungated recall; ties go to the smaller lambda"
            ),
            "both_effects_reported": True,
        },
        "results": results,
        "lambda": chosen,
    }
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-guard.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
