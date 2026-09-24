"""Compose the engine in the serving direction: a station's window in, a verdict per row out.

Every benchmark in this repo composes these same parts to *measure* them. This
composes them to *answer*. The parts are unchanged — nothing here re-implements a
channel, a fusion or a rule — but the order they run in, and the gates between
them, are decisions that were made and measured elsewhere and must be honoured
exactly here or the service is a different detector from the one on the record.

**The order, and why each step sits where it does.**

1. **Layer-0 QC** (§10.1) runs per observation on raw values. It is the only
   stage that can speak about a reading no feature could be computed from.
2. **Features** (§10.3), then the **five channels** (§10.4, §10.5), each scored
   against *that station's* fitted reference. A channel is never applied to a
   station it was not fitted on, which is why an unknown station is refused
   rather than served from a neighbour's fence.
3. **The learned fusion** (§11.1, ADR-0030), which is what ships.
4. **The guard damps** the fused score (§11.2): `F* = F(1 - λG)`.
5. **The flag is read off the damped score at the bundle's ungated threshold**
   (ADR-0032). This pairing is the whole point of the guard: it is a correction
   applied *at* an operating point, not a different detector, so the threshold
   must be the one chosen before damping. Re-deriving it here would let the
   detector undo the guard, and `bench_guard` measured exactly that outcome.
6. **Calibration** (§11.1) maps the damped score to a probability. The two
   numbers travel together and are never merged (ADR-0034 decision 7): the raw
   fused score is not a probability anywhere, including in the deck.
7. **Root cause and attribution run only on flagged rows** (ADR-0046 §4). The
   tree answers "given a fault, what kind?", so on a clean row it still names
   something — it does so on a large majority of clean rows. Running it ungated
   would decorate a calm network with confident diagnoses of faults that are not
   there. ADR-0046 requires P7's wiring to *enforce* this, not assume it.
8. **The narrative** (§11.3) last, because it quotes the numbers the earlier
   steps produced rather than recomputing any of them.

**Two entry points, and the difference matters.** `detect` answers the detection
half and returns this package's own `Detection`. `infer` adds §13's correction,
§12.3's health, §12.4's trust and assembles the frozen `InferenceVerdict`.

`infer` **refuses** a bundle that cannot correct rather than emitting
`applied=False`. The frozen `Correction` has no field separating "the gate
refused this row" from "no corrector was ever loaded", so a placeholder would
publish a missing feature as a considered refusal. `detect` stays available for
callers that genuinely only want detection.

**What this package still does not do.** It does not persist anything and it does
not decide what an alert is. Both are P7.3 and P7.5.

**Why it is a package** (ADR-0059 §5, P7.7). One file carried all of it and grew
past §8's 400-line ceiling. The split is by responsibility, not by size:
`scoring` is the detection path, `correction` is §13 and the §12.3 health its
gate reads, `verdict` is the only place the internal answer meets the frozen
contract, and `parts` holds the leaf helpers that know about none of it. This
module keeps the composition and the public surface, so no caller moved.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from app.engine.features import build_features
from app.engine.health import HealthReport
from app.engine.trust import observation_trust, station_trust
from app.schemas.common import Variable
from app.schemas.inference import InferenceVerdict
from app.services.inference.correction import (
    correction_at,
    corrections_for,
    health_for,
    needs_correcting,
)
from app.services.inference.scoring import MEASURED, Detection, detect, history_for
from app.services.inference.verdict import verdict_for

if TYPE_CHECKING:
    from app.services.registry import ModelBundle

__all__ = ["MEASURED", "Detection", "WindowInference", "detect", "infer", "infer_window"]


@dataclass(frozen=True)
class WindowInference:
    """What one scored window produced: the verdicts, and §12.3's health behind them.

    `health` is the whole `HealthReport` per variable, not just its number. The
    frozen verdict carries health only indirectly, through trust, so a caller
    that wants to record *why* a station's health is what it is -- the drift
    slope, its interval, the penalties -- needs the reports themselves, and
    recomputing them elsewhere would be a second health with the same name.
    """

    verdicts: list[InferenceVerdict]
    health: dict[str, HealthReport]


def infer(
    observations: pl.DataFrame,
    *,
    station_id: str,
    bundle: ModelBundle,
) -> list[InferenceVerdict]:
    """The full §15.1 payload per row. `infer_window` without the health reports."""
    return infer_window(observations, station_id=station_id, bundle=bundle).verdicts


def infer_window(
    observations: pl.DataFrame,
    *,
    station_id: str,
    bundle: ModelBundle,
) -> WindowInference:
    """The full §15.1 payload per row: detection, correction, health and trust.

    Args:
        observations: As for `detect`.
        station_id: Which station's fitted state to use.
        bundle: A bundle carrying the corrector's state as well as the
            detector's.

    Returns:
        One frozen `InferenceVerdict` per input row, in input order, beside the
        window's `HealthReport` per measured variable. Construction
        validates the contract's three invariants — contributions summing to one,
        severity agreeing with its score's band, a timezone-aware timestamp — so
        a returned list has already proved them.

    Raises:
        ValueError: If the bundle cannot correct. Refused rather than answered
            with `applied=False`, which the contract cannot distinguish from a
            considered refusal.
    """
    if not bundle.correction or station_id not in bundle.multivariate:
        raise ValueError(
            f"this bundle cannot correct for {station_id}: it carries no derived "
            f"correction parameters or no fitted regression. Refusing rather than "
            f"emitting applied=False, which the frozen contract cannot tell apart "
            f"from a gate that considered the row and declined (ADR-0051)."
        )

    detections = detect(observations, station_id=station_id, bundle=bundle)
    features = build_features(observations, history=history_for(bundle, station_id))

    reports = health_for(bundle, station_id, features, detections)
    health = {variable: report.health for variable, report in reports.items()}
    corrections = corrections_for(bundle, station_id, features, health)

    trusts = [
        observation_trust(
            calibrated_probability=row.calibrated_probability,
            flags=row.qc,
            health={Variable(name): value for name, value in health.items()},
        ).trust
        for row in detections
    ]
    # One station trust for the window, from the trusts just computed and the
    # same per-variable health. §12.4 defines it over a station's recent state,
    # not per row, so every row in one window reports the same number rather
    # than an invented per-row variation.
    station = station_trust(
        recent=[float(value) for value in trusts],
        health={Variable(name): value for name, value in health.items()},
    )

    verdicts = [
        verdict_for(
            station_id=station_id,
            row=row,
            correction=correction_at(
                corrections,
                index,
                eligible=needs_correcting(row),
                model_version=bundle.version,
            ),
            observation=trusts[index],
            station=station,
        )
        for index, row in enumerate(detections)
    ]
    return WindowInference(verdicts=verdicts, health=reports)
