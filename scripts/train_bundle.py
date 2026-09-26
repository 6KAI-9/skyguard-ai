"""Fit the engine's per-station state once and write it as a loadable bundle.

    python scripts/train_bundle.py --raw data/raw --out models/current

P7 moves the fit off the request path (ADR-0049). This is the other half of that
move: the step that produces what `app.services.registry.load_bundle` reads.

**It composes, it does not re-derive.** Every choice about *how* the engine is
fitted was made and measured elsewhere, and this runner imports those decisions
rather than restating them:

* the channel set, each channel's construction and its seed come from
  `bench_channels.CHANNELS`, so the bundle holds the five channels the ablation
  table was computed over, built the same way;
* the fit reads `bench_channels.FIT_SOURCE` — `data/raw/`, the un-injected
  record — and **not** the clean rows of an injected suite. That distinction is
  not fussiness and the reason is in `bench_channels`' own docstring: the clean
  rows of a suite still have rolling windows spanning their injected neighbours,
  so a reference fitted there is shifted by the faults it exists to reveal;
* the fit itself is `bench_channels.fit_channels`, called, not copied.

A runner that reimplemented any of that would produce a bundle that loads, types,
scores and serves — and is a detector nobody has ever benchmarked. The
integration test beside it asserts equality against the benchmark's own fit for
exactly this reason.

**The supervised layer follows the same rule, and it has more ways to go wrong.**
The fusion, the guard's `lambda`, the operating threshold and the calibrator all
need labels, so they are fitted on `val` rather than on the clean record — and
each carries a decision that is easy to reverse by accident:

* the fusion is fitted on `val` **pooled across stations** (ADR-0030); a
  per-station fusion would be a different model wearing the same name;
* the threshold is chosen on `val` and applied to `test` (§9.3, ADR-0018 §1),
  and it is chosen on the **ungated** score. `lambda` is then tuned at that
  fixed operating point. Re-thresholding after damping lets the detector undo
  the guard, and `bench_guard` measured exactly that: `lambda` comes out at zero
  (ADR-0032);
* the calibrator that ships is the **cross-fitted** one, fitted on out-of-fold
  `val` scores (ADR-0034). `bench_calibration`'s in-sample calibrator exists
  only to measure how optimistic that would have been. It is the control, and
  shipping the control would mean serving probabilities that are wrong in the
  direction that flatters a demo.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

import bench_calibration  # noqa: E402
import bench_channels  # noqa: E402
import bench_correction  # noqa: E402
import bench_guard  # noqa: E402
import numpy as np  # noqa: E402
import polars as pl  # noqa: E402
from bundle_scales import SealMismatchError, frozen_scales, scales_for  # noqa: E402, F401

from app.engine.calibration import IsotonicCalibrator, time_blocks  # noqa: E402
from app.engine.channels.temporal import TemporalChannel  # noqa: E402
from app.engine.correction import MEASURED_VARIABLES  # noqa: E402
from app.engine.multivariate import fit_multivariate  # noqa: E402
from app.eval.baselines import select_threshold  # noqa: E402
from app.eval.guard_tuning import tune_lambda  # noqa: E402
from app.eval.harness import load_holdout, on_regular_hourly_grid  # noqa: E402
from app.services.registry import ModelBundle, save_bundle  # noqa: E402

logger = logging.getLogger(__name__)

#: How much of the input digest goes into the version string. Short enough to
#: read out of a log line or an API response, long enough that two bundles built
#: from different inputs do not collide in practice.
VERSION_DIGEST_CHARS = 12

#: The fusion variant the service serves. ADR-0030 made the learned fusion
#: primary **on measurement** — it beat the fixed weights on every metric — and
#: ADR-0032 then refused the guard outright on the fixed-weight vector, because
#: every candidate `lambda` broke the recall floor there. The blueprint's fixed
#: weights remain a reported control; they are not what ships.
SHIPPING_VARIANT = "learned"


def discover_stations(raw_dir: Path) -> list[str]:
    """Every station with a record in `raw_dir`, in a stable order.

    Sorted rather than left in filesystem order so that the version digest below
    depends on *which* stations were fitted and not on how the directory happened
    to enumerate them.
    """
    return sorted(path.stem for path in raw_dir.glob("*.parquet") if ".labels" not in path.name)


def version_for(stations: list[str]) -> str:
    """A deterministic version naming the inputs the bundle was fitted from.

    Two runs over the same stations with the same channel set produce the same
    version; changing either changes it. That is the whole contract — it is an
    identifier, not a measurement, and nothing is inferred from its value.
    """
    payload = json.dumps(
        {
            "channels": [spec.name for spec in bench_channels.CHANNELS],
            "fit_source": bench_channels.FIT_SOURCE,
            "seed": bench_channels.BENCHMARK_SEED,
            "selection_suite": bench_channels.SELECTION_SUITE,
            "stations": stations,
            "variant": SHIPPING_VARIANT,
        },
        sort_keys=True,
    )
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:VERSION_DIGEST_CHARS]
    return f"skyguard-{digest}"


@dataclass(frozen=True)
class SupervisedLayer:
    """What `val`'s labels buy: a fusion, an operating point, a guard and a calibrator."""

    fusion: Any
    calibrator: IsotonicCalibrator
    threshold: float
    guard_lambda: float


def fit_corrector(
    selection_dir: Path,
    raw_dir: Path,
    stations: list[str],
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """§13's fitted state: the regression per station, and the ensemble's parameters.

    Composed from `bench_correction` for the same reason everything else here is
    (ADR-0050): the derivation is a protocol, not a formula. ADR-0043 decision 7
    fixes it — the inverse-MSE weights and the residual interval come from
    **masked clean probes** on `val`, and §13.2's gate thresholds come from the
    fault rows of the same suite. A runner that re-derived any of it would ship a
    corrector nobody benchmarked.

    The regression is fitted per station on the clean record; the ensemble's
    parameters are derived **pooled across stations**, which is the level
    `bench_correction.derive` works at.

    Returns:
        `(multivariate, correction)` — the first keyed by station then variable,
        the second by variable alone.
    """
    suites: list[bench_correction.Suite] = []
    probes: list[dict[str, bench_correction.Probe]] = []
    multivariate: dict[str, dict[str, Any]] = {}

    for station in stations:
        channel = TemporalChannel(random_state=bench_channels.BENCHMARK_SEED)
        channel.fit(bench_channels.features_for(raw_dir / f"{station}.parquet"))

        clean = on_regular_hourly_grid(pl.read_parquet(raw_dir / f"{station}.parquet"))
        models = {variable: fit_multivariate(clean, variable) for variable in MEASURED_VARIABLES}
        multivariate[station] = models

        suite = bench_correction.load_suite(selection_dir, raw_dir, station, channel, models)
        suites.append(suite)
        probes.append(bench_correction.load_probes(suite, channel, models))
        logger.info("%s: Channel C and the regression fitted on the clean record", station)

    return multivariate, bench_correction.derive(suites, probes)


def references_for(stations: list[str]) -> dict[str, pl.DataFrame]:
    """Each station's vendored ERA5 pressure (ADR-0088): what Channel F was fitted against.

    Empty while no enabled channel reads it (ADR-0089): a bundle carries no data it
    does not use, and a checkout without `data/era5/` still trains.
    """
    if not bench_channels.reference_needed():
        return {}
    return {station: bench_channels.reference_for(station) for station in stations}


def histories_for(raw_dir: Path, stations: list[str]) -> dict[str, pl.DataFrame]:
    """Each station's clean measured record, on the grid the benchmark scored.

    Serving seeds a live window's climatology reference from it, so the window
    is scored against the years of earlier readings the benchmark's whole-record
    run had (BLOCKERS 2026-09-24). Only `time` and the three measured columns:
    the derived variables are recomputed from them, so storing them too would be
    a second copy entitled to disagree.
    """
    return {
        station: on_regular_hourly_grid(pl.read_parquet(raw_dir / f"{station}.parquet")).select(
            "time", *MEASURED_VARIABLES
        )
        for station in stations
    }


def fit_supervised(
    selection_dir: Path,
    stations: list[str],
    fitted: Any,
    guards: dict[str, Any],
) -> SupervisedLayer:
    """Fit everything that needs labels, on the selection suite and nowhere else.

    Args:
        selection_dir: The `val` suite. Never `test` — §9.3 seals `test` so that
            an operating point cannot be tuned against it, and ADR-0018 §1 fixes
            the roles.
        stations: The stations to pool over.
        fitted: Channels already fitted on the clean record.
        guards: Guards already fitted on the clean record.

    Returns:
        The four fitted objects the service needs above the channel layer.
    """
    val = bench_guard.score_suite(selection_dir, stations, fitted, guards)
    truth = pl.concat(val.truths)
    pooled = {
        channel: pl.concat([scores[channel] for scores in val.scores])
        for channel in bench_guard.ALL_CHANNELS
    }

    fusion = bench_calibration.fit_shipping_fusion(SHIPPING_VARIANT, pooled, truth)
    val_fused = [fusion.score(scores) for scores in val.scores]

    threshold = select_threshold(pl.concat(val_fused), truth)

    holdout = load_holdout(selection_dir)
    choice = tune_lambda(
        val_fused,
        val.gates,
        val.truths,
        val.times,
        [holdout.get(station, []) for station in stations],
    )
    # The same assertion `bench_guard` makes at the same point, for the same
    # reason: the guarded row must be scored at the ungated operating point
    # (ADR-0032). If these ever disagree, the bundle would ship a guard that the
    # threshold quietly undoes.
    if choice.threshold != threshold:
        raise RuntimeError(
            f"the lambda search held a different operating point ({choice.threshold}) "
            f"from the one chosen on the ungated score ({threshold}); ADR-0032 requires them "
            f"to be the same, and shipping either would ship a guard that does nothing"
        )

    blocks = np.concatenate([time_blocks(times, bench_calibration.FOLDS) for times in val.times])
    out_of_fold = bench_calibration.out_of_fold_scores(SHIPPING_VARIANT, pooled, truth, blocks)
    calibrator = IsotonicCalibrator()
    calibrator.fit(out_of_fold, truth)

    return SupervisedLayer(
        fusion=fusion,
        calibrator=calibrator,
        threshold=threshold,
        guard_lambda=choice.lam,
    )


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Fit the engine and write a model bundle.")
    parser.add_argument("--raw", default="data/raw", help="the un-injected record to fit on")
    parser.add_argument(
        "--scenarios",
        default=None,
        help=(
            "the FaultLab suites; the supervised layer is fitted on the selection "
            "suite inside it. Omitted means a channels-only bundle, which cannot "
            "produce a verdict"
        ),
    )
    parser.add_argument("--out", default="models/current", help="where the bundle is written")
    parser.add_argument(
        "--stations",
        nargs="+",
        default=None,
        help="stations to fit; every station in --raw when omitted",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)

    raw_dir = Path(args.raw)
    stations = sorted(args.stations) if args.stations else discover_stations(raw_dir)
    if not stations:
        logger.error("no station records found in %s; nothing to fit", raw_dir)
        return 1

    fitted = bench_channels.fit_channels(raw_dir, stations)
    guards = bench_guard.fit_guards(raw_dir, stations)

    supervised: SupervisedLayer | None = None
    scales: dict[str, dict[str, float]] = {}
    multivariate: dict[str, dict[str, Any]] = {}
    correction: dict[str, dict[str, Any]] = {}
    if args.scenarios is not None:
        selection_dir = Path(args.scenarios) / bench_channels.SELECTION_SUITE
        scales = scales_for(raw_dir, stations, frozen=frozen_scales(selection_dir))
        logger.info("sigma_r recomputed for %d station(s) and reproduces the seal", len(stations))
        supervised = fit_supervised(selection_dir, stations, fitted, guards)
        multivariate, correction = fit_corrector(selection_dir, raw_dir, stations)
        logger.info(
            "supervised layer fitted on %s: threshold %.6g, lambda %.2f",
            selection_dir,
            supervised.threshold,
            supervised.guard_lambda,
        )
    else:
        logger.warning(
            "no --scenarios given: writing a channels-only bundle, which cannot fuse, "
            "calibrate, gate or flag. Useful for testing the channel layer and for "
            "nothing else."
        )

    bundle = ModelBundle(
        version=version_for(stations),
        stations={
            station: tuple(fitted[spec.name][station] for spec in bench_channels.CHANNELS)
            for station in stations
        },
        guards=guards,
        scales=scales,
        multivariate=multivariate,
        correction=correction,
        histories=histories_for(raw_dir, stations),
        references=references_for(stations),
        fusion=None if supervised is None else supervised.fusion,
        calibrator=None if supervised is None else supervised.calibrator,
        threshold=None if supervised is None else supervised.threshold,
        guard_lambda=None if supervised is None else supervised.guard_lambda,
    )

    out_dir = Path(args.out)
    save_bundle(out_dir, bundle)
    logger.info(
        "wrote bundle %s covering %d station(s) to %s", bundle.version, len(stations), out_dir
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
