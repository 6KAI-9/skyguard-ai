"""ADR-0084: does the shipped system catch an *isolated* calibration offset?

The sealed suites put every permanent fault in the series tail, where offsets
stack and share one end instant, so their event metric credits each offset with
flags raised on the stack (ADR-0083 §6). This module holds the arithmetic of the
second measure the human chose to add beside it: one offset per private series,
a fixed horizon after onset, and the same windows scored unfaulted as a chance
control. Scoring itself is the bench script's job; nothing here knows about a
model.
"""

from __future__ import annotations

import random
import statistics
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

__all__ = [
    "HORIZON_HOURS",
    "MINIMUM_HISTORY_HOURS",
    "ONSETS_PER_CELL",
    "SEED",
    "OffsetEvent",
    "choose_onsets",
    "first_flag_within",
    "summarise",
]

#: A year of record before every onset, so every (month, hour) climatology cell
#: is populated when the offset starts. Pre-registered in ADR-0084.
#: <!-- threshold: an input chosen before any run -->
MINIMUM_HISTORY_HOURS = 365 * 24

#: One week after onset: the window an offset has to be caught in. The same for
#: every event, which is what removes the stacked-tail artefact. ADR-0084.
HORIZON_HOURS = 7 * 24

#: Onsets per station x variable x band. ADR-0084.
ONSETS_PER_CELL = 3

#: Fixes every onset. ADR-0084.
SEED = 84


@dataclass(frozen=True)
class OffsetEvent:
    """One injected offset and what the detector did in its horizon.

    `delay` is hours from onset to the first flag, or None if nothing was
    flagged within the horizon. `chance_hit` is whether the *unfaulted* series
    was flagged anywhere in the same window.
    """

    station: str
    variable: str
    band: str
    onset: int
    delay: int | None
    chance_hit: bool


def choose_onsets(rows: int, *, count: int, seed: int) -> list[int]:
    """`count` onset rows, each with a year behind it and a horizon ahead."""
    earliest, latest = MINIMUM_HISTORY_HOURS, rows - HORIZON_HOURS
    if latest < earliest:
        raise ValueError(
            f"a record of {rows} rows is too short: an onset needs "
            f"{MINIMUM_HISTORY_HOURS} rows before it and {HORIZON_HOURS} after"
        )
    rng = random.Random(seed)
    return [rng.randint(earliest, latest) for _ in range(count)]


def first_flag_within(flags: Sequence[bool], *, onset: int, horizon: int) -> int | None:
    """Hours from `onset` to the first flag in `[onset, onset + horizon)`, or None."""
    for offset, flagged in enumerate(flags[onset : onset + horizon]):
        if flagged:
            return offset
    return None


def _cell(events: Sequence[OffsetEvent]) -> dict[str, Any]:
    delays = [event.delay for event in events if event.delay is not None]
    return {
        "events": len(events),
        "detected": len(delays),
        "detection_rate": len(delays) / len(events),
        "chance_rate": sum(event.chance_hit for event in events) / len(events),
        "median_delay_hours": float(statistics.median(delays)) if delays else None,
    }


def summarise(events: Sequence[OffsetEvent]) -> dict[str, Any]:
    """Detection beside chance, per variable x band and pooled per band.

    No overall number: §14.2 forbids a headline figure, and pooling a mild
    humidity offset with a gross temperature one would hide exactly what this
    measure exists to show.
    """
    by_cell: dict[str, dict[str, list[OffsetEvent]]] = defaultdict(lambda: defaultdict(list))
    by_band: dict[str, list[OffsetEvent]] = defaultdict(list)
    for event in events:
        by_cell[event.variable][event.band].append(event)
        by_band[event.band].append(event)
    return {
        "by_variable_and_band": {
            variable: {band: _cell(cell) for band, cell in bands.items()}
            for variable, bands in by_cell.items()
        },
        "by_band": {band: _cell(cell) for band, cell in by_band.items()},
    }
