"""§14.1's station holdout -- does it work on a station whose labels it never saw?

    python scripts/bench_holdout.py --scenarios benchmarks/scenarios --raw data/raw

§14.1 asks for a second split beside the chronological one, "to measure generalisation
to an unseen station". The protocol is **ADR-0038**, fixed before the first number.

**What is held out, and what deliberately is not.** The five channels are fitted per
station on that station's own clean record with **no labels at all**, so nothing about
one station reaches another's channels and no FaultLab label reaches any of them. That
is not leakage, it is what a per-station unsupervised detector does, and holding it out
would measure a system nobody proposes to ship.

What *has* seen every station is the **supervised and tuned layer**: the learned
fusion's coefficients, the operating point, and the guard's `lambda`, all fitted or
tuned on pooled `val` labels. So those are re-derived from the training stations only
and applied unchanged to the held-out one.

**Leave-one-station-out, not §14.1's literal 7/2** (ADR-0038 decision 2). The network
has nine stations, not fifteen, and a single seven/two split makes the answer depend on
which two were picked -- of thirty-six possible pairs. Every station is the unseen one
exactly once instead. It is affordable precisely because the channels are per-station
and unsupervised: they are fitted **once** and reused by every fold, and only the
logistic regression, the threshold and `lambda` are re-derived.

**The reported quantity is the delta**, not the held-out number alone: each station
scored by a layer that never saw it, against the same station under the shipping
all-station fit. Stations differ, and that comparison is what separates "cost of being
unseen" from "this station is harder".

No number from this run belongs in a document except by generated copy (§14.6).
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
if str(_REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import bench_channels  # noqa: E402
import bench_guard  # noqa: E402

from app.engine.fusion import FIXED_CHANNELS, LearnedFusion, fixed_weight_fusion  # noqa: E402
from app.engine.guard import damp  # noqa: E402
from app.eval.baselines import select_threshold  # noqa: E402
from app.eval.guard_tuning import DEFAULT_RECALL_RETENTION, LAMBDA_GRID, tune_lambda  # noqa: E402
from app.eval.harness import (  # noqa: E402
    BENCHMARK_SEED,
    evaluate,
    load_holdout,
    provenance,
    stations_in,
)
from app.schemas.common import EvidenceChannel  # noqa: E402

logger = logging.getLogger(__name__)

#: The learned fusion's channels follow the registry, not the enum: Channel F is in
#: the contract's vocabulary but unenabled (ADR-0089).
ALL_CHANNELS: tuple[EvidenceChannel, ...] = bench_channels.ENABLED_CHANNELS
VARIANTS: tuple[str, ...] = ("fixed", "learned")


def _config_hash() -> str:
    payload = json.dumps(
        {
            "variants": list(VARIANTS),
            "seed": BENCHMARK_SEED,
            "lambda_grid": list(LAMBDA_GRID),
            "recall_retention": DEFAULT_RECALL_RETENTION,
            "fit_source": bench_channels.FIT_SOURCE,
            "selection_suite": bench_channels.SELECTION_SUITE,
            "scoring_suite": bench_channels.SCORING_SUITE,
            "split": "leave-one-station-out over the supervised and tuned layer",
            "held_out": "fusion coefficients, operating point, lambda",
            "not_held_out": "per-station unsupervised channel fits (no labels)",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _subset(values: list[Any], keep: list[int]) -> list[Any]:
    return [values[index] for index in keep]


def _fit_supervised(
    variant: str,
    val: bench_guard.SuiteScores,
    keep: list[int],
    stations: list[str],
    selection_holdout: dict[str, list[tuple[dt.datetime, dt.datetime]]],
) -> tuple[Any, float, float]:
    """The supervised layer, derived from `keep` stations only.

    Returns the scorer, the operating point and `lambda`. The fixed weights have no
    coefficients to fit, but their threshold is still chosen on the training
    stations -- one tuned scalar rather than five coefficients plus two.
    """
    scores = _subset(val.scores, keep)
    truths = _subset(val.truths, keep)
    gates = _subset(val.gates, keep)
    times = _subset(val.times, keep)
    windows = [selection_holdout.get(stations[index], []) for index in keep]

    scorer: Any
    if variant == "fixed":
        scorer = lambda row: fixed_weight_fusion(row, channels=FIXED_CHANNELS)  # noqa: E731
    else:
        pooled = {
            channel: pl.concat([entry[channel] for entry in scores]) for channel in ALL_CHANNELS
        }
        fusion = LearnedFusion(channels=ALL_CHANNELS)
        fusion.fit(pooled, pl.concat(truths))
        scorer = fusion.score

    fused = [scorer(entry) for entry in scores]
    threshold = select_threshold(pl.concat(fused), pl.concat(truths))
    choice = tune_lambda(fused, gates, truths, times, windows)
    return scorer, threshold, choice.lam


def _score_station(
    scorer: Any,
    threshold: float,
    lam: float,
    test: bench_guard.SuiteScores,
    index: int,
    station: str,
    holdout: dict[str, list[tuple[dt.datetime, dt.datetime]]],
) -> dict[str, Any]:
    """One station's row on the sealed suite, guarded at the supplied `lambda`."""
    guarded = damp(scorer(test.scores[index]), test.gates[index], lam=lam)
    return evaluate(
        [guarded],
        [test.truths[index]],
        [test.labels[index]],
        [test.times[index]],
        holdout,
        [station],
        threshold,
    )


def _delta(unseen: dict[str, Any], shipping: dict[str, Any]) -> dict[str, Any]:
    """`unseen - shipping` on the headline metrics, so the cost is explicit."""
    out: dict[str, Any] = {}
    left, right = unseen.get("pointwise", {}), shipping.get("pointwise", {})
    for metric in ("precision", "recall", "f1"):
        if left.get(metric) is not None and right.get(metric) is not None:
            out[metric] = left[metric] - right[metric]
    for metric in ("average_precision", "false_alarm_rate_per_station_day"):
        if unseen.get(metric) is not None and shipping.get(metric) is not None:
            out[metric] = unseen[metric] - shipping[metric]
    return out


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The section 14.1 station-holdout split.")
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
        print(f"bench-holdout: no suites in {scenarios} - run 'make faultlab' first")
        return 1
    if not raw_dir.exists():
        print(f"bench-holdout: no clean record in {raw_dir} - run 'make data' first")
        return 1
    stations = stations_in(scoring_dir)
    if len(stations) < 3:
        print(f"bench-holdout: leave-one-out needs at least three stations, got {len(stations)}")
        return 1

    holdout = load_holdout(scoring_dir)
    selection_holdout = load_holdout(selection_dir)

    logger.info("fitting every channel and the guard on the clean record in %s", raw_dir)
    fitted = bench_channels.fit_channels(raw_dir, stations)
    guards = bench_guard.fit_guards(raw_dir, stations)
    logger.info("scoring %s and %s once; every fold reuses them", selection_dir, scoring_dir)
    val = bench_guard.score_suite(selection_dir, stations, fitted, guards)
    test = bench_guard.score_suite(scoring_dir, stations, fitted, guards)

    every = list(range(len(stations)))
    results: dict[str, Any] = {}
    for variant in VARIANTS:
        # The shipping layer, fitted on all stations, exactly as every other table
        # on this record uses it.
        scorer, threshold, lam = _fit_supervised(variant, val, every, stations, selection_holdout)
        logger.info("%s: shipping layer at threshold %.6g, lambda %.2f", variant, threshold, lam)

        per_station: dict[str, Any] = {}
        for index, station in enumerate(stations):
            keep = [other for other in every if other != index]
            fold_scorer, fold_threshold, fold_lam = _fit_supervised(
                variant, val, keep, stations, selection_holdout
            )
            unseen = _score_station(
                fold_scorer, fold_threshold, fold_lam, test, index, station, holdout
            )
            shipping = _score_station(scorer, threshold, lam, test, index, station, holdout)
            per_station[station] = {
                "unseen": unseen,
                "shipping": shipping,
                "delta": _delta(unseen, shipping),
                "fold_threshold": fold_threshold,
                "fold_lambda": fold_lam,
            }
            logger.info("%s: %s held out", variant, station)

        results[variant] = {
            "shipping_threshold": threshold,
            "shipping_lambda": lam,
            "by_station": per_station,
            "pooled_shipping": evaluate(
                [
                    damp(scorer(entry), gate, lam=lam)
                    for entry, gate in zip(test.scores, test.gates, strict=True)
                ],
                test.truths,
                test.labels,
                test.times,
                holdout,
                stations,
                threshold,
            ),
        }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="holdout",
            roadmap_section="14.1",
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
            "split": "leave-one-station-out; every station is the unseen one exactly once",
            "held_out": (
                "the supervised and tuned layer only - fusion coefficients, operating point "
                "and lambda, re-derived from the training stations and applied unchanged"
            ),
            "not_held_out": (
                "the per-station channel fits, which use that station's own clean record and "
                "no labels at all; holding them out would measure a system nobody ships"
            ),
            "comparison": (
                "each station against itself under the shipping all-station layer, so the "
                "delta separates the cost of being unseen from the station being harder"
            ),
            "no_retuning_on_the_held_out_station": True,
            "deviation_from_14_1": (
                "section 14.1's literal 7/2 assumes fifteen stations; with nine the answer "
                "would depend on which two of thirty-six pairs were picked (ADR-0038)"
            ),
        },
        "results": results,
    }
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-holdout.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
