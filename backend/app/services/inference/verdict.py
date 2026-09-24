"""One `Detection`, plus its correction and trust, as the frozen §15.1 payload.

This is the only place the internal answer meets the published contract, so the
places where the two deliberately differ — `detection_confidence`, an empty
decomposition, a gated root cause — are all reasoned about here rather than
scattered through the scoring path.
"""

from __future__ import annotations

from app.schemas.common import RootCauseType, Variable, severity_for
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
from app.services.inference.scoring import Detection


def verdict_for(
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
            flagged=row.flagged,
            severity=severity_for(score, flagged=row.flagged),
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
