"""Vendor India's national outline for the network map (ADR-0087).

Usage::

    curl -sL -o ne_ind.geojson <SOURCE_URL>
    uv run python scripts/vendor_india_boundary.py --source ne_ind.geojson

The source is Natural Earth's **India point-of-view** edition of its 1:10m
Admin-0 countries — public domain, and drawn to show boundaries as the
Government of India depicts them. Natural Earth's default edition draws the
disputed boundaries differently; `test_geo_manifest.py` fails on it.

The outline is extracted and tidied, never redrawn: India's feature is taken as
published, coordinates are rounded to 0.001 degrees (about 110 m, far finer than
the 1:10m source's own detail and than any zoom the map allows), and points that
rounding makes consecutive duplicates are dropped. The output and its provenance
go to `data/GEO_MANIFEST.json`, whose checksum the gate test enforces.

The download is left to the person running this, once, at development time: the
demo never fetches anything (ADR-0086), and the vendored file is committed.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

SOURCE_URL = (
    "https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/"
    "geojson/ne_10m_admin_0_countries_ind.geojson"
)
SOURCE_AUTHORITY = "Natural Earth — Admin-0 countries, India point-of-view edition (1:10m)"
LICENCE = "Public domain (https://www.naturalearthdata.com/about/terms-of-use/)"
DIGITS = 3

_REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT = Path("frontend/src/lib/map/india.geo.json")
MANIFEST = Path("data/GEO_MANIFEST.json")

Ring = list[list[float]]


def tidy_ring(ring: Ring) -> Ring | None:
    """Round, drop consecutive duplicates, keep it closed; None if it collapses."""
    tidy: Ring = []
    for lon, lat in ring:
        point = [round(lon, DIGITS), round(lat, DIGITS)]
        if not tidy or point != tidy[-1]:
            tidy.append(point)
    if tidy[0] != tidy[-1]:
        tidy.append(tidy[0])
    return tidy if len(tidy) >= 4 else None


def extract_india(collection: dict[str, Any]) -> dict[str, Any]:
    """India's feature alone, as one MultiPolygon, every ring tidied."""
    matches = [f for f in collection["features"] if f["properties"].get("ADMIN") == "India"]
    if not matches:
        raise ValueError("no India feature in the source")
    if len(matches) > 1:
        raise ValueError(f"{len(matches)} India features in the source; expected one")
    geometry = matches[0]["geometry"]
    polygons = (
        [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    )
    tidied = []
    for polygon in polygons:
        outer, *holes = [tidy_ring(ring) for ring in polygon]
        if outer is not None:
            tidied.append([outer, *(hole for hole in holes if hole is not None)])
    return {
        "type": "Feature",
        "properties": {"name": "India"},
        "geometry": {"type": "MultiPolygon", "coordinates": tidied},
    }


def bounds(feature: dict[str, Any]) -> list[float]:
    points = [p for polygon in feature["geometry"]["coordinates"] for ring in polygon for p in ring]
    lons, lats = [p[0] for p in points], [p[1] for p in points]
    return [min(lons), min(lats), max(lons), max(lats)]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Vendor India's outline (ADR-0087).")
    parser.add_argument("--source", required=True, help="the downloaded SOURCE_URL file")
    parser.add_argument("--retrieved-at", default=None, help="ISO 8601 UTC; default now")
    args = parser.parse_args(argv)

    raw = Path(args.source).read_bytes()
    feature = extract_india(json.loads(raw))
    text = json.dumps(feature, separators=(",", ":")) + "\n"
    out = _REPO_ROOT / OUTPUT
    out.write_text(text, encoding="utf-8", newline="\n")

    retrieved = args.retrieved_at or dt.datetime.now(dt.UTC).replace(microsecond=0).isoformat()
    manifest = {
        "path": OUTPUT.as_posix(),
        "source_url": SOURCE_URL,
        "source_authority": SOURCE_AUTHORITY,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "licence": LICENCE,
        "retrieved_at": retrieved,
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "bounds": bounds(feature),
        "notes": (
            "India's feature extracted unchanged except: coordinates rounded to "
            f"{DIGITS} decimal places, consecutive duplicate points dropped, rings that "
            "collapse below a triangle dropped. By scripts/vendor_india_boundary.py."
        ),
    }
    (_REPO_ROOT / MANIFEST).write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"vendor-india-boundary: wrote {OUTPUT} ({len(text)} bytes) and {MANIFEST}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
