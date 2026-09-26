"""§11.1's calibration row -- what the word "probability" costs to earn.

    python scripts/bench_calibration.py --scenarios benchmarks/scenarios --raw data/raw

§11.1: "isotonic regression on val. Only after calibration may you use the word
**probability** in the UI. Before that, it is an *anomaly score*." The protocol is
**ADR-0034**, fixed before the first calibration number existed.

**Three rows per variant, and the middle one is what ships.**

* `uncalibrated` -- the raw fused score scored *as if* it were a probability. This is
  the misuse §11.1 forbids in the UI, computed here only so the improvement has a
  baseline, and labelled as such in the results file.
* `crossfit` -- the shipping calibrator. `val` is cut into contiguous time blocks, the
  fusion is refitted without each block in turn, and the calibrator is fitted on the
  pooled out-of-fold scores. The learned fusion is itself fitted on `val`, so anything
  else would calibrate on in-sample scores and ship over-confident probabilities.
* `in_sample` -- the naive calibrator, fitted on scores from the fusion that already
  saw those labels. Reported **only** so the optimism the cross-fitting removes is
  measured rather than assumed (ADR-0034 decision 3).

The fixed-weight variant is fitted on nothing, so its out-of-fold and in-sample scores
are identical by construction and its optimism must come out at zero. That is not a
redundancy -- it is the control that shows any optimism measured on the learned variant
comes from the fusion's fit and not from the folding.

No number from this run belongs in a document except by generated copy (§14.6).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))
if str(_REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import bench_channels  # noqa: E402
import bench_guard  # noqa: E402

from app.engine.calibration import (  # noqa: E402
    BAND_EDGES,
    DEFAULT_BINS,
    IsotonicCalibrator,
    band_occupancy,
    calibration_report,
    time_blocks,
)
from app.engine.fusion import FIXED_CHANNELS, LearnedFusion, fixed_weight_fusion  # noqa: E402
from app.eval.harness import BENCHMARK_SEED, provenance, stations_in  # noqa: E402
from app.schemas.common import EvidenceChannel  # noqa: E402

logger = logging.getLogger(__name__)

#: The learned fusion's channels follow the registry, not the enum: Channel F is in
#: the contract's vocabulary but unenabled (ADR-0089).
ALL_CHANNELS: tuple[EvidenceChannel, ...] = bench_channels.ENABLED_CHANNELS
VARIANTS: tuple[str, ...] = ("fixed", "learned")

#: Contiguous cross-fitting folds over `val`. Five keeps each held-out block long
#: enough to contain whole fault windows while leaving four fifths of the record to
#: refit five coefficients on.
#: <!-- threshold: cross-fitting resolution, an input, not a measurement -->
FOLDS = 5


def _config_hash() -> str:
    payload = json.dumps(
        {
            "variants": list(VARIANTS),
            "seed": BENCHMARK_SEED,
            "folds": FOLDS,
            "bins": DEFAULT_BINS,
            "band_edges": list(BAND_EDGES),
            "fit_source": bench_channels.FIT_SOURCE,
            "selection_suite": bench_channels.SELECTION_SUITE,
            "scoring_suite": bench_channels.SCORING_SUITE,
            "calibrator": "isotonic, increasing, clipped to [0, 1]",
            "crossfit_rule": "contiguous time blocks over val; fusion refitted per fold",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _pool(suite: bench_guard.SuiteScores) -> dict[EvidenceChannel, pl.Series]:
    return {
        channel: pl.concat([scores[channel] for scores in suite.scores]) for channel in ALL_CHANNELS
    }


def _score_all(variant: str, pooled: dict[EvidenceChannel, pl.Series], fusion: Any) -> pl.Series:
    if variant == "fixed":
        return fixed_weight_fusion(pooled, channels=FIXED_CHANNELS)
    scored: pl.Series = fusion.score(pooled)
    return scored


def fit_shipping_fusion(
    variant: str, pooled_val: dict[EvidenceChannel, pl.Series], truth: pl.Series
) -> Any:
    """The fusion as it ships: fitted on the whole of `val` (ADR-0030)."""
    if variant == "fixed":
        return None
    fusion = LearnedFusion(channels=ALL_CHANNELS)
    fusion.fit(pooled_val, truth)
    return fusion


def out_of_fold_scores(
    variant: str,
    pooled_val: dict[EvidenceChannel, pl.Series],
    truth: pl.Series,
    blocks: npt.NDArray[np.int64],
) -> pl.Series:
    """`val` scores from a fusion that never saw the row it is scoring.

    For the fixed weights this is identical to the in-sample scores, because nothing
    is fitted -- which is exactly why that variant is the control.
    """
    if variant == "fixed":
        return fixed_weight_fusion(pooled_val, channels=FIXED_CHANNELS)

    rows = len(truth)
    collected = np.full(rows, np.nan, dtype=np.float64)
    for fold in range(FOLDS):
        held = blocks == fold
        train_mask = pl.Series("m", (~held).tolist(), dtype=pl.Boolean)
        held_mask = pl.Series("m", held.tolist(), dtype=pl.Boolean)

        fusion = LearnedFusion(channels=ALL_CHANNELS)
        fusion.fit(
            {channel: pooled_val[channel].filter(train_mask) for channel in ALL_CHANNELS},
            truth.filter(train_mask),
        )
        scored = fusion.score(
            {channel: pooled_val[channel].filter(held_mask) for channel in ALL_CHANNELS}
        )
        collected[held] = np.asarray(
            [np.nan if value is None else float(value) for value in scored.to_list()],
            dtype=np.float64,
        )
        logger.info("%s: fold %d of %d refitted and scored", variant, fold + 1, FOLDS)

    return pl.Series(
        "out_of_fold",
        [None if np.isnan(value) else float(value) for value in collected],
        dtype=pl.Float64,
    )


def _row(probabilities: pl.Series, truth: pl.Series) -> dict[str, Any]:
    return {
        "calibration": asdict(calibration_report(probabilities, truth)),
        "bands": band_occupancy(probabilities, truth),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The section 11.1 calibration row.")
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
        print(f"bench-calibration: no suites in {scenarios} - run 'make faultlab' first")
        return 1
    if not raw_dir.exists():
        print(f"bench-calibration: no clean record in {raw_dir} - run 'make data' first")
        return 1
    stations = stations_in(scoring_dir)
    if not stations:
        print(f"bench-calibration: no stations in {scoring_dir}")
        return 1

    logger.info("fitting every channel and the guard on the clean record in %s", raw_dir)
    fitted = bench_channels.fit_channels(raw_dir, stations)
    guards = bench_guard.fit_guards(raw_dir, stations)

    logger.info("scoring %s and %s", selection_dir, scoring_dir)
    val = bench_guard.score_suite(selection_dir, stations, fitted, guards)
    test = bench_guard.score_suite(scoring_dir, stations, fitted, guards)

    pooled_val = _pool(val)
    pooled_test = _pool(test)
    val_truth = pl.concat(val.truths)
    test_truth = pl.concat(test.truths)
    blocks = np.concatenate([time_blocks(times, FOLDS) for times in val.times])

    results: dict[str, Any] = {}
    for variant in VARIANTS:
        shipping = fit_shipping_fusion(variant, pooled_val, val_truth)
        test_scores = _score_all(variant, pooled_test, shipping)
        in_sample_val = _score_all(variant, pooled_val, shipping)
        crossfit_val = out_of_fold_scores(variant, pooled_val, val_truth, blocks)

        crossfit = IsotonicCalibrator()
        crossfit.fit(crossfit_val, val_truth)
        naive = IsotonicCalibrator()
        naive.fit(in_sample_val, val_truth)

        rows: dict[str, Any] = {
            "uncalibrated": _row(test_scores, test_truth),
            "crossfit": _row(crossfit.transform(test_scores), test_truth),
            "in_sample": _row(naive.transform(test_scores), test_truth),
        }
        shipped = rows["crossfit"]["calibration"]
        optimistic = rows["in_sample"]["calibration"]
        rows["optimism"] = {
            "brier_in_sample_minus_crossfit": optimistic["brier"] - shipped["brier"],
            "ece_in_sample_minus_crossfit": (
                optimistic["expected_calibration_error"] - shipped["expected_calibration_error"]
            ),
            "note": (
                "positive means the naive calibrator is worse on test and the cross-fitting "
                "removed real optimism; zero is expected for the fixed variant, which fits "
                "nothing and is therefore the control"
            ),
        }
        results[variant] = rows
        logger.info("%s: calibrated on val, scored on test", variant)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="calibration",
            roadmap_section="11.1",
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
            "calibrator": "isotonic regression on val, increasing, clipped to [0, 1]",
            "crossfit": f"{FOLDS} contiguous time blocks over val; the fusion is refitted per fold",
            "why_crossfit": (
                "the learned fusion is itself fitted on val, so calibrating on its in-sample "
                "scores would ship over-confident probabilities"
            ),
            "uncalibrated_row_is_a_misuse": (
                "the raw fused score is scored as if it were a probability, purely to give the "
                "improvement a baseline; section 11.1 forbids calling it one in the UI"
            ),
            "bands": list(BAND_EDGES),
            "bins": DEFAULT_BINS,
            "ranking_note": (
                "isotonic never inverts a pair but does merge many, so a ranking metric computed "
                "on calibrated values differs from the same metric on the raw score; the detection "
                "tables score the raw score and are unaffected (ADR-0034 decision 6)"
            ),
        },
        "results": results,
    }
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-calibration.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
