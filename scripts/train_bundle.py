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

from app.engine.calibration import IsotonicCalibrator, time_blocks  # noqa: E402
from app.engine.channels.temporal import TemporalChannel  # noqa: E402
from app.engine.correction import MEASURED_VARIABLES  # noqa: E402
from app.engine.multivariate import fit_multivariate  # noqa: E402
from app.engine.physics import vapour_pressure  # noqa: E402
from app.engine.qc_layer0 import evaluate_range  # noqa: E402
from app.eval.baselines import select_threshold  # noqa: E402
from app.eval.guard_tuning import tune_lambda  # noqa: E402
from app.eval.harness import load_holdout, on_regular_hourly_grid  # noqa: E402
from app.faultlab.residual_scale import seasonal_persistence_scale  # noqa: E402
from app.schemas.common import QCFlag, Variable  # noqa: E402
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


class SealMismatchError(RuntimeError):
    """A recomputed `sigma_r` no longer reproduces the sealed suites' manifest."""


def frozen_scales(selection_dir: Path) -> dict[str, dict[str, float]]:
    """The `sigma_r` the sealed suites were parameterised by, per station."""
    manifest = json.loads((selection_dir / "MANIFEST.json").read_text(encoding="utf-8"))
    return {entry["station_id"]: entry["sigma_r"] for entry in manifest["stations"]}


def scales_for(
    raw_dir: Path,
    stations: list[str],
    *,
    frozen: dict[str, dict[str, float]] | None,
) -> dict[str, dict[str, float]]:
    """The four per-variable change scales each station's diagnostics divide by.

    §12.1's tree and §12.2's attribution both take `scales` as an input and
    compare the standardised result against cut points they share. Shared cut
    points are only meaningful if the scales are commensurable, so all four come
    from one estimator — `seasonal_persistence_scale`, the one ADR-0017 settled
    on and the one the sealed suites were built with.

    Vapour pressure has no frozen value because FaultLab does not inject into a
    derived variable, so it is derived here from `e` on the same clean record by
    the same estimator. Attribution had no caller before P7, which is why this
    is the first place the question has had to be answered.

    Args:
        raw_dir: The un-injected record; the same source the channels fit on.
        stations: Which stations to derive scales for.
        frozen: The sealed `sigma_r` to verify against, or `None` to skip the
            check when no sealed suite is in play.

    Returns:
        `{station: {variable: scale}}` over the three measured variables and
        `vapour_pressure`.

    Raises:
        SealMismatchError: If a recomputed measured-variable scale does not
            reproduce `frozen` exactly.
    """
    derived: dict[str, dict[str, float]] = {}
    for station in stations:
        frame = pl.read_parquet(raw_dir / f"{station}.parquet")
        scales = {
            variable: seasonal_persistence_scale(frame[variable].to_list())
            for variable in ("temperature", "pressure", "humidity")
        }
        scales["vapour_pressure"] = seasonal_persistence_scale(
            [
                _vapour_pressure_or_none(t, h)
                for t, h in zip(
                    frame["temperature"].to_list(), frame["humidity"].to_list(), strict=True
                )
            ]
        )

        if frozen is not None:
            _require_seal(station, scales, frozen.get(station, {}))

        derived[station] = scales
    return derived


def _vapour_pressure_or_none(temperature: float | None, humidity: float | None) -> float | None:
    """`e` for one reading, or `None` where the pair cannot physically produce one.

    A reading Layer-0 would not pass is not a reading a **clean-record** scale
    should be fitted on, so it is skipped exactly as a null is —
    `seasonal_persistence_scale` drops the windows that span it and nothing else.

    This is not hypothetical. Two of the nine vendored stations carry a single
    relative humidity of exactly zero, which §10.1 classes as suspect because it
    does not occur at the surface, and which `physics.vapour_pressure` therefore
    refuses outright. One such reading in a four-year record took down the whole
    network fit.

    Skipped rather than clamped: substituting the nearest admissible value would
    invent a reading, and `sigma_r` is the parameter every injected magnitude in
    every sealed suite was multiplied by.

    The admissible range is read from §10.1's own QC rather than restated here,
    so this function and the unit layer cannot disagree about what a valid
    reading is.
    """
    if temperature is None or humidity is None:
        return None
    if evaluate_range(temperature, Variable.TEMPERATURE) is not QCFlag.GOOD:
        return None
    if evaluate_range(humidity, Variable.HUMIDITY) is not QCFlag.GOOD:
        return None
    return vapour_pressure(temperature, humidity)


def _require_seal(station: str, scales: dict[str, float], sealed: dict[str, float]) -> None:
    """Raise unless every sealed scale is reproduced exactly.

    Exactly, not approximately: these are the parameters every injected
    magnitude in every sealed suite was multiplied by, and a bundle built
    against drifted ones would be calibrated to magnitudes that no longer
    describe the suites it was measured on.
    """
    drifted = [
        f"{variable}: sealed {was!r}, recomputed {scales[variable]!r}"
        for variable, was in sorted(sealed.items())
        if variable in scales and scales[variable] != was
    ]
    if drifted:
        raise SealMismatchError(
            f"{station}: the recomputed sigma_r no longer reproduces the sealed manifest "
            f"({'; '.join(drifted)}). Either the record or the estimator has moved, and "
            f"the sealed suites cannot be re-sealed to match (ADR-0017)."
        )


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
