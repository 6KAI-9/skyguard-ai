"""The detection half: a station's window in, one `Detection` per row out.

This is the eight steps of the package docstring's order, and the gates between
them.
Nothing here re-implements a channel, a fusion or a rule — it composes the
engine's own parts in the serving direction.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from app.engine.attribution import attribute
from app.engine.features import build_features, with_reanalysis
from app.engine.fusion import learned_contributions, opposing_channels
from app.engine.guard import combine_terms, damp
from app.engine.narrative import NarrativeEvidence, narrate
from app.engine.qc_layer0 import QCVerdict, evaluate_observation
from app.engine.root_cause import classify
from app.schemas.common import (
    EvidenceChannel,
    GuardVerdict,
    RootCauseType,
    Severity,
    severity_for,
)
from app.services.inference.parts import cell_value, derive, guard_reasons, guard_verdict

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
    guard_terms: dict[str, float | None]
    guard_verdict: GuardVerdict
    guard_reasons: tuple[str, ...]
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
            channels-only bundle is legal to build and must not half-work — or
            no history for the station, without which a short window's
            climatology is null and every verdict reads calmer than measured.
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
    history = history_for(bundle, station_id)

    # ADR-0088: the station's ERA5 reference, or a null column that silences Channel F.
    features = with_reanalysis(
        build_features(observations, history=history), bundle.references.get(station_id)
    )
    rows = features.height
    channels = bundle.stations[station_id]

    outputs = {channel.channel: channel.score(features) for channel in channels}
    evidence = {channel: output.score for channel, output in outputs.items()}
    reanalysis = outputs.get(EvidenceChannel.REANALYSIS)
    offsets = None if reanalysis is None else reanalysis.evidence.get("reanalysis_offset_hpa")
    ungated = bundle.fusion.score(evidence)

    gate, terms = _gate_for(bundle, station_id, features, rows=rows)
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
            terms=terms,
            scores=scores,
            probabilities=probabilities,
            shares=shares,
            opposing=opposing,
            flagged=flags[index],
            # The guard *changed this row's outcome*: the fusion alone would
            # have flagged it and the damping pulled it under the same operating
            # point. That is exactly when `GENUINE_EXTREME` means something, and
            # it is measurable rather than a judgement about how weather-like the
            # row looks.
            rescued=(
                not flags[index]
                and ungated[index] is not None
                and ungated[index] >= bundle.threshold
            ),
            cause=causes[index],
            reanalysis_offset=None if offsets is None else cell_value(offsets[index]),
            blamed=blamed[index],
            blame_confidence=blame_confidence[index],
        )
        for index in range(rows)
    ]


def history_for(bundle: ModelBundle, station_id: str) -> pl.DataFrame:
    """The station's earlier record, which seeds a window's climatology reference.

    Refused when absent rather than scored without: a window scored with no
    history has every climatology z null, the channels that read z go quiet,
    and the answer is a well-formed verdict calmer than the measured detector
    would give -- the live failure in BLOCKERS 2026-09-24.
    """
    history = bundle.histories.get(station_id)
    if history is None:
        raise ValueError(
            f"this bundle carries no history for {station_id}, so a live window's "
            f"climatology reference would start empty and every verdict would read "
            f"calmer than the detector that was measured. Rebuild it with the "
            f"current training runner."
        )
    return history


def _gate_for(
    bundle: ModelBundle, station_id: str, features: pl.DataFrame, *, rows: int
) -> tuple[pl.Series, dict[str, pl.Series]]:
    """The guard's `G` per row and the four §11.2 terms behind it.

    Both come from one call to `terms`, because `gate` is defined as their
    combination: computing them separately would be two passes that are entitled
    to disagree. The terms are worth carrying — §11.3's narrative quotes them,
    and the payload's `reasons` are read off them.

    A bundle with no guard yields an all-`None` gate and no terms. A `None` gate
    protects nothing, which is the honest behaviour: the score passes through
    undamped rather than being silently treated as fully protected or fully
    exposed.
    """
    guard = bundle.guards.get(station_id)
    if guard is None:
        return pl.Series("gate", [None] * rows, dtype=pl.Float64), {}

    terms = guard.terms(features)
    return combine_terms(**terms), terms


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
    blame = attribute(features, scales=scales, root_causes=tree.to_list())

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
    terms: dict[str, pl.Series],
    scores: pl.Series,
    probabilities: pl.Series,
    shares: dict[EvidenceChannel, pl.Series],
    opposing: frozenset[EvidenceChannel],
    flagged: bool,
    rescued: bool,
    cause: RootCauseType | None,
    blamed: str | None,
    blame_confidence: float | None,
    reanalysis_offset: float | None = None,
) -> Detection:
    """Build one row's answer. Pure assembly — nothing is computed here twice."""
    observed = {name: cell_value(features[name][index]) for name in MEASURED}
    derived = derive(observed)

    score = cell_value(scores[index])
    probability = cell_value(probabilities[index])
    row_shares = {channel: cell_value(series[index]) for channel, series in shares.items()}
    row_terms = {name: cell_value(series[index]) for name, series in terms.items()}

    narrative = narrate(
        NarrativeEvidence(
            station_id=station_id,
            observed=observed,
            contributions=row_shares,
            # Channel F's offset (ADR-0088), so a verdict it leads is argued in hPa.
            channel_evidence=(
                {} if reanalysis_offset is None else {"reanalysis_offset_hpa": reanalysis_offset}
            ),
            guard_terms=row_terms,
            gate=cell_value(gate[index]),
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
        evidence={channel: cell_value(series[index]) for channel, series in evidence.items()},
        ungated_score=cell_value(ungated[index]),
        gate=cell_value(gate[index]),
        guard_terms=row_terms,
        guard_verdict=guard_verdict(flagged=flagged, rescued=rescued),
        guard_reasons=guard_reasons(row_terms),
        score=score,
        calibrated_probability=probability,
        flagged=flagged,
        # An unscored row has no band of its own; §11.1's lowest band is the
        # honest display for "nothing was said", and `score` stays None beside
        # it so the two are never confused.
        severity=severity_for(score, flagged=flagged) if score is not None else Severity.NORMAL,
        contributions=row_shares,
        opposing=opposing,
        root_cause=cause,
        faulty_variable=blamed,
        attribution_confidence=blame_confidence,
        narrative=narrative.text,
        omitted=narrative.omitted,
    )
