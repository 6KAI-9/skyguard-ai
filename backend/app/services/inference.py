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

**What this module deliberately does not do.** It does not persist anything, it
does not decide what an alert is, and it does not correct. Correction needs its
own fitted state — Channel C's forecast, the multivariate regression, the
inverse-MSE weights and the interval, all derived on `val` — and until that state
is in the bundle, emitting a `Correction` with `applied=False` would dress a
missing feature up as a considered refusal. The frozen contract has no field to
tell those apart, so this module returns its own result type and the frozen
`InferenceVerdict` is assembled once correction is real.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from app.engine.attribution import attribute
from app.engine.features import build_features
from app.engine.fusion import learned_contributions, opposing_channels
from app.engine.guard import damp
from app.engine.narrative import NarrativeEvidence, narrate
from app.engine.physics import dew_point, saturation_vapour_pressure, vapour_pressure
from app.engine.qc_layer0 import QCVerdict, evaluate_observation
from app.engine.root_cause import classify
from app.schemas.common import EvidenceChannel, RootCauseType, Severity, severity_for_score

if TYPE_CHECKING:
    from app.services.registry import ModelBundle

#: The measured three, in the order every other module in this project names them.
MEASURED = ("temperature", "pressure", "humidity")


@dataclass(frozen=True)
class Detection:
    """One row's detection verdict — everything the contract needs except correction.

    `score` is the damped, post-guard number the flag is read from;
    `ungated_score` is what the fusion produced before the guard. Both are
    carried so a caller cannot confuse them, and so the relationship between
    them stays inspectable rather than becoming an assertion in a docstring.

    `root_cause` and `faulty_variable` are `None` on every unflagged row, by the
    gate in ADR-0046 §4 — not `UNKNOWN`, which is an answer the tree can give and
    would be indistinguishable from one it did.
    """

    timestamp: dt.datetime
    observed: dict[str, float | None]
    derived: dict[str, float | None]
    qc: QCVerdict

    evidence: dict[EvidenceChannel, float | None]
    ungated_score: float | None
    gate: float | None
    score: float | None
    calibrated_probability: float | None
    flagged: bool
    severity: Severity

    contributions: dict[EvidenceChannel, float | None]
    opposing: frozenset[EvidenceChannel]

    root_cause: RootCauseType | None
    faulty_variable: str | None
    attribution_confidence: float | None

    narrative: str
    omitted: tuple[str, ...]


def detect(
    observations: pl.DataFrame,
    *,
    station_id: str,
    bundle: ModelBundle,
) -> list[Detection]:
    """Score one station's window and answer for every row, in order.

    Args:
        observations: That station's readings on a regular hourly grid, carrying
            `station_id`, `time`, `temperature`, `pressure` and `humidity`. Rows
            are neither dropped nor reordered — the caller joins the answers back
            onto what it submitted, so a reordered result would attach every
            verdict to the wrong reading without any of them looking wrong.
        station_id: Which station's fitted state to use.
        bundle: The loaded model bundle.

    Returns:
        One `Detection` per input row, in input order.

    Raises:
        KeyError: If the bundle holds no state for `station_id`. Refused rather
            than served from another station's reference, which would produce
            entirely ordinary-looking numbers that mean nothing (§10.5).
        ValueError: If the bundle has no fusion or no operating point — a
            channels-only bundle is legal to build and must not half-work.
    """
    if station_id not in bundle.stations:
        raise KeyError(
            f"the bundle holds no fitted channels for {station_id}; every channel is "
            f"fitted per station (section 10.5), so scoring it against another "
            f"station's reference would produce numbers that look ordinary and mean nothing"
        )
    if bundle.fusion is None or bundle.threshold is None:
        raise ValueError(
            "this bundle has no fusion or no operating point, so it cannot flag "
            "anything. Rebuild it with --scenarios (ADR-0050)."
        )

    features = build_features(observations)
    rows = features.height
    channels = bundle.stations[station_id]

    evidence = {channel.channel: channel.score(features).score for channel in channels}
    ungated = bundle.fusion.score(evidence)

    gate = _gate_for(bundle, station_id, features, rows=rows)
    scores = (
        damp(ungated, gate, lam=bundle.guard_lambda) if bundle.guard_lambda is not None else ungated
    )

    probabilities = (
        bundle.calibrator.transform(scores)
        if bundle.calibrator is not None
        else pl.Series("calibrated_probability", [None] * rows, dtype=pl.Float64)
    )

    coefficients = bundle.fusion.coefficients
    shares = learned_contributions(evidence, coefficients=coefficients)
    opposing = opposing_channels(coefficients)

    flags = [value is not None and value >= bundle.threshold for value in scores.to_list()]

    causes, blamed, blame_confidence = _diagnose(
        features, bundle.scales.get(station_id), evidence, flags
    )

    return [
        _assemble(
            index=index,
            features=features,
            station_id=station_id,
            evidence=evidence,
            ungated=ungated,
            gate=gate,
            scores=scores,
            probabilities=probabilities,
            shares=shares,
            opposing=opposing,
            flagged=flags[index],
            cause=causes[index],
            blamed=blamed[index],
            blame_confidence=blame_confidence[index],
        )
        for index in range(rows)
    ]


def _gate_for(
    bundle: ModelBundle, station_id: str, features: pl.DataFrame, *, rows: int
) -> pl.Series:
    """The guard's `G` per row, or an all-`None` gate when no guard was fitted.

    A `None` gate protects nothing, which is the honest behaviour for a bundle
    built without one: the score passes through undamped rather than being
    silently treated as fully protected or fully exposed.
    """
    guard = bundle.guards.get(station_id)
    if guard is None:
        return pl.Series("gate", [None] * rows, dtype=pl.Float64)
    return guard.gate(features)


def _diagnose(
    features: pl.DataFrame,
    scales: dict[str, float] | None,
    evidence: dict[EvidenceChannel, pl.Series],
    flags: list[bool],
) -> tuple[list[RootCauseType | None], list[str | None], list[float | None]]:
    """Root cause and faulty variable, **on flagged rows only** (ADR-0046 §4).

    Both stages run over the whole frame, because both read a row's neighbours —
    a spike is defined by what surrounds it, so classifying a window of only the
    flagged rows would change what those rows mean. The *gate* is applied to the
    answers, not to the input.

    Without scales neither stage can run at all: both take `sigma_r` as an input
    they divide by and never fit (ADR-0039 decision 3, ADR-0040 decision 4).
    """
    rows = features.height
    if scales is None:
        return [None] * rows, [None] * rows, [None] * rows

    tree = classify(features, scales=scales, channel_scores=evidence)
    blame = attribute(features, scales=scales)

    causes: list[RootCauseType | None] = []
    blamed: list[str | None] = []
    confidence: list[float | None] = []
    for index in range(rows):
        if not flags[index]:
            causes.append(None)
            blamed.append(None)
            confidence.append(None)
            continue
        raw = tree[index]
        causes.append(RootCauseType(raw) if raw is not None else RootCauseType.UNKNOWN)
        blamed.append(blame.faulty_variable[index])
        value = blame.confidence[index]
        confidence.append(None if value is None else float(value))
    return causes, blamed, confidence


def _assemble(
    *,
    index: int,
    features: pl.DataFrame,
    station_id: str,
    evidence: dict[EvidenceChannel, pl.Series],
    ungated: pl.Series,
    gate: pl.Series,
    scores: pl.Series,
    probabilities: pl.Series,
    shares: dict[EvidenceChannel, pl.Series],
    opposing: frozenset[EvidenceChannel],
    flagged: bool,
    cause: RootCauseType | None,
    blamed: str | None,
    blame_confidence: float | None,
) -> Detection:
    """Build one row's answer. Pure assembly — nothing is computed here twice."""
    observed = {name: _value(features[name][index]) for name in MEASURED}
    derived = _derive(observed)

    score = _value(scores[index])
    probability = _value(probabilities[index])
    row_shares = {channel: _value(series[index]) for channel, series in shares.items()}

    narrative = narrate(
        NarrativeEvidence(
            station_id=station_id,
            observed=observed,
            contributions=row_shares,
            gate=_value(gate[index]),
            calibrated_probability=probability,
            root_cause=None if cause is None else cause.value,
            faulty_variable=blamed,
        )
    )

    return Detection(
        timestamp=features["time"][index],
        observed=observed,
        derived=derived,
        qc=evaluate_observation(
            temperature=observed["temperature"],
            pressure=observed["pressure"],
            humidity=observed["humidity"],
        ),
        evidence={channel: _value(series[index]) for channel, series in evidence.items()},
        ungated_score=_value(ungated[index]),
        gate=_value(gate[index]),
        score=score,
        calibrated_probability=probability,
        flagged=flagged,
        # An unscored row has no band of its own; §11.1's lowest band is the
        # honest display for "nothing was said", and `score` stays None beside
        # it so the two are never confused.
        severity=severity_for_score(score) if score is not None else Severity.NORMAL,
        contributions=row_shares,
        opposing=opposing,
        root_cause=cause,
        faulty_variable=blamed,
        attribution_confidence=blame_confidence,
        narrative=narrative.text,
        omitted=narrative.omitted,
    )


def _derive(observed: dict[str, float | None]) -> dict[str, float | None]:
    """§2's derived three, or `None` where an input was missing.

    Computed from the raw reading rather than read off the feature frame, so what
    the payload shows is what the physics module says about the numbers in that
    same payload.
    """
    temperature = observed["temperature"]
    humidity = observed["humidity"]
    if temperature is None:
        return {"dew_point": None, "vapour_pressure": None, "saturation_vapour_pressure": None}

    e_s = saturation_vapour_pressure(temperature)
    if humidity is None:
        return {"dew_point": None, "vapour_pressure": None, "saturation_vapour_pressure": e_s}

    return {
        "dew_point": dew_point(temperature, humidity),
        "vapour_pressure": vapour_pressure(temperature, humidity),
        "saturation_vapour_pressure": e_s,
    }


def _value(cell: object) -> float | None:
    """One polars cell as a float, preserving `None` rather than coercing it to zero."""
    return None if cell is None else float(cell)  # type: ignore[arg-type]
