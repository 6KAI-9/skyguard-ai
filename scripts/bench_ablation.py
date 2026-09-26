"""The §14.3 ablation table: does every channel earn its place in the fusion?

    python scripts/bench_ablation.py --scenarios benchmarks/scenarios --out benchmarks/results

§14.3: "If an ablation shows a channel contributes nothing, cut the channel and say
you cut it." A single-channel table cannot answer that -- a channel weak alone can
still carry evidence no other channel has (ADR-0027) -- so this runner measures what
**removing** a channel costs the fused system.

**Protocol, fixed before the first run (ADR-0030).**

* Channels are fitted exactly as `make bench-channels` fits them, on `data/raw`, by
  the same code.
* Both §11.1 variants are built over every configuration: fixed weights
  (renormalised over the channels present) and a logistic regression fitted on the
  pooled `val` suite without the removed channel.
* Each configuration's operating point is chosen on `val` and applied unchanged to
  `test` (ADR-0018 §1), so each system is compared at its own best operating point.
* Every ablated configuration is compared with the full system on `test` by the
  pre-registered tests in `app/eval/significance.py`: McNemar's exact test for event
  detection and for extreme-event preservation, a paired station-week bootstrap for
  precision, each one-sided at `ALPHA`.
* **Verdict rule:** a channel is *redundant* when its removal causes no significant
  drop in event detection, precision or extreme preservation **in either fusion
  variant**. Both, because both variants are reported and a channel cut on the
  strength of one would have to be defended against the other.

`CONFIGURATIONS_BY_VARIANT` holds, per fusion variant, the full system and one row per
channel removed -- `-A` to `-E` for both, `-F` for the learned variant only (ADR-0088) --
fixed together before the run, so that no row's presence depends on another row's result.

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

import numpy as np
import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))
if str(_REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))

import bench_channels  # noqa: E402

from app.engine.fusion import FIXED_CHANNELS, LearnedFusion, fixed_weight_fusion  # noqa: E402
from app.eval.baselines import select_threshold  # noqa: E402
from app.eval.harness import (  # noqa: E402
    BENCHMARK_SEED,
    evaluate,
    flag_at,
    load_holdout,
    provenance,
    stations_in,
)
from app.eval.significance import (  # noqa: E402
    ALPHA,
    BOOTSTRAP_RESAMPLES,
    event_outcomes,
    extreme_outcomes,
    mcnemar_drop,
    precision_drop_bootstrap,
    week_blocks,
)
from app.schemas.common import EvidenceChannel  # noqa: E402

logger = logging.getLogger(__name__)

#: The learned fusion's channels follow the registry, not the enum: Channel F is in
#: the contract's vocabulary but unenabled (ADR-0089).
ALL_CHANNELS: tuple[EvidenceChannel, ...] = bench_channels.ENABLED_CHANNELS
REFERENCE = "full"
VARIANTS: tuple[str, ...] = ("fixed", "learned")
VERDICT_RULE = (
    "redundant when removal causes no significant drop in event detection, precision "
    "or extreme preservation in either fusion variant (one-sided, alpha per metric)"
)


@dataclass(frozen=True)
class Configuration:
    """A named set of channels to fuse; `removed` is the channel an ablation drops."""

    name: str
    channels: tuple[EvidenceChannel, ...]
    removed: EvidenceChannel | None = None


def _without(removed: EvidenceChannel, among: tuple[EvidenceChannel, ...]) -> Configuration:
    """The full system with one channel removed -- one of §14.3's ablation rows."""
    return Configuration(
        f"minus_{removed.value}",
        tuple(channel for channel in among if channel is not removed),
        removed=removed,
    )


def _configurations(among: tuple[EvidenceChannel, ...]) -> tuple[Configuration, ...]:
    return (Configuration(REFERENCE, among), *(_without(channel, among) for channel in among))


#: The reference system and §14.3's ablation rows, fixed **before any ablation number
#: existed**. All are pre-registered together, deliberately: adding a row after reading an
#: earlier one would make the set of questions depend on the answers. The fixed variant is
#: §11.1's five-channel blueprint; Channel F joins the learned variant only (ADR-0088 §3),
#: so `minus_reanalysis` is a learned row alone and every fixed row reproduces run 1.
CONFIGURATIONS_BY_VARIANT: dict[str, tuple[Configuration, ...]] = {
    "fixed": _configurations(FIXED_CHANNELS),
    "learned": _configurations(ALL_CHANNELS),
}


@dataclass(frozen=True)
class SuiteScores:
    """One suite's per-station channel scores and the labels to judge them by."""

    scores: list[dict[EvidenceChannel, pl.Series]]
    truths: list[pl.Series]
    labels: list[pl.DataFrame]
    times: list[pl.Series]


def _config_hash() -> str:
    payload = json.dumps(
        {
            "configurations": [
                [variant, configuration.name, [c.value for c in configuration.channels]]
                for variant, configurations in CONFIGURATIONS_BY_VARIANT.items()
                for configuration in configurations
            ],
            "variants": list(VARIANTS),
            "seed": BENCHMARK_SEED,
            "alpha": ALPHA,
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "fit_source": bench_channels.FIT_SOURCE,
            "selection_suite": bench_channels.SELECTION_SUITE,
            "scoring_suite": bench_channels.SCORING_SUITE,
            "threshold_rule": "maximise F1 on the selection suite",
            "verdict_rule": VERDICT_RULE,
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def score_suite(suite_dir: Path, stations: list[str], fitted: Any) -> SuiteScores:
    """Every channel's scores on one suite, regrouped per station."""
    scores, truths, labels, times = bench_channels.score_suite(suite_dir, stations, fitted)
    per_station = [
        {EvidenceChannel(name): series[index] for name, series in scores.items()}
        for index in range(len(stations))
    ]
    return SuiteScores(per_station, truths, labels, times)


def fuse(
    variant: str, configuration: Configuration, val: SuiteScores, test: SuiteScores
) -> tuple[list[pl.Series], list[pl.Series], dict[str, Any]]:
    """Fused `val` and `test` scores per station, and the fusion's parameters."""
    channels = configuration.channels
    if variant == "fixed":
        val_fused = [fixed_weight_fusion(scores, channels=channels) for scores in val.scores]
        test_fused = [fixed_weight_fusion(scores, channels=channels) for scores in test.scores]
        return val_fused, test_fused, {}

    pooled = {
        channel: pl.concat([scores[channel] for scores in val.scores]) for channel in channels
    }
    fusion = LearnedFusion(channels=channels)
    fusion.fit(pooled, pl.concat(val.truths))
    parameters = {
        "coefficients": {channel.value: value for channel, value in fusion.coefficients.items()},
        "intercept": fusion.intercept,
    }
    return (
        [fusion.score(scores) for scores in val.scores],
        [fusion.score(scores) for scores in test.scores],
        parameters,
    )


def compare(
    full_flags: list[pl.Series],
    reduced_flags: list[pl.Series],
    test: SuiteScores,
    holdout: dict[str, list[tuple[dt.datetime, dt.datetime]]],
    stations: list[str],
) -> dict[str, Any]:
    """The three pre-registered tests of `reduced` against `full` on `test`."""
    events = mcnemar_drop(
        event_outcomes(list(zip(test.times, full_flags, test.labels, strict=True))),
        event_outcomes(list(zip(test.times, reduced_flags, test.labels, strict=True))),
    )
    windows = [holdout.get(station, []) for station in stations]
    extremes = mcnemar_drop(
        extreme_outcomes(list(zip(test.times, full_flags, windows, strict=True))),
        extreme_outcomes(list(zip(test.times, reduced_flags, windows, strict=True))),
    )
    precision = precision_drop_bootstrap(
        np.asarray(pl.concat(full_flags).to_numpy(), dtype=np.bool_),
        np.asarray(pl.concat(reduced_flags).to_numpy(), dtype=np.bool_),
        np.asarray(pl.concat(test.truths).to_numpy(), dtype=np.bool_),
        week_blocks(test.times),
        seed=BENCHMARK_SEED,
    )
    return {
        "event_detection": asdict(events),
        "precision": asdict(precision),
        "extreme_preservation": asdict(extremes),
        "significant_drop": events.significant or precision.significant or extremes.significant,
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The section 14.3 ablation table.")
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
        print(f"bench-ablation: no suites in {scenarios} - run 'make faultlab' first")
        return 1
    if not raw_dir.exists():
        print(f"bench-ablation: no clean record in {raw_dir} - run 'make data' first")
        return 1
    stations = stations_in(scoring_dir)
    if not stations:
        print(f"bench-ablation: no stations in {scoring_dir}")
        return 1

    holdout = load_holdout(scoring_dir)
    logger.info("fitting every channel on the clean record in %s", raw_dir)
    fitted = bench_channels.fit_channels(raw_dir, stations)
    logger.info("scoring %s and %s with every channel", selection_dir, scoring_dir)
    val = score_suite(selection_dir, stations, fitted)
    test = score_suite(scoring_dir, stations, fitted)
    pooled_val_truth = pl.concat(val.truths)

    results: dict[str, dict[str, Any]] = {}
    flags: dict[tuple[str, str], list[pl.Series]] = {}
    for variant in VARIANTS:
        results[variant] = {}
        for configuration in CONFIGURATIONS_BY_VARIANT[variant]:
            val_fused, test_fused, parameters = fuse(variant, configuration, val, test)
            threshold = select_threshold(pl.concat(val_fused), pooled_val_truth)
            logger.info(
                "%s/%s: threshold %.6g chosen on val", variant, configuration.name, threshold
            )
            flags[(variant, configuration.name)] = [flag_at(s, threshold) for s in test_fused]
            results[variant][configuration.name] = {
                "channels": [channel.value for channel in configuration.channels],
                **parameters,
                **evaluate(
                    test_fused, test.truths, test.labels, test.times, holdout, stations, threshold
                ),
            }

    significance: dict[str, dict[str, Any]] = {variant: {} for variant in VARIANTS}
    verdicts: dict[str, Any] = {}
    for configuration in CONFIGURATIONS_BY_VARIANT["learned"]:
        if configuration.removed is None:
            continue
        # A row is judged in every variant that has it: `minus_reanalysis` is learned-only.
        present = [v for v in VARIANTS if configuration.name in results[v]]
        for variant in present:
            significance[variant][configuration.name] = compare(
                flags[(variant, REFERENCE)],
                flags[(variant, configuration.name)],
                test,
                holdout,
                stations,
            )
        drops = {
            variant: significance[variant][configuration.name]["significant_drop"]
            for variant in present
        }
        verdicts[configuration.removed.value] = {
            "configuration": configuration.name,
            "significant_drop_by_variant": drops,
            "redundant": not any(drops.values()),
            "rule": VERDICT_RULE,
        }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="ablation",
            roadmap_section="14.3",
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
            "alpha_one_sided_per_metric": ALPHA,
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "bootstrap_block": "station-week",
            "event_tests": "McNemar exact, one-sided",
            "verdict_rule": VERDICT_RULE,
        },
        "results": results,
        "significance": significance,
        "verdicts": verdicts,
    }
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-ablation.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
