"""§13's correction and the §12.3 health its gate reads, over one scored window.

The detection half is `scoring`. This is what `infer_window` adds to it: what a
wrong reading should have said, and the health that decides whether anything is
entitled to say it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from app.engine.correction import CorrectionResult, Decision, correct
from app.engine.health import HealthReport, assess
from app.engine.multivariate import estimate
from app.schemas.common import QCFlag
from app.schemas.inference import Correction
from app.services.inference.scoring import MEASURED, Detection

if TYPE_CHECKING:
    from app.services.registry import ModelBundle


def health_for(
    bundle: ModelBundle,
    station_id: str,
    features: pl.DataFrame,
    detections: list[Detection],
) -> dict[str, HealthReport]:
    """§12.3's health per variable over this window, as the whole report.

    In `bench_correction` the corrector's gate is handed *oracle* health from the
    labels, which the benchmark says plainly is an upper bound on that condition.
    Serving has no labels, so health is measured the way §12.3 defines it: from
    the temporal residual, whether the row was flagged, and whether the reading
    arrived at all.
    """
    temporal = _temporal_forecast(bundle, station_id, features)
    anomalies = [row.flagged for row in detections]

    health: dict[str, HealthReport] = {}
    for variable in MEASURED:
        observed = features[variable].to_list()
        predicted = temporal.get(variable)
        residuals = [
            0.0
            if predicted is None or predicted[index] is None or observed[index] is None
            else float(observed[index]) - float(predicted[index])
            for index in range(features.height)
        ]
        present = [value is not None for value in observed]
        health[variable] = assess(residuals=residuals, anomalies=anomalies, present=present)
    return health


def _temporal_forecast(
    bundle: ModelBundle, station_id: str, features: pl.DataFrame
) -> dict[str, pl.Series]:
    """Channel C's per-variable forecast — the corrector's first estimator.

    Taken from the bundle's own Channel C rather than from a second fitted model,
    because §13.1's temporal estimator *is* Channel C (ADR-0028). Fitting a
    parallel one here would be two models with one name.
    """
    for channel in bundle.stations[station_id]:
        predict = getattr(channel, "predict", None)
        if predict is not None:
            forecast: dict[str, pl.Series] = predict(features)
            return forecast
    return {}


def corrections_for(
    bundle: ModelBundle,
    station_id: str,
    features: pl.DataFrame,
    health: dict[str, float],
) -> dict[str, CorrectionResult]:
    """§13.1's ensemble and §13.2's gate, per variable, over the whole window."""
    temporal = _temporal_forecast(bundle, station_id, features)
    models = bundle.multivariate[station_id]

    results: dict[str, CorrectionResult] = {}
    for variable in MEASURED:
        entry = bundle.correction.get(variable)
        if entry is None or variable not in models:
            continue
        results[variable] = correct(
            features,
            variable=variable,
            temporal=temporal[variable],
            multivariate=estimate(models[variable], features),
            weights=entry["weights"],
            residual_quantiles=tuple(entry["residual_quantiles"]),
            health=health,
            max_spread=entry.get("tau_spread"),
            max_interval_width=entry.get("tau_width"),
        )
    return results


def needs_correcting(row: Detection) -> frozenset[str]:
    """Which of this row's variables §13 is entitled to propose a value for.

    **The corrector answers "what is the correct value" for a reading that is
    wrong. It is not a second opinion on every reading that arrived.**
    `bench_correction` makes this structural: it masks the *labelled* cells and
    scores the corrector on those alone, never asking for an estimate of a
    reading that came through intact.

    Getting this wrong is not subtle. Run against a real station's clean record,
    an ungated corrector proposed a replacement for 1976 of 2000 rows — every one
    of which would have reached §13.3's audit trail as a correction of a reading
    that needed none.

    A cell qualifies three ways, and they are the serving analogues of what a
    FaultLab label carries:

    * the reading is **absent** — the hole §13 exists to fill;
    * **Layer-0 flagged it** (§10.1), which is a statement about that variable
      specifically;
    * the **detector flagged the row and §12.2 blamed that variable**. A label's
      `variable` field is what the benchmark masks by; attribution is what
      supplies it when there is no label.
    """
    flags = {
        "temperature": row.qc.temperature,
        "pressure": row.qc.pressure,
        "humidity": row.qc.humidity,
    }
    suspect = {
        name for name in MEASURED if row.observed[name] is None or flags[name] is not QCFlag.GOOD
    }
    if row.flagged and row.faulty_variable is not None:
        suspect.add(row.faulty_variable)
    return frozenset(suspect)


def correction_at(
    corrections: dict[str, CorrectionResult],
    index: int,
    *,
    eligible: frozenset[str],
    model_version: str,
) -> Correction:
    """§13's proposal for one row, or an honest refusal.

    §15.1's payload carries a single `correction`, but a row can in principle
    have one proposed for more than one variable. The one reported is a variable
    the gate actually **auto-corrected**; where more than one qualifies, the
    first in `MEASURED` order wins — deterministically, rather than by whichever
    key the dictionary happened to yield first.

    `applied` is false whenever §13.2's gate declined, which is its default
    (ADR-0042: refusal is the default, not the exception). The raw observation is
    untouched either way — the value here is a *proposal* carried beside the
    reading, never in place of it (ADR-0005).
    """
    for variable in MEASURED:
        if variable not in eligible:
            continue
        result = corrections.get(variable)
        if result is None or result.decision[index] != Decision.AUTO_CORRECT:
            continue

        value = result.corrected[index]
        confidence = result.confidence[index]
        low, high = result.low[index], result.high[index]
        if value is None or confidence is None:
            continue

        return Correction(
            applied=True,
            value=float(value),
            confidence=float(confidence),
            prediction_interval=(
                None if low is None or high is None else (float(low), float(high))
            ),
            method=f"ensemble:{variable}",
            model_version=model_version,
        )
    return Correction(applied=False)
