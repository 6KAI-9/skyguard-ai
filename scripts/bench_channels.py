"""Benchmark each §10.5 evidence channel individually, and write its results JSON.

    python scripts/bench_channels.py --scenarios benchmarks/scenarios --out benchmarks/results

§17.2's P4 exit gate is "`pytest tests/unit/channels -q` · **each channel
benchmarked individually**". This is the second half. It exists now, with one
channel implemented rather than five, for the reason P3 already paid for: build
the harness before the models, because you cannot tell whether a channel helps
without it. Every channel that follows is then measured as it lands instead of
five unmeasured channels arriving together.

**Three suites, three jobs, and a fourth source for the fit.** The ladder needed
only two roles -- choose the operating point on `val`, apply it to `test` -- and
that rule is unchanged here (§9.3, ADR-0018 §1). Channels add a third step the
rungs never had: they are *fitted* before they can score, because a bounded score
needs a normalising scale and §10.4/§10.5 say that scale comes from clean data,
per station.

The fit reads **`data/raw/` -- the un-injected record FaultLab builds the suites
from** -- and not the clean rows of a scenario suite. That distinction matters and
is not fussiness. Dropping faulted rows from an injected suite leaves rows that
are individually clean but whose *rolling windows still span the injected
neighbours*, so the fitted median, MAD and percentile are all quietly shifted by
the faults they exist to reveal. The raw record has no injection anywhere, so the
windows are clean too.

**The optimism this leaves, stated rather than hidden.** `data/raw/` covers the
same period as the scenarios, so the fit sees the true clean distribution of the
very stretch being scored. In deployment a channel would be fitted on historical
data that itself contained undetected faults, so the reference here is cleaner
than reality would supply. This is what §10.5 asks for ("fitted per station on
clean data"), but it is optimism, it belongs in the results discussion, and it is
recorded in the results file as `fit_source` rather than left to be inferred.

**No number from this run belongs in any document** except by generated copy from
`benchmarks/results/` (§14.6).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Any

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.engine.channels.base import Channel  # noqa: E402
from app.engine.channels.coherence import CoherenceChannel  # noqa: E402
from app.engine.channels.isolation import IsolationChannel  # noqa: E402
from app.engine.channels.persistence import PersistenceChannel  # noqa: E402
from app.engine.channels.reanalysis import ReanalysisChannel  # noqa: E402
from app.engine.channels.statistical import StatisticalChannel  # noqa: E402
from app.engine.channels.temporal import TemporalChannel  # noqa: E402
from app.engine.features import build_features, with_reanalysis  # noqa: E402
from app.eval.baselines import select_threshold  # noqa: E402
from app.eval.harness import (  # noqa: E402
    BENCHMARK_SEED,
    evaluate,
    load_holdout,
    on_regular_hourly_grid,
    provenance,
    stations_in,
)
from app.eval.metrics import faulted_row_mask  # noqa: E402
from app.schemas.common import EvidenceChannel  # noqa: E402

logger = logging.getLogger(__name__)

#: Where the clean fit comes from. Named in the results file, because "fitted on
#: clean data" is ambiguous until you say which clean data.
FIT_SOURCE = "data/raw (un-injected record)"

#: Thresholds are chosen here and applied there. Never the other way round.
SELECTION_SUITE = "val"
SCORING_SUITE = "test"


@dataclass(frozen=True)
class ChannelSpec:
    """One channel, its human label, and how to make a fresh one per station."""

    name: str
    label: str
    factory: Callable[[], Channel]


#: All five §10.4/§10.5 channels, each benchmarked on its own. Adding or removing
#: one changes `config_hash`, which is the point.
#:
#: Every channel with a stochastic estimator is built under `BENCHMARK_SEED` --
#: the seed the results file records and the ladder's Isolation Forest rung runs
#: under. A factory left at its default would fit under a different seed from the
#: one the provenance block names, and changing the recorded seed would move no
#: number at all.
CHANNELS: tuple[ChannelSpec, ...] = (
    ChannelSpec(
        name="statistical",
        label="Channel A - statistical: modified z, IQR fence, climatology (10.5)",
        factory=StatisticalChannel,
    ),
    ChannelSpec(
        name="coherence",
        label="Channel D - coherence: supersaturation, |delta e|, robust Mahalanobis (10.4)",
        factory=partial(CoherenceChannel, random_state=BENCHMARK_SEED),
    ),
    ChannelSpec(
        name="persistence",
        label="Channel E - persistence: repeats, variance collapse, missing runs, CUSUM (10.5)",
        factory=PersistenceChannel,
    ),
    ChannelSpec(
        name="isolation",
        label="Channel B - isolation forest on the clean feature matrix, ranked (10.5)",
        factory=partial(IsolationChannel, random_state=BENCHMARK_SEED),
    ),
    ChannelSpec(
        name="temporal",
        label="Channel C - temporal residual: cross-fitted LightGBM per variable, sigma_r (10.5)",
        factory=partial(TemporalChannel, random_state=BENCHMARK_SEED),
    ),
)

#: Built, tested and measured, but not enabled: §10.6's "documented, tested, unenabled
#: path". Channel F cleared ADR-0088 §4's detection criterion and failed its false-alarm
#: bound (ADR-0089). Moving it back into `CHANNELS` is a new pre-registered decision.
UNENABLED: tuple[ChannelSpec, ...] = (
    ChannelSpec(
        name="reanalysis",
        label="Channel F - pressure against ERA5 reanalysis, de-biased trailing day (10.6)",
        factory=ReanalysisChannel,
    ),
)

#: The channels every learned fusion is built over: the registry, not the enum. The
#: enum names every channel the contract knows; only these are fitted and fused.
ENABLED_CHANNELS: tuple[EvidenceChannel, ...] = tuple(
    EvidenceChannel(spec.name) for spec in CHANNELS
)


def _config_hash() -> str:
    """A digest over the run's own definition.

    Changing which channels run, which suite plays which role, or where the fit
    comes from changes the table. The hash makes that visible in the results file
    rather than only in a diff.
    """
    payload = json.dumps(
        {
            "channels": [spec.name for spec in CHANNELS],
            "seed": BENCHMARK_SEED,
            "fit_source": FIT_SOURCE,
            "selection_suite": SELECTION_SUITE,
            "scoring_suite": SCORING_SUITE,
            "threshold_rule": "maximise F1 on the selection suite",
        },
        sort_keys=True,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def features_for(parquet: Path) -> pl.DataFrame:
    """The whole §10.3 feature library for one station's record.

    Built on the **complete** hourly grid, which is why the reindex happens here
    rather than being assumed: one of the nine vendored stations is short a few
    dozen hours and the suites inherit the gap. Nothing is filtered before this
    call either -- every lag, rolling window and tendency is defined by the row's
    neighbours, so removing or skipping a row would silently change the meaning
    of every feature after it.

    The ERA5 reference (ADR-0088) is joined last, by time: a column only Channel
    F reads, so every other channel sees exactly the frame it saw before.
    """
    observations = on_regular_hourly_grid(pl.read_parquet(parquet))
    station = observations["station_id"].drop_nulls()[0]
    reference = reference_for(station) if reference_needed() else None
    return with_reanalysis(build_features(observations), reference)


#: ADR-0088: ERA5 references, vendored by `make data-era5`.
REFERENCE_DIR = Path("data/era5")

#: Channels that read a reference column. While none is enabled (ADR-0089), nothing
#: needs `data/era5/`: the column is joined as nulls and no bundle carries it.
REFERENCE_READERS: frozenset[str] = frozenset({"reanalysis"})


def reference_needed() -> bool:
    """Whether an enabled channel reads the ERA5 reference."""
    return any(spec.name in REFERENCE_READERS for spec in CHANNELS)


def reference_for(station_id: str) -> pl.DataFrame:
    """One station's vendored ERA5 pressure; refused rather than scored without."""
    path = REFERENCE_DIR / f"{station_id}.parquet"
    if not path.exists():
        raise FileNotFoundError(f"no ERA5 reference at {path}; run 'make data-era5'")
    return pl.read_parquet(path)


def fit_channels(raw_dir: Path, stations: list[str]) -> dict[str, dict[str, Channel]]:
    """One fitted channel per (channel, station), fitted on the clean record.

    Built station by station so only one feature frame is resident at a time: a
    four-year hourly record carries a couple of hundred columns, and holding nine
    of them at once is gigabytes for no reason.
    """
    fitted: dict[str, dict[str, Channel]] = {spec.name: {} for spec in CHANNELS}
    for station in stations:
        clean = features_for(raw_dir / f"{station}.parquet")
        for spec in CHANNELS:
            channel = spec.factory()
            channel.fit(clean)
            fitted[spec.name][station] = channel
        logger.info("fitted %d channel(s) on the clean record for %s", len(CHANNELS), station)
    return fitted


def score_suite(
    suite_dir: Path,
    stations: list[str],
    fitted: dict[str, dict[str, Channel]],
) -> tuple[dict[str, list[pl.Series]], list[pl.Series], list[pl.DataFrame], list[pl.Series]]:
    """Score one suite with every channel, one station's features at a time."""
    scores: dict[str, list[pl.Series]] = {spec.name: [] for spec in CHANNELS}
    truths: list[pl.Series] = []
    labels_per_station: list[pl.DataFrame] = []
    times_per_station: list[pl.Series] = []

    for station in stations:
        features = features_for(suite_dir / f"{station}.parquet")
        labels = pl.read_parquet(suite_dir / f"{station}.labels.parquet")
        times = features["time"]

        for spec in CHANNELS:
            scores[spec.name].append(fitted[spec.name][station].score(features).score)

        truths.append(faulted_row_mask(times, labels))
        labels_per_station.append(labels)
        times_per_station.append(times)

    return scores, truths, labels_per_station, times_per_station


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Benchmark each section 10.5 channel.")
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
    selection_dir = scenarios / SELECTION_SUITE
    scoring_dir = scenarios / SCORING_SUITE
    if not selection_dir.exists() or not scoring_dir.exists():
        print(f"bench-channels: no suites in {scenarios} - run 'make faultlab' first")
        return 1
    if not raw_dir.exists():
        print(f"bench-channels: no clean record in {raw_dir} - run 'make data' first")
        return 1

    stations = stations_in(scoring_dir)
    if not stations:
        print(f"bench-channels: no stations in {scoring_dir}")
        return 1

    holdout = load_holdout(scoring_dir)

    logger.info("fitting on the clean record in %s", raw_dir)
    fitted = fit_channels(raw_dir, stations)

    logger.info("scoring %s to choose each operating point", SELECTION_SUITE)
    val_scores, val_truths, _, _ = score_suite(selection_dir, stations, fitted)
    pooled_val_truth = pl.concat(val_truths)
    thresholds = {
        spec.name: select_threshold(pl.concat(val_scores[spec.name]), pooled_val_truth)
        for spec in CHANNELS
    }

    logger.info("scoring %s at the operating points chosen on %s", SCORING_SUITE, SELECTION_SUITE)
    scores, truths, labels, times = score_suite(scoring_dir, stations, fitted)

    rows: dict[str, Any] = {}
    for spec in CHANNELS:
        threshold = thresholds[spec.name]
        logger.info("%s: scoring %s at threshold %.6g", spec.name, SCORING_SUITE, threshold)
        rows[spec.name] = {
            "label": spec.label,
            **evaluate(scores[spec.name], truths, labels, times, holdout, stations, threshold),
        }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    finished_at = dt.datetime.now(dt.UTC)
    payload = {
        **provenance(
            kind="evidence-channels",
            roadmap_section="10.5",
            repo_root=_REPO_ROOT,
            data_manifest=Path(args.data_manifest),
            scoring_dir=scoring_dir,
            stations=stations,
            config_hash=_config_hash(),
            generated_at=finished_at,
            suites={
                "fit_source": FIT_SOURCE,
                "selection_suite": SELECTION_SUITE,
                "scoring_suite": SCORING_SUITE,
            },
        ),
        "results": rows,
    }

    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-channels.json"
    destination.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    logger.info("wrote %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
