"""ADR-0088 §4, as code: the ERA5 channel's ship decision, from event counts."""

from __future__ import annotations

from math import comb
from typing import Any

REQUIRED_BANDS = ("moderate", "severe", "gross")
ALPHA = 0.05
CHANCE_MARGIN = 0.02


def fisher_one_sided(hits_a: int, n_a: int, hits_b: int, n_b: int) -> float:
    """P(A's hits >= observed) under the hypergeometric null of no difference."""
    total_hits, total = hits_a + hits_b, n_a + n_b
    upper = min(total_hits, n_a)
    tail = sum(
        comb(total_hits, k) * comb(total - total_hits, n_a - k) for k in range(hits_a, upper + 1)
    )
    return tail / comb(total, n_a)


def _pooled_chance(run: dict[str, Any]) -> float:
    events = run["events"]
    return sum(bool(e["chance_hit"]) for e in events) / len(events)


def era5_decision(current: dict[str, Any], first_run: dict[str, Any]) -> dict[str, Any]:
    detection = {}
    for band in REQUIRED_BANDS:
        cell = [e for e in current["events"] if e["variable"] == "pressure" and e["band"] == band]
        detected = sum(e["delay"] is not None for e in cell)
        chance = sum(bool(e["chance_hit"]) for e in cell)
        p = fisher_one_sided(detected, len(cell), chance, len(cell))
        detection[band] = {"p": p, "passes": p < ALPHA}
    now, first = _pooled_chance(current), _pooled_chance(first_run)
    chance_block = {"current": now, "first": first, "passes": now <= first + CHANCE_MARGIN}
    ships = all(d["passes"] for d in detection.values()) and chance_block["passes"]
    return {"detection": detection, "chance": chance_block, "ships": ships}
