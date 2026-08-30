"""§6.1 acquisition — vendors real Indian station observations to `data/raw/`.

Implements the top of the §6.1 source ladder: Meteostat (free, no key,
hourly, non-commercial licence) as the primary source, with the synthetic
generator (§6.4) as the mandatory fallback per §1.1 — never block the build
on network availability.

The station registry (`STATIONS`) was built by querying Meteostat's own
station database against known city coordinates and verifying each returned
station's name and elevation, not by typing WMO numbers from memory (§1.1:
never hardcode an expected value copied from a possibly-wrong source — the
same discipline applied here to *identifiers*, not just numbers). Three
climate-relevant candidates researched for this registry — Jodhpur (Thar
desert), Shimla (Himalayan town), and Guwahati (extreme monsoon rainfall,
Northeast) — were found to have no real-observation hourly coverage on
Meteostat's blended network (`dwd_mosmix`) for the target period; their only
multi-year hourly option was `metno_forecast`, which is **model output, not
station observations**, and using it here would misrepresent a "real vendored
dataset" as something it is not. They are deliberately excluded rather than
silently backfilled with model data; `docs/DATASET_CARD.md` records this gap.

Usage::

    python scripts/data_acquisition.py --out-dir data/raw --start 2021-01-01 \\
        --end 2024-12-31 --manifest data/MANIFEST.json

Exit code 0 on success. §1.1: every station that could not be fetched live
falls back to the synthetic generator, loudly logged, never silently.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import logging
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

import pandas as pd
import polars as pl

# `scripts/` is on pythonpath for tests; for direct invocation the backend
# must be importable too, since the fallback path calls the engine's generator.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from app.engine.simulator.generator import generate_series  # noqa: E402

logger = logging.getLogger(__name__)

__all__ = [
    "STATIONS",
    "ManifestEntry",
    "StationSpec",
    "fetch_meteostat_hourly",
    "fetch_station_series",
    "read_manifest",
    "to_canonical_frame",
    "verify_manifest",
    "write_manifest",
]


@dataclass(frozen=True, slots=True)
class StationSpec:
    """One station in the acquisition registry."""

    station_id: str  # internal AWS-### (§6.5)
    meteostat_id: str  # external Meteostat/WMO identifier
    name: str
    latitude: float
    longitude: float
    elevation_m: int
    climate_zone: str


#: Discovered via `meteostat.stations.nearby()` against each city's known
#: coordinates and confirmed via `meteostat.stations.meta()` (name, elevation,
#: distance to the queried point) — see the module docstring for how and why.
#: Every station has >= 82% hourly completeness on the blended `dwd_mosmix`
#: provider from 2018-01-28 onward (checked via `meteostat.stations.
#: inventory()`), i.e. real station-derived observations, not model output.
STATIONS: tuple[StationSpec, ...] = (
    StationSpec(
        "AWS-001", "42181", "New Delhi / Palam", 28.5665, 77.1031, 220, "continental plains"
    ),
    StationSpec(
        "AWS-002", "43003", "Bombay / Santacruz", 19.0887, 72.8679, 8, "coastal humid, monsoon"
    ),
    StationSpec(
        "AWS-003",
        "43279",
        "Madras / Minambakkam",
        12.9941,
        80.1709,
        10,
        "coastal, tropical wet-dry",
    ),
    StationSpec(
        "AWS-004", "42809", "Calcutta / Dum Dum", 22.6547, 88.4467, 4, "humid subtropical, monsoon"
    ),
    StationSpec(
        "AWS-005",
        "43296",
        "Bangalore / Hindustan Airport",
        12.9500,
        77.6683,
        888,
        "tropical plateau",
    ),
    StationSpec(
        "AWS-006", "42867", "Nagpur Sonegaon", 21.0922, 79.0472, 308, "central India, semi-arid"
    ),
    StationSpec(
        "AWS-007", "43371", "Thiruvananthapuram", 8.4821, 76.9200, 60, "equatorial coastal humid"
    ),
    StationSpec(
        "AWS-008", "42042", "Srinagar", 33.9871, 74.7742, 1664, "high-altitude, cold continental"
    ),
    StationSpec("AWS-009", "42647", "Ahmadabad", 23.0672, 72.6347, 55, "arid western plains"),
)

#: Meteostat's own returned column names -> this project's canonical schema
#: (§2's three measured variables; units already match §6.5 — degC, hPa, %RH
#: — so no conversion, only renaming).
_COLUMN_MAP = {"temp": "temperature", "pres": "pressure", "rhum": "humidity"}


def to_canonical_frame(raw: pd.DataFrame, *, station_id: str) -> pl.DataFrame:
    """Convert Meteostat's pandas shape to this project's canonical schema.

    Args:
        raw: The frame `meteostat.hourly(...).fetch()` returns — a tz-naive
            `DatetimeIndex` named "time" (documented UTC when the query's
            `timezone` argument is left at its default of ``None``), plus
            `temp`/`pres`/`rhum` among other unused columns.
        station_id: The internal `AWS-###` identifier to stamp onto every row.

    Returns:
        A `polars.DataFrame` with exactly `station_id`, `time` (UTC,
        timezone-aware), `temperature`, `pressure`, `humidity` — nulls
        preserved as nulls, not coerced into a sentinel.
    """
    selected = raw[["temp", "pres", "rhum"]].rename(columns=_COLUMN_MAP)
    df = pl.from_pandas(selected.reset_index())
    df = df.with_columns(
        pl.col("time").dt.replace_time_zone("UTC"),
        pl.lit(station_id).alias("station_id"),
        pl.col("humidity").cast(pl.Float64),
    )
    return df.select("station_id", "time", "temperature", "pressure", "humidity")


def fetch_meteostat_hourly(meteostat_id: str, start: dt.date, end: dt.date) -> pl.DataFrame:
    """Fetch one station's hourly series from Meteostat and canonicalise it.

    A thin I/O wrapper — kept separate from `to_canonical_frame` (pure) so the
    conversion logic is unit-testable without a network call, and so
    `fetch_station_series` can inject a fake in its own tests.
    """
    import meteostat as ms

    ts = ms.hourly(
        meteostat_id,
        dt.datetime.combine(start, dt.time.min),
        dt.datetime.combine(end, dt.time(23, 0)),
        parameters=[ms.Parameter.TEMP, ms.Parameter.RHUM, ms.Parameter.PRES],
    )
    raw = ts.fetch()
    return to_canonical_frame(raw, station_id=meteostat_id)


def fetch_station_series(
    station: StationSpec,
    *,
    start: dt.date,
    end: dt.date,
    seed: int,
    fetch_fn: Callable[[str, dt.date, dt.date], pl.DataFrame] = fetch_meteostat_hourly,
) -> tuple[pl.DataFrame, str]:
    """Fetch one station's series, falling back to the synthetic generator.

    §1.1: never block the build on network availability. Any exception from
    ``fetch_fn`` — connection failure, timeout, a Meteostat-side error — is
    caught and answered with `generate_series` instead, logged loudly at
    WARNING so the fallback can never pass unnoticed as if it were real data.

    Args:
        station: Which station to fetch.
        start: First day of the requested span, inclusive.
        end: Last day of the requested span, inclusive.
        seed: Deterministic seed for the fallback generator, if needed.
        fetch_fn: The live-fetch function to call, injectable for testing.

    Returns:
        A tuple of the canonical `polars.DataFrame` (with `station_id` reset
        to the internal `AWS-###` id, even on the live path, which returns the
        external id) and a source label, either ``"meteostat"`` or
        ``"synthetic-fallback"``.
    """
    try:
        df = fetch_fn(station.meteostat_id, start, end)
        df = df.with_columns(pl.lit(station.station_id).alias("station_id"))
        return df, "meteostat"
    except Exception:
        logger.warning(
            "acquisition fallback: live fetch failed for station %s (%s) — "
            "generating a synthetic series instead. This is NOT real data.",
            station.station_id,
            station.name,
        )
        days = (end - start).days + 1
        generator_start = dt.datetime.combine(start, dt.time.min, tzinfo=dt.UTC)
        df = generate_series(station.station_id, days=days, seed=seed, start=generator_start)
        return df, "synthetic-fallback"


# --------------------------------------------------------------------------
# The manifest (§6.3): paths + SHA-256 + row counts + source + retrieval
# timestamp. Committed; `data/raw/` itself is gitignored.
# --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ManifestEntry:
    path: str  # relative to the manifest's own directory
    sha256: str
    row_count: int
    source: str  # "meteostat" or "synthetic-fallback"
    station_id: str
    retrieved_at: dt.datetime


def _sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_manifest(entries: list[ManifestEntry], manifest_path: Path) -> None:
    """Write `entries` to `manifest_path` as JSON, sorted by `station_id` so
    the file diffs cleanly regardless of fetch order.
    """
    ordered = sorted(entries, key=lambda e: e.station_id)
    payload = [{**asdict(e), "retrieved_at": e.retrieved_at.isoformat()} for e in ordered]
    manifest_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_manifest(manifest_path: Path) -> list[ManifestEntry]:
    payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    return [
        ManifestEntry(**{**row, "retrieved_at": dt.datetime.fromisoformat(row["retrieved_at"])})
        for row in payload
    ]


def is_up_to_date(station_id: str, path: Path, prior_entries: dict[str, ManifestEntry]) -> bool:
    """Whether `path` already holds exactly what `prior_entries` last recorded
    for `station_id` — the check that makes `make data` idempotent (§6.3).

    Args:
        station_id: The internal station id being considered.
        path: Where that station's Parquet file would live.
        prior_entries: The previous manifest's entries, keyed by
            `station_id` (as read at the start of a `make data` run, before
            this run overwrites anything).

    Returns:
        ``True`` only if the file exists and its current SHA-256 matches the
        prior entry's — a missing file, a missing prior entry, or a changed
        file all mean "fetch again".

    **Known limitation:** the manifest does not record the `--start`/`--end`
    span a station was fetched for, so this cannot detect "the file is
    checksum-valid but was fetched for a different date range than this run
    is asking for." §6.3 states the idempotency criterion as checksum
    matching, and the Makefile's `DATA_START`/`DATA_END` are fixed constants,
    so the gap is dormant under the one invocation path this project actually
    uses. It would matter for a manually-invoked `data_acquisition.py` run
    with different `--start`/`--end` values against an existing `data/raw/`.
    """
    prior = prior_entries.get(station_id)
    if prior is None or not path.exists():
        return False
    return _sha256_of(path) == prior.sha256


def verify_manifest(manifest_path: Path, data_dir: Path) -> list[str]:
    """Recompute SHA-256 for every manifest entry against `data_dir` (§6.3).

    Returns:
        A list of human-readable mismatch descriptions — empty if every entry
        matches. A missing file is reported the same way a changed one is:
        both mean the manifest no longer describes what is on disk.
    """
    mismatches: list[str] = []
    for entry in read_manifest(manifest_path):
        candidate = data_dir / entry.path
        if not candidate.exists():
            mismatches.append(f"{entry.station_id}: {candidate} is missing")
            continue
        actual = _sha256_of(candidate)
        if actual != entry.sha256:
            mismatches.append(
                f"{entry.station_id}: {candidate} sha256 mismatch "
                f"(manifest {entry.sha256[:12]}..., actual {actual[:12]}...)"
            )
    return mismatches


# --------------------------------------------------------------------------
# CLI — `make data`
# --------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Vendor Indian AWS station data (ROADMAP §6.1).")
    parser.add_argument(
        "--out-dir", required=True, help="Directory to write per-station Parquet to."
    )
    parser.add_argument("--manifest", required=True, help="Path to write MANIFEST.json to.")
    parser.add_argument("--start", required=True, help="Start date, YYYY-MM-DD.")
    parser.add_argument("--end", required=True, help="End date, YYYY-MM-DD, inclusive.")
    parser.add_argument("--seed", type=int, default=0, help="Fallback-generator seed.")
    return parser


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    args = build_arg_parser().parse_args(argv)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.end)

    manifest_path = Path(args.manifest)
    prior_entries: dict[str, ManifestEntry] = {}
    if manifest_path.exists():
        prior_entries = {e.station_id: e for e in read_manifest(manifest_path)}

    entries: list[ManifestEntry] = []
    retrieved_at = dt.datetime.now(dt.UTC)
    fallback_count = 0
    skipped_count = 0

    for station in STATIONS:
        filename = f"{station.station_id}.parquet"
        path = out_dir / filename

        if is_up_to_date(station.station_id, path, prior_entries):
            skipped_count += 1
            entries.append(prior_entries[station.station_id])
            logger.info("%s: up to date, skipping fetch (%s)", station.station_id, path)
            continue

        df, source = fetch_station_series(station, start=start, end=end, seed=args.seed)
        if source == "synthetic-fallback":
            fallback_count += 1
        df.write_parquet(path)
        entries.append(
            ManifestEntry(
                path=filename,
                sha256=_sha256_of(path),
                row_count=df.height,
                source=source,
                station_id=station.station_id,
                retrieved_at=retrieved_at,
            )
        )
        logger.info("%s: %s rows from %s -> %s", station.station_id, df.height, source, path)

    write_manifest(entries, manifest_path)
    logger.info(
        "acquisition complete: %d stations, %d skipped (already up to date), "
        "%d fell back to the synthetic generator",
        len(entries),
        skipped_count,
        fallback_count,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
