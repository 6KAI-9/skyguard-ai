"""ADR-0084: detection of an isolated calibration offset by the shipped system.

    python scripts/bench_offsets.py --raw data/raw --model-dir models/current \
        --out benchmarks/results --data-manifest data/MANIFEST.json

Pre-registered before this file existed; the protocol is ADR-0084 and the
arithmetic is `app.eval.isolated_offsets`. This runner only composes: for each
station, variable, band and seeded onset it injects §9.1's offset into a private
copy of the clean record, scores the week after onset through
`services.inference.detect` -- the serving path, with its station history -- and
scores the same window unfaulted as the chance control.

Only a slice around each onset is scored. That is exact, not an approximation:
`detect` seeds the slice's climatology from the bundle's history strictly before
it (ADR-0083 §1), and `CONTEXT_HOURS` covers every rolling window and lag, so the
slice's last `HORIZON_HOURS` rows score as they would inside the whole record.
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

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.eval.harness import on_regular_hourly_grid, provenance  # noqa: E402
from app.eval.isolated_offsets import (  # noqa: E402
    HORIZON_HOURS,
    MINIMUM_HISTORY_HOURS,
    ONSETS_PER_CELL,
    SEED,
    OffsetEvent,
    choose_onsets,
    first_flag_within,
    summarise,
)
from app.faultlab.injectors import FaultWindow, duration_for  # noqa: E402
from app.faultlab.injectors import inject as inject_fault  # noqa: E402
from app.schemas.common import FaultType, SeverityBand, Variable  # noqa: E402
from app.services.inference import detect  # noqa: E402
from app.services.ingest import CONTEXT_HOURS  # noqa: E402
from app.services.registry import ModelBundle, load_bundle  # noqa: E402

logger = logging.getLogger("bench_offsets")

VARIABLES = (Variable.TEMPERATURE, Variable.PRESSURE, Variable.HUMIDITY)


def _config_hash() -> str:
    config = {
        "horizon_hours": HORIZON_HOURS,
        "minimum_history_hours": MINIMUM_HISTORY_HOURS,
        "onsets_per_cell": ONSETS_PER_CELL,
        "seed": SEED,
        "context_hours": CONTEXT_HOURS,
    }
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def _flags(frame: pl.DataFrame, station: str, bundle: ModelBundle) -> list[bool]:
    return [row.flagged for row in detect(frame, station_id=station, bundle=bundle)]


def score_station(station: str, record: pl.DataFrame, bundle: ModelBundle) -> list[OffsetEvent]:
    """Every pre-registered offset at one station, each in its own copy of the record."""
    events: list[OffsetEvent] = []
    chance: dict[int, bool] = {}
    for cell, (variable, band) in enumerate(
        (variable, band) for variable in VARIABLES for band in SeverityBand
    ):
        # One seed per cell, derived arithmetically so the onsets never depend
        # on Python's per-process string hashing.
        for onset in choose_onsets(record.height, count=ONSETS_PER_CELL, seed=SEED * 100 + cell):
            window = record.slice(onset - CONTEXT_HOURS, CONTEXT_HOURS + HORIZON_HOURS)
            start = record["time"][onset]
            faulted = inject_fault(
                window,
                fault_type=FaultType.CALIBRATION_OFFSET,
                variable=variable,
                severity=band,
                window=FaultWindow(
                    start=start,
                    end=start + duration_for(FaultType.CALIBRATION_OFFSET, band),
                ),
                sigma_r=bundle.scales[station][variable.value],
                seed=SEED,
            ).frame
            delay = first_flag_within(
                _flags(faulted, station, bundle), onset=CONTEXT_HOURS, horizon=HORIZON_HOURS
            )
            if onset not in chance:
                chance[onset] = (
                    first_flag_within(
                        _flags(window, station, bundle),
                        onset=CONTEXT_HOURS,
                        horizon=HORIZON_HOURS,
                    )
                    is not None
                )
            events.append(
                OffsetEvent(
                    station=station,
                    variable=variable.value,
                    band=band.value,
                    onset=onset,
                    delay=delay,
                    chance_hit=chance[onset],
                )
            )
        logger.info("%s: %s %s scored", station, variable.value, band.value)
    return events


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", default="data/raw")
    parser.add_argument("--model-dir", default="models/current")
    parser.add_argument("--out", default="benchmarks/results")
    parser.add_argument("--data-manifest", default="data/MANIFEST.json")
    parser.add_argument("--stations", nargs="*", help="default: every station the bundle holds")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)

    raw_dir = Path(args.raw)
    bundle = load_bundle(Path(args.model_dir))
    stations = args.stations or sorted(bundle.stations)
    missing = [s for s in stations if not (raw_dir / f"{s}.parquet").exists()]
    if missing:
        print(f"bench-offsets: no clean record for {missing} in {raw_dir} - run 'make data'")
        return 1

    events: list[OffsetEvent] = []
    for station in stations:
        record = on_regular_hourly_grid(pl.read_parquet(raw_dir / f"{station}.parquet"))
        events.extend(score_station(station, record, bundle))

    finished_at = dt.datetime.now(dt.UTC)
    result = {
        **provenance(
            kind="isolated_offsets",
            roadmap_section="14.3",
            repo_root=_REPO_ROOT,
            data_manifest=Path(args.data_manifest),
            scoring_dir=raw_dir,
            stations=stations,
            config_hash=_config_hash(),
            generated_at=finished_at,
            suites={"fit_source": "data/raw", "scoring_source": "data/raw, one copy per event"},
            # Not a sealed suite: every series here is built in this run from the
            # clean record, so a seal digest would describe data it never read.
            suite_digest="none: unsealed clean record (ADR-0084)",
        ),
        "protocol": "ADR-0084",
        "model_version": bundle.version,
        "threshold": bundle.threshold,
        "horizon_hours": HORIZON_HOURS,
        "results": summarise(events),
        "events": [asdict(event) for event in events],
    }

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    destination = out_dir / f"{finished_at.strftime('%Y%m%dT%H%M%SZ')}-isolated_offsets.json"
    # LF explicitly: on Windows the default is CRLF, which the mixed-line-ending
    # hook rejects when the results file is committed.
    destination.write_text(
        json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8", newline="\n"
    )
    logger.info("wrote %s (%d events)", destination, len(events))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
