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
half and returns this module's own `Detection`. `infer` adds §13's correction,
§12.3's health, §12.4's trust and assembles the frozen `InferenceVerdict`.

`infer` **refuses** a bundle that cannot correct rather than emitting
`applied=False`. The frozen `Correction` has no field separating "the gate
refused this row" from "no corrector was ever loaded", so a placeholder would
publish a missing feature as a considered refusal. `detect` stays available for
callers that genuinely only want detection.

**What this module still does not do.** It does not persist anything and it does
not decide what an alert is. Both are P7.3 and P7.5.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from app.engine.attribution import attribute
from app.engine.correction import CorrectionResult, Decision, correct
from app.engine.features import build_features
from app.engine.fusion import learned_contributions, opposing_channels
from app.engine.guard import combine_terms, damp
from app.engine.health import HealthReport, assess
from app.engine.multivariate import estimate
from app.engine.narrative import NarrativeEvidence, narrate
from app.engine.physics import dew_point, saturation_vapour_pressure, vapour_pressure
from app.engine.qc_layer0 import QCVerdict, evaluate_observation
from app.engine.root_cause import classify
from app.engine.trust import observation_trust, station_trust
from app.schemas.common import (
    EvidenceChannel,
    GuardVerdict,
    QCFlag,
    RootCauseType,
    Severity,
    Variable,
    severity_for_score,
)
from app.schemas.inference import (
    Anomaly,
    ChannelContribution,
    Correction,
    DerivedValues,
    EvidenceScores,
    Explanation,
    ExtremeGuard,
    InferenceVerdict,
    ObservedValues,
    QCFlags,
    RootCause,
    TrustScore,
)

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
            blamed=blamed[index],
            blame_confidence=blame_confidence[index],
        )
        for index in range(rows)
    ]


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
    features = build_features(observations)

    reports = _health_for(bundle, station_id, features, detections)
    health = {variable: report.health for variable, report in reports.items()}
    corrections = _corrections_for(bundle, station_id, features, health)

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
        _verdict(
            station_id=station_id,
            row=row,
            correction=_correction_at(
                corrections,
                index,
                eligible=_needs_correcting(row),
                model_version=bundle.version,
            ),
            observation=trusts[index],
            station=station,
        )
        for index, row in enumerate(detections)
    ]
    return WindowInference(verdicts=verdicts, health=reports)


def _health_for(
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


def _corrections_for(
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


def _needs_correcting(row: Detection) -> frozenset[str]:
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


def _correction_at(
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


#: Where a §11.2 guard term stops arguing for weather and starts arguing for a
#: sensor. A display cut only: it selects which term names appear in the
#: payload's `reasons`, and moves no score, no flag and no metric.
#: <!-- threshold: a display cut point, an input, not a measurement -->
_TERM_IS_AGAINST_WEATHER = 0.5

#: How each §11.2 term reads when it argues *against* this being real weather.
#: Phrased negatively because that is what a reason is — §15.1's own examples
#: are "isolated_sample" and "no_cross_variable_corroboration", not the terms
#: that were satisfied.
_TERM_REASONS = {
    "coherence": "incoherent_with_companions",
    "persistence": "isolated_sample",
    "rate": "implausible_rate_of_change",
    "corroboration": "no_cross_variable_corroboration",
}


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
) -> Detection:
    """Build one row's answer. Pure assembly — nothing is computed here twice."""
    observed = {name: _value(features[name][index]) for name in MEASURED}
    derived = _derive(observed)

    score = _value(scores[index])
    probability = _value(probabilities[index])
    row_shares = {channel: _value(series[index]) for channel, series in shares.items()}
    row_terms = {name: _value(series[index]) for name, series in terms.items()}

    narrative = narrate(
        NarrativeEvidence(
            station_id=station_id,
            observed=observed,
            contributions=row_shares,
            guard_terms=row_terms,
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
        guard_terms=row_terms,
        guard_verdict=_guard_verdict(flagged=flagged, rescued=rescued),
        guard_reasons=_guard_reasons(row_terms),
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


def _verdict(
    *,
    station_id: str,
    row: Detection,
    correction: Correction,
    observation: int,
    station: int,
) -> InferenceVerdict:
    """One `Detection` plus its correction and trust, as the frozen payload."""
    score = 0.0 if row.score is None else row.score

    return InferenceVerdict(
        station_id=station_id,
        timestamp=row.timestamp,
        observed=ObservedValues(**row.observed),
        derived=DerivedValues(**row.derived),
        qc_flags=QCFlags(
            temperature=row.qc.temperature,
            pressure=row.qc.pressure,
            humidity=row.qc.humidity,
        ),
        anomaly=Anomaly(
            score=score,
            calibrated_probability=row.calibrated_probability,
            severity=severity_for_score(score),
            detection_confidence=_detection_confidence(row),
            evidence=EvidenceScores(
                **{channel.value: (value or 0.0) for channel, value in row.evidence.items()}
            ),
            extreme_guard=ExtremeGuard(
                G=row.gate or 0.0,
                verdict=row.guard_verdict,
                reasons=list(row.guard_reasons),
            ),
        ),
        # The contract requires a root cause on every row, so ADR-0046 §4's gate
        # cannot be expressed by leaving it out. It is expressed by asserting
        # nothing: UNKNOWN, no variable, zero confidence. The classifier still
        # never ran on these rows, so nothing is invented — the payload simply
        # reports that it has no diagnosis.
        root_cause=RootCause(
            type=row.root_cause or RootCauseType.UNKNOWN,
            faulty_variable=None if row.faulty_variable is None else Variable(row.faulty_variable),
            confidence=row.attribution_confidence or 0.0,
        ),
        explanation=Explanation(
            contributions=_normalised_contributions(row),
            narrative=row.narrative,
        ),
        correction=correction,
        trust_score=TrustScore(observation=observation, station=station),
    )


def _detection_confidence(row: Detection) -> float:
    """How much of the evidence was actually available on this row.

    §11.1 keeps `score`, `calibrated_probability` and `detection_confidence`
    apart, and the schema's own docstring forbids merging them. §15.1's worked
    example happens to show this field equal to the calibrated probability, and
    the Day-2 mock copied that — but reading it as a *rule* would ship two names
    for one number, which is the conflation §11.1 exists to prevent. The
    divergence from §15.1's example is recorded in `docs/DECISIONS.md`.

    So it answers a different question: what fraction of the five channels
    actually spoke. A row three channels were silent on is a row this system is
    less sure about, whatever score the two that spoke produced — and that is
    not visible anywhere else in the payload.
    """
    if not row.evidence:
        return 0.0
    spoke = sum(value is not None for value in row.evidence.values())
    return spoke / len(row.evidence)


def _normalised_contributions(row: Detection) -> list[ChannelContribution]:
    """§11.3's decomposition as the contract wants it — or nothing at all.

    The contract requires the shares to sum to one, and `learned_contributions`
    returns `None` on a row with nothing to decompose. An even split there would
    invent an explanation, so such a row carries an **empty** decomposition
    instead: the schema permits it, and an empty list says "no explanation"
    where five equal bars would say "every channel contributed equally".
    """
    shares = {channel: value for channel, value in row.contributions.items() if value is not None}
    if not shares:
        return []
    return [ChannelContribution(channel=channel, weight=value) for channel, value in shares.items()]


def _guard_verdict(*, flagged: bool, rescued: bool) -> GuardVerdict:
    """§11.2's call, defined so that each member means something checkable.

    `SENSOR_FAULT` is §15.1's own example value and is what a flagged row gets.
    `GENUINE_EXTREME` is reserved for rows the guard actually **rescued** — the
    fusion alone would have flagged them and the damping pulled them back under
    the same operating point. Anything else is `INDETERMINATE`, which is the
    honest answer for an ordinary calm row: the guard exists to adjudicate
    excursions, and it has said nothing about a reading that was never in
    question.

    Calling every unflagged row `GENUINE_EXTREME` would be the tempting
    alternative and it would be false for almost all of them.
    """
    if flagged:
        return GuardVerdict.SENSOR_FAULT
    return GuardVerdict.GENUINE_EXTREME if rescued else GuardVerdict.INDETERMINATE


def _guard_reasons(terms: dict[str, float | None]) -> tuple[str, ...]:
    """Which §11.2 terms argue against this being real weather.

    Named in a fixed order rather than dictionary order, so two identical rows
    cannot produce two different payloads.
    """
    return tuple(
        reason
        for name, reason in _TERM_REASONS.items()
        if (value := terms.get(name)) is not None and value < _TERM_IS_AGAINST_WEATHER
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
