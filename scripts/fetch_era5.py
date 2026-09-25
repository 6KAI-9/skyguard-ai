"""Fetch and vendor ERA5 mean-sea-level pressure at each station (ADR-0088 §1).

Usage::

    uv run python scripts/fetch_era5.py            # fetch what is missing, write the manifest
    uv run python scripts/fetch_era5.py --verify   # checksums against data/ERA5_MANIFEST.json

Source 3 of §6.1: Open-Meteo's archive API, `models=era5`, no key. Development time only —
the demo never fetches (ADR-0086); the served bundle carries the reference.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

import polars as pl

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT / "backend"))

from data_acquisition import STATIONS, StationSpec  # noqa: E402

ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
START, END = dt.date(2021, 1, 1), dt.date(2024, 12, 31)
ERA5_DIR = Path("data/era5")
MANIFEST = Path("data/ERA5_MANIFEST.json")
RAW_DIR = Path("data/raw")
LICENCE = "ERA5 (Copernicus C3S) via Open-Meteo, CC BY 4.0 - cite Hersbach et al. (2020) and open-meteo.com"
NEAR_IDENTICAL_HPA = 0.05


def build_url(spec: StationSpec, start: dt.date, end: dt.date) -> str:
    query = {
        "latitude": spec.latitude,
        "longitude": spec.longitude,
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "hourly": "pressure_msl",
        "models": "era5",
        "timezone": "GMT",
    }
    return f"{ARCHIVE}?{urllib.parse.urlencode(query)}"


def parse_archive(payload: dict[str, Any]) -> pl.DataFrame:
    unit = payload["hourly_units"]["pressure_msl"]
    if unit != "hPa":
        raise ValueError(f"expected pressure_msl in hPa, got {unit!r}")
    hourly = payload["hourly"]
    return pl.DataFrame(
        {
            "time": [dt.datetime.fromisoformat(t).replace(tzinfo=dt.UTC) for t in hourly["time"]],
            "era5_pressure_msl": hourly["pressure_msl"],
        },
        schema={"time": pl.Datetime("us", "UTC"), "era5_pressure_msl": pl.Float64},
    )


def agreement(station: pl.DataFrame, reference: pl.DataFrame) -> dict[str, float]:
    """Station minus ERA5 on shared rows: centre, robust spread, near-identical fraction."""
    joined = station.select("time", "pressure").join(reference, on="time", how="inner").drop_nulls()
    diff = joined["pressure"] - joined["era5_pressure_msl"]
    median = float(diff.median())  # type: ignore[arg-type]
    mad = float((diff - median).abs().median())  # type: ignore[arg-type]
    return {
        "rows": joined.height,
        "median_hpa": median,
        "robust_spread_hpa": 1.4826 * mad,
        "near_identical_fraction": float((diff.abs() <= NEAR_IDENTICAL_HPA).mean()),
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def fetch() -> int:
    (_REPO_ROOT / ERA5_DIR).mkdir(parents=True, exist_ok=True)
    entries = {}
    for spec in STATIONS:
        out = _REPO_ROOT / ERA5_DIR / f"{spec.station_id}.parquet"
        url = build_url(spec, START, END)
        if not out.exists():
            with urllib.request.urlopen(url, timeout=120) as response:
                frame = parse_archive(json.load(response))
            frame.write_parquet(out)
        frame = pl.read_parquet(out)
        station = pl.read_parquet(_REPO_ROOT / RAW_DIR / f"{spec.station_id}.parquet")
        entries[spec.station_id] = {
            "path": (ERA5_DIR / out.name).as_posix(),
            "url": url,
            "sha256": _sha256(out),
            "rows": frame.height,
            "agreement": agreement(station, frame),
        }
        print(f"fetch-era5: {spec.station_id} {frame.height} rows")
    manifest = {
        "source": ARCHIVE,
        "licence": LICENCE,
        "retrieved_at": dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat(),
        "stations": entries,
    }
    (_REPO_ROOT / MANIFEST).write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    return 0


def verify() -> int:
    manifest = json.loads((_REPO_ROOT / MANIFEST).read_text(encoding="utf-8"))
    bad = [
        station
        for station, entry in manifest["stations"].items()
        if not (_REPO_ROOT / entry["path"]).exists()
        or _sha256(_REPO_ROOT / entry["path"]) != entry["sha256"]
    ]
    if bad:
        print(f"fetch-era5: missing or changed: {', '.join(bad)} - run 'make data-era5'")
        return 1
    print(f"fetch-era5: {len(manifest['stations'])} reference file(s) match the manifest")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vendor ERA5 pressure (ADR-0088).")
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    return verify() if args.verify else fetch()


if __name__ == "__main__":
    raise SystemExit(main())
