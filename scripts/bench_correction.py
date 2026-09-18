"""§13.4's correction benchmark -- the ensemble against five named baselines.

    python scripts/bench_correction.py --scenarios benchmarks/scenarios --raw data/raw

The protocol is **ADR-0043**, fixed before the first number existed. In outline:

* **Everyone gets the same hole** -- every labelled cell is masked for every method.
* **Historical mode** -- ranked methods run two-sided; forecast-only is reported beside.
* **Derived on `val`, applied to `test`** -- weights and interval from masked clean
  probes, the gate from `val`'s fault rows, all applied through `correction.correct`.

The table's shape -- common-row ranking, cells split by variable, a summary that is a
mean over cells -- lives in `app.eval.correction_table`.

Companion health is the **oracle**: a companion is unhealthy exactly where a label
covers it. That makes every gate figure here an upper bound on the health condition.

No number from this run belongs in a document except by generated copy (§14.6).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from collections import defaultdict
from dataclasses import dataclass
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

from app.engine.channels.temporal import TemporalChannel  # noqa: E402
from app.engine.correction import (  # noqa: E402
    ESTIMATORS,
    MEASURED_VARIABLES,
    Decision,
    Smoothing,
    correct,
)
from app.engine.features import build_features  # noqa: E402
from app.engine.multivariate import MultivariateModel, estimate, fit_multivariate  # noqa: E402
from app.eval import imputation as imp  # noqa: E402
from app.eval.correction_table import (  # noqa: E402
    BASELINES,
    RANKED,
    CellKey,
    cell_entry,
    cell_rows,
    companions_healthy,
    summarise,
)
from app.eval.harness import (  # noqa: E402
    BENCHMARK_SEED,
    on_regular_hourly_grid,
    provenance,
    stations_in,
)

logger = logging.getLogger(__name__)

FloatArray = npt.NDArray[np.float64]
BoolArray = npt.NDArray[np.bool_]

UNIT_WEIGHTS = dict.fromkeys(ESTIMATORS, 1.0)
HEALTHY = dict.fromkeys(MEASURED_VARIABLES, 100.0)
#: Applied as both limits when no threshold met the budget: no spread or width passes it.
NEVER = -1.0


def _config_hash() -> str:
    payload = json.dumps(
        {
            "ranked": list(RANKED),
            "seed": BENCHMARK_SEED,
            "probe_stride": imp.PROBE_STRIDE,
            "probe_reach_hours": imp.PROBE_REACH_HOURS,
            "min_gate_rows": imp.MIN_GATE_ROWS,
            "interval_level": imp.INTERVAL_LEVEL,
            "fit_source": bench_channels.FIT_SOURCE,
            "protocol": "ADR-0043",
            "multivariate": "ADR-0048: least squares on trailing-median deviations",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _array(series: pl.Series) -> FloatArray:
    values = series.cast(pl.Float64).fill_nan(None).fill_null(np.nan).to_numpy()
    return np.asarray(values, dtype=np.float64)


@dataclass
class Suite:
    """One station's suite, masked, with everything that does not depend on `val`."""

    labels: pl.DataFrame
    masked: pl.DataFrame
    cells: dict[str, BoolArray]
    truth: dict[str, FloatArray]
    temporal: dict[str, pl.Series]
    multivariate: dict[str, pl.Series]
    baselines: dict[str, dict[str, FloatArray]]


@dataclass
class Probe:
    """One variable's clean probes at one station: masked frame, forecast, rows, truth."""

    frame: pl.DataFrame
    temporal: pl.Series
    multivariate: pl.Series
    rows: npt.NDArray[np.int64]
    truth: FloatArray


Models = dict[str, MultivariateModel]


def load_suite(
    suite_dir: Path, raw_dir: Path, station: str, channel: TemporalChannel, models: Models
) -> Suite:
    """Mask one station's suite, join its truth, and run everything `val` cannot change."""
    observed = on_regular_hourly_grid(pl.read_parquet(suite_dir / f"{station}.parquet"))
    labels = pl.read_parquet(suite_dir / f"{station}.labels.parquet")
    raw = on_regular_hourly_grid(pl.read_parquet(raw_dir / f"{station}.parquet"))
    truth = observed.select("time").join(raw.drop("station_id"), on="time", how="left")
    masked, cells = imp.mask_labels(observed, labels)

    knn, mice = imp.knn_impute(masked), imp.mice_impute(masked)
    baselines = {
        variable: {
            "carry_forward": _array(imp.carry_forward(masked, variable)),
            "interpolation": _array(imp.interpolate(masked, variable)),
            "rolling_median": _array(imp.rolling_median(masked, variable)),
            "knn": _array(knn[variable]),
            "mice": _array(mice[variable]),
        }
        for variable in MEASURED_VARIABLES
    }
    return Suite(
        labels=labels,
        masked=masked,
        cells=cells,
        truth={variable: _array(truth[variable]) for variable in MEASURED_VARIABLES},
        temporal=channel.predict(build_features(masked)),
        multivariate={v: estimate(models[v], masked) for v in MEASURED_VARIABLES},
        baselines=baselines,
    )


def load_probes(suite: Suite, channel: TemporalChannel, models: Models) -> dict[str, Probe]:
    """Mask clean probe rows of one variable at a time, so its companions stay intact."""
    rows = imp.clean_probe_rows(suite.masked["time"], suite.labels)
    hole = np.zeros(suite.masked.height, dtype=np.bool_)
    hole[rows] = True
    probes: dict[str, Probe] = {}
    for variable in MEASURED_VARIABLES:
        frame = suite.masked.with_columns(
            pl.when(pl.Series(hole)).then(None).otherwise(pl.col(variable)).alias(variable)
        )
        temporal = channel.predict(build_features(frame))[variable]
        regression = estimate(models[variable], frame)
        probes[variable] = Probe(frame, temporal, regression, rows, suite.truth[variable][rows])
    return probes


def _run(frame: pl.DataFrame, variable: str, temporal: pl.Series, **kwargs: Any) -> Any:
    settings: dict[str, Any] = {"health": HEALTHY, "smoothing": Smoothing.TWO_SIDED, **kwargs}
    return correct(frame, variable=variable, temporal=temporal, **settings)


def _probe_run(p: Probe, variable: str, **kwargs: Any) -> dict[str, FloatArray]:
    return _parts(_run(p.frame, variable, p.temporal, multivariate=p.multivariate, **kwargs))


def _parts(result: Any) -> dict[str, FloatArray]:
    return {name: _array(getattr(result, name)) for name in (*ESTIMATORS, "fused", "low", "high")}


def _spread(parts: dict[str, FloatArray]) -> FloatArray:
    stacked = np.vstack([parts[name] for name in ESTIMATORS])
    spread = np.full(stacked.shape[1], np.nan)
    whole = np.isfinite(stacked).all(axis=0)
    spread[whole] = stacked[:, whole].max(axis=0) - stacked[:, whole].min(axis=0)
    return spread


def _probe_derivation(
    own: list[Probe], variable: str
) -> tuple[dict[str, float], tuple[float, float]]:
    """Inverse-MSE weights from the estimators' errors, then the fused residual quantiles."""
    unit = [
        _probe_run(p, variable, weights=UNIT_WEIGHTS, residual_quantiles=(0.0, 0.0)) for p in own
    ]
    errors = {
        name: np.concatenate([u[name][p.rows] - p.truth for u, p in zip(unit, own, strict=True)])
        for name in ESTIMATORS
    }
    weights = imp.inverse_mse_weights(errors)
    fused = [_probe_run(p, variable, weights=weights, residual_quantiles=(0.0, 0.0)) for p in own]
    residuals = np.concatenate(
        [p.truth - f["fused"][p.rows] for f, p in zip(fused, own, strict=True)]
    )
    return weights, imp.residual_quantiles(residuals)


def derive(val: list[Suite], probes: list[dict[str, Probe]]) -> dict[str, dict[str, Any]]:
    """ADR-0043 decision 7: weights and interval from probes, the gate from fault rows."""
    derivation: dict[str, dict[str, Any]] = {}
    for variable in MEASURED_VARIABLES:
        own = [station[variable] for station in probes]
        weights, quantiles = _probe_derivation(own, variable)

        spread: list[FloatArray] = []
        fused_error: list[FloatArray] = []
        baseline_error: dict[str, list[FloatArray]] = defaultdict(list)
        for suite in val:
            result = _run(
                suite.masked,
                variable,
                suite.temporal[variable],
                multivariate=suite.multivariate[variable],
                weights=weights,
                residual_quantiles=quantiles,
            )
            parts = _parts(result)
            rows = suite.cells[variable] & companions_healthy(suite.cells, variable)
            truth = suite.truth[variable][rows]
            spread.append(_spread(parts)[rows])
            fused_error.append(np.abs(parts["fused"][rows] - truth))
            for name in BASELINES:
                baseline_error[name].append(np.abs(suite.baselines[variable][name][rows] - truth))
        tau = imp.derive_spread_threshold(
            np.concatenate(spread),
            np.concatenate(fused_error),
            {name: np.concatenate(values) for name, values in baseline_error.items()},
        )
        width = quantiles[1] - quantiles[0]
        derivation[variable] = {
            "weights": weights,
            "residual_quantiles": list(quantiles),
            "interval_width": width,
            "probes": int(sum(int(np.isfinite(p.truth).sum()) for p in own)),
            "tau_spread": tau,
            "tau_width": None if tau is None else width,
            "auto_corrects": tau is not None,
        }
        logger.info("%s: derived on val, tau_spread=%s", variable, tau)
    return derivation


def _corrected(
    suite: Suite, variable: str, entry: dict[str, Any], smoothing: Smoothing
) -> dict[str, FloatArray]:
    tau = entry["tau_spread"]
    result = _run(
        suite.masked,
        variable,
        suite.temporal[variable],
        multivariate=suite.multivariate[variable],
        smoothing=smoothing,
        weights=entry["weights"],
        residual_quantiles=tuple(entry["residual_quantiles"]),
        max_spread=NEVER if tau is None else tau,
        max_interval_width=NEVER if tau is None else entry["tau_width"],
    )
    parts = _parts(result)
    decided = result.decision.to_numpy() == Decision.AUTO_CORRECT.value
    parts["auto"] = (decided & companions_healthy(suite.cells, variable)).astype(np.float64)
    return parts


def score_test(test: list[Suite], derivation: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """The `test` table, cell by cell, with the val-derived gate applied through `correct`."""
    pooled: dict[CellKey, dict[str, list[FloatArray]]] = defaultdict(lambda: defaultdict(list))
    for suite in test:
        runs = {
            variable: {s: _corrected(suite, variable, derivation[variable], s) for s in Smoothing}
            for variable in MEASURED_VARIABLES
        }
        for key, rows in cell_rows(suite.labels, suite.masked["time"]).items():
            variable = key[0]
            two, one = runs[variable][Smoothing.TWO_SIDED], runs[variable][Smoothing.FORECAST_ONLY]
            columns = {
                "truth": suite.truth[variable],
                **suite.baselines[variable],
                "skyguard": two["fused"],
                "low": two["low"],
                "high": two["high"],
                "auto": two["auto"],
                "forecast_only": one["fused"],
                "low_fo": one["low"],
                "high_fo": one["high"],
            }
            for name, values in columns.items():
                pooled[key][name].append(values[rows])

    table: dict[str, Any] = {variable: {} for variable in MEASURED_VARIABLES}
    for (variable, fault, band), bucket in sorted(pooled.items()):
        joined = {name: np.concatenate(values) for name, values in bucket.items()}
        table[variable].setdefault(fault, {})[band] = cell_entry(joined)
    return table


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The section 13.4 correction benchmark.")
    parser.add_argument("--scenarios", default="benchmarks/scenarios")
    parser.add_argument("--raw", default="data/raw")
    parser.add_argument("--out", default="benchmarks/results")
    parser.add_argument("--data-manifest", default="data/MANIFEST.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)
    scenarios, raw_dir = Path(args.scenarios), Path(args.raw)
    val_dir, test_dir = scenarios / "val", scenarios / "test"
    if not val_dir.exists() or not test_dir.exists():
        print(f"bench-correction: no suites in {scenarios} - run 'make faultlab' first")
        return 1
    if not raw_dir.exists():
        print(f"bench-correction: no clean record in {raw_dir} - run 'make data' first")
        return 1
    stations = stations_in(test_dir)
    if not stations:
        print(f"bench-correction: no stations in {test_dir}")
        return 1

    val: list[Suite] = []
    test: list[Suite] = []
    probes: list[dict[str, Probe]] = []
    for station in stations:
        channel = TemporalChannel(random_state=BENCHMARK_SEED)
        channel.fit(bench_channels.features_for(raw_dir / f"{station}.parquet"))
        clean = on_regular_hourly_grid(pl.read_parquet(raw_dir / f"{station}.parquet"))
        models = {v: fit_multivariate(clean, v) for v in MEASURED_VARIABLES}
        val.append(load_suite(val_dir, raw_dir, station, channel, models))
        probes.append(load_probes(val[-1], channel, models))
        test.append(load_suite(test_dir, raw_dir, station, channel, models))
        logger.info("%s: Channel C and the regression fitted on the clean record", station)

    derivation = derive(val, probes)
    table = score_test(test, derivation)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="correction",
            roadmap_section="13.4",
            repo_root=_REPO_ROOT,
            data_manifest=Path(args.data_manifest),
            scoring_dir=test_dir,
            stations=stations,
            config_hash=_config_hash(),
            generated_at=finished_at,
            suites={
                "fit_source": bench_channels.FIT_SOURCE,
                "derivation_suite": "val",
                "scoring_suite": "test",
            },
        ),
        "protocol": {
            "adr": "ADR-0043",
            "derived_on": "val",
            "mode": "historical: ranked methods two-sided; forecast-only ensemble reported beside",
            "mask": "every labelled cell masked for every method; no variable masks all three",
            "ranking": "over common rows only - the rows every ranked method answered",
            "cells": "variable x fault type x severity band; summaries are means over cells",
            "health": "oracle from labels; gate figures are an upper bound on that condition",
            "interval_level": imp.INTERVAL_LEVEL,
        },
        "results": {"derivation": derivation, "table": table, "summary": summarise(table)},
    }
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-correction.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
