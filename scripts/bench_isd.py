"""§14.4's real-label evaluation -- NOAA's operational verdict against SkyGuard's.

    python scripts/bench_isd.py --scenarios benchmarks/scenarios --isd data/isd

§6.1 says source 2 "must not be skipped" and §14.4 calls it "the differentiating
move": the prepared answer to "your faults are synthetic, so how do you know it
works?". Every rule this runner follows is fixed in **ADR-0033**, written before the
first number existed.

**The shipping detector, not a re-derived one.** Channels and guard are fitted on
`data/raw`; the learned fusion is fitted on pooled `val` labels; the operating point
is chosen on ungated `val` scores and **held**; `lambda` is tuned on `val`. All of
that is copied from the guard runner deliberately, so this evaluates what ships.
Nothing is re-optimised against the ISD flags -- doing so would fit the detector to
the yardstick meant to judge it (ADR-0033 decision 4).

**Two row sets, deliberately different** (ADR-0033 decision 10). Features are built
on the complete hourly grid, because every lag and rolling window is defined by a
row's neighbours. The *comparison* is then restricted to rows carrying a NOAA
quality code: ISD is 3-hourly, so most hourly rows have no verdict at all, and a row
NOAA never examined is not a row NOAA called clean.

**Enrichment, not precision** (ADR-0033 decision 5). NOAA flags a tiny fraction of
rows; precision against a label set of that prevalence is near zero by arithmetic
whatever the detector does. The question that carries information is whether
SkyGuard's flags concentrate on the rows NOAA called suspect.

No number from this run belongs in a document except by generated copy (§14.6).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from collections.abc import Callable, Mapping
from dataclasses import asdict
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
from isd_format import FLAGGED_QUALITIES, quality_of  # noqa: E402

from app.engine.fusion import FIXED_CHANNELS, LearnedFusion, fixed_weight_fusion  # noqa: E402
from app.engine.guard import ExtremeEventGuard, damp  # noqa: E402
from app.eval.baselines import select_threshold  # noqa: E402
from app.eval.guard_tuning import DEFAULT_RECALL_RETENTION, LAMBDA_GRID, tune_lambda  # noqa: E402
from app.eval.harness import (  # noqa: E402
    BENCHMARK_SEED,
    flag_at,
    load_holdout,
    provenance,
    sha256_of,
    stations_in,
)
from app.eval.real_labels import (  # noqa: E402
    AUDIT_CELLS,
    any_positive,
    fisher_enrichment,
    sample_disagreements,
    source_agreement,
)
from app.schemas.common import EvidenceChannel  # noqa: E402

logger = logging.getLogger(__name__)

#: The learned fusion's channels follow the registry, not the enum: Channel F is in
#: the contract's vocabulary but unenabled (ADR-0089).
ALL_CHANNELS: tuple[EvidenceChannel, ...] = bench_channels.ENABLED_CHANNELS
VARIANTS: tuple[str, ...] = ("fixed", "learned")

#: NOAA's three per-observation verdicts, and the column each lives in.
QUALITY_COLUMNS: Mapping[str, str] = {
    "temperature": "temperature_quality",
    "dew_point": "dew_point_quality",
    "pressure": "pressure_quality",
}

#: §14.4 asks for "20-30" disagreements hand-classified. Taking the top of that
#: range costs the human nothing extra per row and leaves room for some sampled
#: rows to turn out unclassifiable.
#: <!-- threshold: §14.4's own sample size, an input, not a measurement -->
AUDIT_SAMPLE_PER_CELL = 30

#: How close two sources must be to count as the same observation. Instrument
#: resolution, not fitted: ISD stores temperature and dew point in tenths of a
#: degree and pressure in tenths of a hectopascal (ADR-0014 decision 2).
#: <!-- threshold: ISD's own storage resolution, an input, not a measurement -->
AGREEMENT_TOLERANCE: Mapping[str, float] = {
    "temperature": 0.1,
    "pressure": 0.1,
    "dew_point": 0.1,
}


def _config_hash() -> str:
    payload = json.dumps(
        {
            "variants": list(VARIANTS),
            "seed": BENCHMARK_SEED,
            "lambda_grid": list(LAMBDA_GRID),
            "recall_retention": DEFAULT_RECALL_RETENTION,
            "fit_source": bench_channels.FIT_SOURCE,
            "selection_suite": bench_channels.SELECTION_SUITE,
            "quality_columns": dict(QUALITY_COLUMNS),
            "audit_sample_per_cell": AUDIT_SAMPLE_PER_CELL,
            "agreement_tolerance": dict(AGREEMENT_TOLERANCE),
            "positive_rule": "any variable in {suspect, erroneous}",
            "judged_rule": "rows carrying at least one NOAA quality code",
            "threshold_rule": "held from the ungated val operating point (ADR-0033 decision 4)",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _flagged(code: str | None) -> bool:
    """NOAA called this observation suspect or erroneous.

    `quality_of` maps the raw character NOAA wrote onto its documented meaning
    (ADR-0014 decision 2). A missing code is an absent verdict, not a clean one.
    """
    if code is None:
        return False
    return quality_of(code) in FLAGGED_QUALITIES


def align_isd(isd: pl.DataFrame, times: pl.Series) -> pl.DataFrame:
    """NOAA's verdicts and observations, on the feature frame's hourly grid.

    A left join, so every scored row survives and rows NOAA never observed carry
    nulls throughout. Those rows leave the comparison via the `judged` mask rather
    than being silently treated as clean (ADR-0033 decision 10).
    """
    wanted = ["time", *QUALITY_COLUMNS.values(), *QUALITY_COLUMNS.keys()]
    available = [column for column in wanted if column in isd.columns]
    return pl.DataFrame({"time": times}).join(isd.select(available), on="time", how="left")


def masks_for(aligned: pl.DataFrame) -> tuple[dict[str, pl.Series], dict[str, pl.Series]]:
    """Per-variable `(judged, positive)` masks from NOAA's quality codes."""
    judged: dict[str, pl.Series] = {}
    positive: dict[str, pl.Series] = {}
    for variable, column in QUALITY_COLUMNS.items():
        if column in aligned.columns:
            codes = aligned[column]
        else:
            codes = pl.Series(column, [None] * aligned.height, dtype=pl.String)
        judged[variable] = codes.is_not_null().rename(variable)
        positive[variable] = pl.Series(
            variable, [_flagged(code) for code in codes.to_list()], dtype=pl.Boolean
        )
    return judged, positive


Scorer = Callable[[dict[EvidenceChannel, pl.Series]], pl.Series]


def fit_fusion(variant: str, val: bench_guard.SuiteScores) -> Scorer:
    """The fusion exactly as it ships, returned as something applicable elsewhere.

    `bench_guard.fuse` scores `val` and `test` and keeps the fitted object to
    itself. Here the fitted fusion has to be applied to a *third* record -- the
    real one -- so it is returned rather than consumed.
    """
    if variant == "fixed":
        return lambda scores: fixed_weight_fusion(scores, channels=FIXED_CHANNELS)

    pooled = {
        channel: pl.concat([scores[channel] for scores in val.scores]) for channel in ALL_CHANNELS
    }
    fusion = LearnedFusion(channels=ALL_CHANNELS)
    fusion.fit(pooled, pl.concat(val.truths))
    return fusion.score


def _column_or_nulls(frame: pl.DataFrame, name: str) -> pl.Series:
    if name in frame.columns:
        return frame[name].cast(pl.Float64).rename(name)
    return pl.Series(name, [None] * frame.height, dtype=pl.Float64)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="The section 14.4 real-label evaluation.")
    parser.add_argument("--scenarios", default="benchmarks/scenarios")
    parser.add_argument("--raw", default="data/raw")
    parser.add_argument("--isd", default="data/isd")
    parser.add_argument("--out", default="benchmarks/results")
    parser.add_argument("--data-manifest", default="data/MANIFEST.json")
    parser.add_argument("--isd-manifest", default="data/ISD_MANIFEST.json")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)

    scenarios = Path(args.scenarios)
    raw_dir = Path(args.raw)
    isd_dir = Path(args.isd)
    selection_dir = scenarios / bench_channels.SELECTION_SUITE
    if not selection_dir.exists():
        print(f"bench-isd: no {bench_channels.SELECTION_SUITE} suite in {scenarios}")
        return 1
    if not raw_dir.exists():
        print(f"bench-isd: no clean record in {raw_dir} - run 'make data' first")
        return 1
    if not isd_dir.exists():
        print(f"bench-isd: no real-label set in {isd_dir} - run 'make data-isd' first")
        return 1

    stations = stations_in(selection_dir)
    if not stations:
        print(f"bench-isd: no stations in {selection_dir}")
        return 1

    selection_holdout = load_holdout(selection_dir)
    logger.info("fitting every channel and the guard on the clean record in %s", raw_dir)
    fitted = bench_channels.fit_channels(raw_dir, stations)
    guards: dict[str, ExtremeEventGuard] = bench_guard.fit_guards(raw_dir, stations)

    logger.info("scoring %s to fix the operating point and lambda", selection_dir)
    val = bench_guard.score_suite(selection_dir, stations, fitted, guards)
    pooled_val_truth = pl.concat(val.truths)

    logger.info("scoring the real record in %s against %s", raw_dir, isd_dir)
    per_station: list[dict[str, Any]] = []
    excluded: dict[str, str] = {}
    for station in stations:
        isd_path = isd_dir / f"{station}.parquet"
        if not isd_path.exists():
            excluded[station] = "no ISD file"
            continue

        features = bench_channels.features_for(raw_dir / f"{station}.parquet")
        aligned = align_isd(pl.read_parquet(isd_path), features["time"])
        judged_per_variable, positive_per_variable = masks_for(aligned)

        judged = any_positive(judged_per_variable).rename("judged")
        positive = any_positive(positive_per_variable)
        if int(positive.sum()) == 0:
            excluded[station] = f"no NOAA flag in {int(judged.sum())} judged row(s)"
            continue

        per_station.append(
            {
                "station": station,
                "features": features,
                "aligned": aligned,
                "judged": judged,
                "positive": positive,
                "judged_per_variable": judged_per_variable,
                "positive_per_variable": positive_per_variable,
                "channel_scores": {
                    EvidenceChannel(spec.name): fitted[spec.name][station].score(features).score
                    for spec in bench_channels.CHANNELS
                },
                "gate": guards[station].gate(features),
            }
        )
    if not per_station:
        print("bench-isd: no station carries a NOAA flag - nothing to evaluate")
        return 1
    included = [str(part["station"]) for part in per_station]
    logger.info("contributing: %s; excluded: %s", ", ".join(included), excluded or "none")

    # The join is evidence, not an assumption (ADR-0033 decision 1). Reported per
    # station as well as pooled, because a pooled figure hides the case that
    # matters: a single station whose two sources are not the same observation at
    # all. Where that happens the premise of the join fails *for that station*, and
    # a reader must be able to see it without re-deriving it.
    pooled_agreement: dict[str, Any] = {}
    for variable, tolerance in sorted(AGREEMENT_TOLERANCE.items()):
        left = pl.concat([_column_or_nulls(part["features"], variable) for part in per_station])
        right = pl.concat([_column_or_nulls(part["aligned"], variable) for part in per_station])
        pooled_agreement[variable] = asdict(
            source_agreement(left, right, variable=variable, tolerance=tolerance)
        )
    agreement: dict[str, Any] = {
        "pooled": pooled_agreement,
        "by_station": {
            str(part["station"]): {
                variable: asdict(
                    source_agreement(
                        _column_or_nulls(part["features"], variable),
                        _column_or_nulls(part["aligned"], variable),
                        variable=variable,
                        tolerance=tolerance,
                    )
                )
                for variable, tolerance in sorted(AGREEMENT_TOLERANCE.items())
            }
            for part in per_station
        },
    }

    judged_mask = pl.concat([part["judged"] for part in per_station])
    pooled_positive = pl.concat([part["positive"] for part in per_station]).filter(judged_mask)

    results: dict[str, Any] = {}
    audit: dict[str, Any] = {}
    for variant in VARIANTS:
        scorer = fit_fusion(variant, val)
        val_fused = [scorer(scores) for scores in val.scores]
        threshold = select_threshold(pl.concat(val_fused), pooled_val_truth)
        choice = tune_lambda(
            val_fused,
            val.gates,
            val.truths,
            val.times,
            [selection_holdout.get(station, []) for station in stations],
        )
        logger.info(
            "%s: operating point %.6g held from val, lambda %.2f", variant, threshold, choice.lam
        )

        fused = [scorer(part["channel_scores"]) for part in per_station]
        damped = [
            damp(scores, part["gate"], lam=choice.lam)
            for scores, part in zip(fused, per_station, strict=True)
        ]

        variant_result: dict[str, Any] = {"threshold": threshold, "lambda": choice.lam}
        for gating, scored in (("ungated", fused), ("guarded", damped)):
            flags = [flag_at(scores, threshold) for scores in scored]
            pooled_flags = pl.concat(flags).filter(judged_mask)

            by_variable: dict[str, Any] = {}
            for variable in sorted(QUALITY_COLUMNS):
                variable_judged = pl.concat(
                    [part["judged_per_variable"][variable] for part in per_station]
                )
                by_variable[variable] = asdict(
                    fisher_enrichment(
                        pl.concat(flags).filter(variable_judged),
                        pl.concat(
                            [part["positive_per_variable"][variable] for part in per_station]
                        ).filter(variable_judged),
                    )
                )

            by_station: dict[str, Any] = {}
            for part, station_flags in zip(per_station, flags, strict=True):
                mask = part["judged"]
                by_station[str(part["station"])] = asdict(
                    fisher_enrichment(station_flags.filter(mask), part["positive"].filter(mask))
                )

            variant_result[gating] = {
                "pooled": asdict(fisher_enrichment(pooled_flags, pooled_positive)),
                "by_variable": by_variable,
                "by_station": by_station,
            }
        results[variant] = variant_result

        # §14.4's hand-audit sample, drawn from the shipping configuration.
        shipping_flags = [flag_at(scores, threshold) for scores in damped]
        audit_frame = pl.concat(
            [
                pl.DataFrame(
                    {
                        "station_id": [str(part["station"])] * part["features"].height,
                        "time": part["features"]["time"],
                        "flagged": station_flags,
                        "positive": part["positive"],
                        "judged": part["judged"],
                        "score": scores.cast(pl.Float64),
                        "temperature": _column_or_nulls(part["features"], "temperature"),
                        "pressure": _column_or_nulls(part["features"], "pressure"),
                        "humidity": _column_or_nulls(part["features"], "humidity"),
                    }
                )
                for part, station_flags, scores in zip(
                    per_station, shipping_flags, damped, strict=True
                )
            ]
        ).filter(pl.col("judged"))
        sample = sample_disagreements(
            audit_frame.drop("judged"), per_cell=AUDIT_SAMPLE_PER_CELL, seed=BENCHMARK_SEED
        )
        audit[variant] = {cell: sample[cell].to_dicts() for cell in AUDIT_CELLS}

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="isd",
            roadmap_section="14.4",
            repo_root=_REPO_ROOT,
            data_manifest=Path(args.data_manifest),
            scoring_dir=selection_dir,
            stations=included,
            config_hash=_config_hash(),
            generated_at=finished_at,
            suites={
                "fit_source": bench_channels.FIT_SOURCE,
                "selection_suite": bench_channels.SELECTION_SUITE,
                "scoring_suite": "data/raw joined to data/isd (real record, real labels)",
            },
            # This run never reads the sealed `test` suite, so it must not claim
            # its seal. What it does depend on is `val`, which fixes the operating
            # point and lambda -- so that is what the digest names.
            suite_digest=sha256_of(selection_dir / "MANIFEST.json"),
        ),
        "protocol": {
            "join": "NOAA quality flags joined onto data/raw by (station, time)",
            "positive_rule": "a row is positive if any variable is suspect or erroneous",
            "judged_rule": "only rows carrying at least one NOAA quality code are compared",
            "operating_point": "held from the ungated val choice; nothing re-optimised on ISD",
            "primary_metric": "enrichment = detection rate on positives / overall flag rate",
            "significance": "one-sided Fisher exact on the 2x2 table, in exact integers",
            "fitted_on_the_scored_record": True,
            "fitted_on_the_scored_record_note": (
                "channels are fitted on data/raw and scored on data/raw; this can only "
                "suppress enrichment, never manufacture it, so these are a lower bound"
            ),
            "external": "an independent verdict on our observations, not an independent dataset",
            "audit_sample_per_cell": AUDIT_SAMPLE_PER_CELL,
        },
        "label_set": {
            "isd_manifest_sha256": sha256_of(Path(args.isd_manifest)),
            "stations_included": included,
            "stations_excluded": excluded,
            "rows_scored": int(sum(int(part["features"].height) for part in per_station)),
            "rows_judged": int(judged_mask.sum()),
            "rows_positive": int(pooled_positive.sum()),
            "positives_by_variable": {
                variable: int(
                    pl.concat(
                        [
                            part["positive_per_variable"][variable].filter(
                                part["judged_per_variable"][variable]
                            )
                            for part in per_station
                        ]
                    ).sum()
                )
                for variable in sorted(QUALITY_COLUMNS)
            },
        },
        "source_agreement": agreement,
        "results": results,
        "audit_sample": audit,
    }
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-isd.json"
    destination.write_text(
        json.dumps(payload, indent=2, default=str) + "\n", encoding="utf-8", newline="\n"
    )
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
