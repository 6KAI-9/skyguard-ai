"""ADR-0088 §4: the ship decision is computed, from counts, by the rule fixed in advance."""

from __future__ import annotations

import math

import pytest

from app.eval.preregistered import era5_decision, fisher_one_sided


def test_fisher_matches_a_hand_computed_tail() -> None:
    # 3 of 3 against 0 of 3: only the most extreme table, C(3,3)C(3,0)/C(6,3).
    assert fisher_one_sided(3, 3, 0, 3) == pytest.approx(1 / math.comb(6, 3))


def test_equal_counts_are_not_significant() -> None:
    assert fisher_one_sided(2, 27, 2, 27) > 0.5


def _events(variable: str, band: str, detected: int, chance: int, n: int = 27) -> list[dict]:
    return [
        {"variable": variable, "band": band, "delay": 1 if i < detected else None,
         "chance_hit": i < chance}
        for i in range(n)
    ]  # fmt: skip


def _run(pressure_detected: int, chance: int) -> dict:
    events = []
    for variable in ("temperature", "pressure", "humidity"):
        for band in ("mild", "moderate", "severe", "gross"):
            detected = pressure_detected if variable == "pressure" else 5
            events += _events(variable, band, detected, chance)
    return {"events": events}


def test_it_ships_when_pressure_clears_chance_without_new_false_alarms() -> None:
    decision = era5_decision(
        _run(pressure_detected=15, chance=2), _run(pressure_detected=2, chance=2)
    )

    assert decision["ships"] is True
    assert set(decision["detection"]) == {"moderate", "severe", "gross"}


def test_it_does_not_ship_when_chance_rises_past_the_bound() -> None:
    decision = era5_decision(
        _run(pressure_detected=15, chance=6), _run(pressure_detected=2, chance=2)
    )

    assert decision["chance"]["passes"] is False
    assert decision["ships"] is False
