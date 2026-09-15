"""§12.1's two stages, measured against each other on the sealed test set.

    python scripts/bench_root_cause.py --scenarios benchmarks/scenarios --raw data/raw

§12.1: "Report the confusion matrix on the sealed test set and compare against Stage 1.
If the tree wins, ship the tree -- and say that you measured it." The protocol is
**ADR-0045**, fixed before either classifier was scored:

* **Fault rows only**, and only those whose labels agree on one type (decision 1).
* **Stage 2 learns from `dev`**; nothing is selected on `val` or `test` (decision 2).
* **Macro-F1 with `UNKNOWN` a miss**, beside both confusion matrices (decision 4).
* **Stage 2 ships only if** the one-sided 95% window-bootstrap bound on its lead is above
  zero (decision 5). The result file states the verdict, read mechanically from that bound.

No number from this run belongs in a document except by generated copy (§14.6).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from collections import Counter
from dataclasses import asdict, dataclass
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

from app.engine.root_cause import classify  # noqa: E402
from app.engine.root_cause_model import RootCauseModel, model_columns  # noqa: E402
from app.eval.harness import BENCHMARK_SEED, provenance, stations_in  # noqa: E402
from app.eval.metrics import faulted_row_mask  # noqa: E402
from app.eval.root_cause_eval import (  # noqa: E402
    FAULT_CLASSES,
    LOWER_QUANTILE,
    RESAMPLES,
    bootstrap_difference,
    row_truth,
    scorecard,
)
from app.schemas.common import EvidenceChannel, RootCauseType  # noqa: E402

logger = logging.getLogger(__name__)

IntArray = npt.NDArray[np.int64]

TRAINING_SUITE = "dev"
SCORED_SUITES: tuple[str, ...] = ("val", "test")
DECIDING_SUITE = "test"
#: Window ids are label indices within a station; this keeps them distinct across stations.
_WINDOW_STRIDE = 1_000_000


def _config_hash() -> str:
    payload = json.dumps(
        {
            "training_suite": TRAINING_SUITE,
            "scored_suites": list(SCORED_SUITES),
            "deciding_suite": DECIDING_SUITE,
            "seed": BENCHMARK_SEED,
            "resamples": RESAMPLES,
            "lower_quantile": LOWER_QUANTILE,
            "stage2": RootCauseModel(random_state=BENCHMARK_SEED).estimator_params(),
            "channels": [spec.name for spec in bench_channels.CHANNELS],
            "protocol": "ADR-0045",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def sigma_r(suite_dir: Path) -> dict[str, dict[str, float]]:
    """Per station, the residual scale FaultLab injected against (ADR-0039 decision 3)."""
    manifest = json.loads((suite_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    return {entry["station_id"]: entry["sigma_r"] for entry in manifest["stations"]}


@dataclass
class SuiteRows:
    """One suite's single-type fault rows over stations, and the tree's clean-row context."""

    frames: list[pl.DataFrame]
    truth: list[str]
    windows: list[IntArray]
    tree: list[str]
    ambiguous: int
    clean_outputs: Counter[str]


def collect(suite_dir: Path, stations: list[str], fitted: dict[str, dict[str, Any]]) -> SuiteRows:
    """Score one suite with every channel and the tree; keep what the comparison needs."""
    scales = sigma_r(suite_dir)
    rows = SuiteRows([], [], [], [], 0, Counter())
    for number, station in enumerate(stations):
        features = bench_channels.features_for(suite_dir / f"{station}.parquet")
        labels = pl.read_parquet(suite_dir / f"{station}.labels.parquet")
        scores = {
            EvidenceChannel(spec.name): fitted[spec.name][station].score(features).score
            for spec in bench_channels.CHANNELS
        }
        tree = classify(
            features,
            scales=scales[station],
            channel_scores={EvidenceChannel.COHERENCE: scores[EvidenceChannel.COHERENCE]},
        ).to_list()

        truth = row_truth(features["time"], labels)
        fault = np.array([name is not None for name in truth.classes], dtype=np.bool_)
        clean = ~faulted_row_mask(features["time"], labels).to_numpy()
        evidence = features.with_columns(
            score.alias(f"score_{channel.value}") for channel, score in scores.items()
        )

        rows.frames.append(evidence.filter(pl.Series(fault)))
        rows.truth.extend(name for name in truth.classes if name is not None)
        rows.windows.append(truth.windows[fault] + number * _WINDOW_STRIDE)
        rows.tree.extend(output for output, keep in zip(tree, fault, strict=True) if keep)
        rows.ambiguous += int(truth.ambiguous.sum())
        rows.clean_outputs.update(output for output, keep in zip(tree, clean, strict=True) if keep)
        logger.info("%s/%s: %d fault rows kept", suite_dir.name, station, int(fault.sum()))
    return rows


def _clean_context(outputs: Counter[str]) -> dict[str, Any]:
    total = sum(outputs.values())
    named = total - outputs.get(RootCauseType.UNKNOWN.value, 0)
    return {
        "rows": total,
        "named_a_fault_rate": named / total if total else None,
        "outputs": dict(sorted(outputs.items())),
    }


def score_suite(rows: SuiteRows, model: RootCauseModel) -> dict[str, Any]:
    """Both scorecards, the window bootstrap, and the counts behind them."""
    stage2 = model.predict(pl.concat(rows.frames)).to_list()
    comparison = bootstrap_difference(rows.truth, rows.tree, stage2, np.concatenate(rows.windows))
    return {
        "rows": len(rows.truth),
        "ambiguous_rows": rows.ambiguous,
        "tree": asdict(scorecard(rows.truth, rows.tree)),
        "stage2": asdict(scorecard(rows.truth, stage2)),
        "comparison": asdict(comparison),
        "tree_on_clean_rows": _clean_context(rows.clean_outputs),
    }


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The section 12.1 stage-1 versus stage-2 table.")
    parser.add_argument("--scenarios", default="benchmarks/scenarios")
    parser.add_argument("--raw", default="data/raw")
    parser.add_argument("--out", default="benchmarks/results")
    parser.add_argument("--data-manifest", default="data/MANIFEST.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)
    scenarios, raw_dir = Path(args.scenarios), Path(args.raw)
    suites = {name: scenarios / name for name in (TRAINING_SUITE, *SCORED_SUITES)}
    if not all(path.exists() for path in suites.values()):
        print(f"bench-root-cause: dev, val and test suites needed in {scenarios}")
        return 1
    if not raw_dir.exists():
        print(f"bench-root-cause: no clean record in {raw_dir} - run 'make data' first")
        return 1
    stations = stations_in(suites[DECIDING_SUITE])
    if not stations:
        print(f"bench-root-cause: no stations in {suites[DECIDING_SUITE]}")
        return 1

    logger.info("fitting every channel on the clean record in %s", raw_dir)
    fitted = bench_channels.fit_channels(raw_dir, stations)

    training = collect(suites[TRAINING_SUITE], stations, fitted)
    training_frame = pl.concat(training.frames)
    model = RootCauseModel(random_state=BENCHMARK_SEED)
    model.fit(training_frame, training.truth)
    logger.info("stage 2 fitted on %d %s rows", len(training.truth), TRAINING_SUITE)

    scored = {
        name: score_suite(collect(suites[name], stations, fitted), model) for name in SCORED_SUITES
    }
    lower = scored[DECIDING_SUITE]["comparison"]["lower"]

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="root_cause",
            roadmap_section="12.1",
            repo_root=_REPO_ROOT,
            data_manifest=Path(args.data_manifest),
            scoring_dir=suites[DECIDING_SUITE],
            stations=stations,
            config_hash=_config_hash(),
            generated_at=finished_at,
            suites={
                "fit_source": bench_channels.FIT_SOURCE,
                "training_suite": TRAINING_SUITE,
                "scoring_suite": DECIDING_SUITE,
            },
        ),
        "protocol": {
            "adr": "ADR-0045",
            "rows": "single-type labelled fault rows; rows under two fault types set aside",
            "metric": "macro-F1 over the nine classes; the tree's UNKNOWN counts as a miss",
            "rule": (
                "stage 2 ships only if the one-sided 95% window-bootstrap lower bound on "
                "stage2 minus tree macro-F1 is above zero"
            ),
            "classes": list(FAULT_CLASSES),
        },
        "results": {
            "training": {
                "suite": TRAINING_SUITE,
                "rows": len(training.truth),
                "rows_per_class": dict(sorted(Counter(training.truth).items())),
                "columns": model_columns(training_frame),
            },
            "suites": scored,
            "decided_on": DECIDING_SUITE,
            "ships": "stage2" if lower > 0.0 else "tree",
        },
    }
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-root_cause.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s; ships %s", destination, payload["results"]["ships"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
