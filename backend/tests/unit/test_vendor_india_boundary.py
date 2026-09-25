"""ADR-0087: the outline is extracted and tidied, never redrawn."""

from __future__ import annotations

import pytest
import vendor_india_boundary as vendor


def test_a_ring_is_rounded_deduplicated_and_stays_closed() -> None:
    ring = [[70.00001, 20.0], [70.00004, 20.0], [71.0, 20.0], [71.0, 21.0], [70.0, 20.0]]

    tidy = vendor.tidy_ring(ring)

    assert tidy == [[70.0, 20.0], [71.0, 20.0], [71.0, 21.0], [70.0, 20.0]]


def test_a_ring_that_collapses_below_a_triangle_is_dropped() -> None:
    assert vendor.tidy_ring([[70.0, 20.0], [70.0001, 20.0001], [70.0, 20.0]]) is None


def test_india_is_found_by_its_admin_name_and_nothing_else_is_kept() -> None:
    square = [[[70.0, 20.0], [71.0, 20.0], [71.0, 21.0], [70.0, 20.0]]]
    collection = {
        "features": [
            {
                "properties": {"ADMIN": "Nepal"},
                "geometry": {"type": "Polygon", "coordinates": square},
            },
            {
                "properties": {"ADMIN": "India"},
                "geometry": {"type": "Polygon", "coordinates": square},
            },
        ]
    }

    feature = vendor.extract_india(collection)

    assert feature["geometry"] == {"type": "MultiPolygon", "coordinates": [square]}
    assert feature["properties"] == {"name": "India"}


def test_a_source_without_india_is_refused() -> None:
    with pytest.raises(ValueError, match="no India feature"):
        vendor.extract_india({"features": []})
