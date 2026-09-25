"""The vendored India outline is the one we checked, and it shows India as India does.

A map is the one artefact in this project that can be politically wrong rather
than merely inaccurate, so the file's identity is asserted by checksum, as
`data/MANIFEST.json` asserts the observation Parquets (P8.1's design), and its
**depiction** is asserted by place: the regions India's official boundary
includes must fall inside it, and neighbouring capitals must not (ADR-0087).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[3]
MANIFEST = REPO / "data" / "GEO_MANIFEST.json"

#: India's extent, generous on every side. A file whose bounds fall outside this
#: is not India, whatever its filename says. The same envelope as the frontend's
#: `INDIA_EXTENT`.
#: <!-- threshold: a sanity envelope, an input, not a measurement -->
LON_MIN, LON_MAX = 67.0, 98.5
LAT_MIN, LAT_MAX = 6.0, 38.0

#: Places India's official boundary includes. A world map drawn from another
#: point of view leaves the first four outside — which is the whole reason the
#: India point-of-view edition was chosen.
INSIDE = {
    "Aksai Chin": (79.5, 35.2),
    "Gilgit": (74.3, 35.9),
    "Muzaffarabad": (73.47, 34.37),
    "Tawang": (91.86, 27.59),
    "New Delhi": (77.2, 28.6),
    "Port Blair (Andaman)": (92.73, 11.62),
    # The town itself: the island is narrow, and a rounded point misses it.
    "Kavaratti (Lakshadweep)": (72.6369, 10.5626),
}

#: Neighbouring capitals: an outline that swallows these is not India's.
OUTSIDE = {
    "Lahore": (74.35, 31.55),
    "Kathmandu": (85.32, 27.72),
    "Dhaka": (90.41, 23.81),
    "Colombo": (79.86, 6.93),
}


def _manifest() -> dict[str, Any]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def _geometry() -> dict[str, Any]:
    return json.loads((REPO / _manifest()["path"]).read_text(encoding="utf-8"))


def _polygons() -> list[list[list[list[float]]]]:
    geometry = _geometry()["geometry"]
    if geometry["type"] == "Polygon":
        return [geometry["coordinates"]]
    return list(geometry["coordinates"])


def _inside(lon: float, lat: float) -> bool:
    """Even-odd ray casting against every polygon's outer ring, less its holes."""
    for polygon in _polygons():
        hits = [_in_ring(lon, lat, ring) for ring in polygon]
        if hits[0] and not any(hits[1:]):
            return True
    return False


def _in_ring(lon: float, lat: float, ring: list[list[float]]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:] + ring[:1], strict=True):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def test_the_manifest_records_provenance_a_human_can_audit() -> None:
    manifest = _manifest()
    for key in (
        "path", "source_url", "source_authority", "source_sha256",
        "licence", "retrieved_at", "sha256", "bounds",
    ):  # fmt: skip
        assert manifest.get(key), f"GEO_MANIFEST.json is missing {key!r}"


def test_the_vendored_geometry_matches_its_checksum() -> None:
    manifest = _manifest()
    digest = hashlib.sha256((REPO / manifest["path"]).read_bytes()).hexdigest()
    assert digest == manifest["sha256"], (
        "the vendored boundary does not match GEO_MANIFEST.json; it was replaced "
        "or corrupted, and a boundary file is not something to accept on trust"
    )


def test_the_source_is_the_india_point_of_view_edition() -> None:
    """Natural Earth's default edition draws the disputed boundaries differently."""
    assert "admin_0_countries_ind" in _manifest()["source_url"]


def test_the_geometry_covers_india_and_its_bounds_are_recorded() -> None:
    feature = _geometry()
    assert feature["type"] == "Feature"
    assert feature["geometry"]["type"] in {"Polygon", "MultiPolygon"}
    points = [point for polygon in _polygons() for ring in polygon for point in ring]
    lons, lats = [p[0] for p in points], [p[1] for p in points]
    bounds = [min(lons), min(lats), max(lons), max(lats)]
    assert LON_MIN <= bounds[0] < bounds[2] <= LON_MAX, f"longitude span {bounds}"
    assert LAT_MIN <= bounds[1] < bounds[3] <= LAT_MAX, f"latitude span {bounds}"
    assert bounds == _manifest()["bounds"]


@pytest.mark.parametrize("place", sorted(INSIDE))
def test_india_s_official_boundary_includes(place: str) -> None:
    assert _inside(*INSIDE[place]), f"{place} falls outside the vendored outline"


@pytest.mark.parametrize("place", sorted(OUTSIDE))
def test_the_outline_stops_at_the_border_with(place: str) -> None:
    assert not _inside(*OUTSIDE[place]), f"{place} falls inside the vendored outline"
