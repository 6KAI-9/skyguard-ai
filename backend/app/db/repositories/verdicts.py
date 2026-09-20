"""Writing down what the engine said, and raising an alert when it flagged.

P7.3 built `inference_verdicts` and `alerts` and deliberately left them empty —
there was no caller, and inventing one would have meant guessing at handler
signatures the frozen contract already fixes. This is that caller.

**The payload is the record; the columns are its index** (ADR-0053 §4). The
whole frozen `InferenceVerdict` is stored as JSON and round-trips to an equal
object; the scalars beside it exist so that "every CRITICAL alert at this
station last week" is a query rather than a scan that deserialises thirty
thousand documents. They are derived from the payload *here*, in one place, so
the two cannot drift by being filled from different sources.

**An alert is raised by the operating point, not by the severity band.** The
rule is `score >= bundle.threshold`, which is exactly the rule ADR-0051 wired
into serving: the flag is read off the damped score at the bundle's ungated
threshold. Severity bands are a presentation layer (§11.1), and alerting off
them would raise alerts for rows the detector did not flag — every false-alarm
number in `benchmarks/results/` describes the operating point, so an alert
stream driven by anything else would not be the system that was measured.
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.schemas.inference import InferenceVerdict

_INSERT_VERDICT = text(
    "INSERT INTO inference_verdicts (observation_id, station_id, observed_at, model_version, "
    "anomaly_score, calibrated_probability, severity, detection_confidence, guard_g, "
    "guard_verdict, root_cause, faulty_variable, root_cause_confidence, trust_observation, "
    "trust_station, correction_applied, payload) "
    "VALUES (:observation_id, :station_id, :observed_at, :model_version, :anomaly_score, "
    ":calibrated_probability, :severity, :detection_confidence, :guard_g, :guard_verdict, "
    ":root_cause, :faulty_variable, :root_cause_confidence, :trust_observation, "
    ":trust_station, :correction_applied, :payload)"
)

_INSERT_ALERT = text(
    "INSERT INTO alerts (id, verdict_id, station_id, raised_at, severity, root_cause, "
    "faulty_variable, anomaly_score) "
    "VALUES (:id, :verdict_id, :station_id, :raised_at, :severity, :root_cause, "
    ":faulty_variable, :anomaly_score)"
)


async def store_verdict(
    session: AsyncSession,
    *,
    observation_id: int,
    verdict: InferenceVerdict,
    model_version: str,
) -> int:
    """Record one verdict and return its id.

    Uniqueness is `(observation_id, model_version)` (ADR-0053 §4), so replaying
    the same window through the same bundle collides rather than doubling the
    record, and a new bundle re-judging an old reading writes a new row beside
    the old one.
    """
    faulty = verdict.root_cause.faulty_variable

    await session.execute(
        _INSERT_VERDICT,
        {
            "observation_id": observation_id,
            "station_id": verdict.station_id,
            "observed_at": verdict.timestamp,
            "model_version": model_version,
            "anomaly_score": verdict.anomaly.score,
            "calibrated_probability": verdict.anomaly.calibrated_probability,
            "severity": verdict.anomaly.severity.value,
            "detection_confidence": verdict.anomaly.detection_confidence,
            "guard_g": verdict.anomaly.extreme_guard.G,
            "guard_verdict": verdict.anomaly.extreme_guard.verdict.value,
            "root_cause": verdict.root_cause.type.value,
            "faulty_variable": None if faulty is None else faulty.value,
            "root_cause_confidence": verdict.root_cause.confidence,
            "trust_observation": verdict.trust_score.observation,
            "trust_station": verdict.trust_score.station,
            "correction_applied": verdict.correction.applied,
            "payload": verdict.model_dump_json(),
        },
    )

    identifier = await session.scalar(
        text(
            "SELECT id FROM inference_verdicts WHERE observation_id = :observation_id "
            "AND model_version = :model_version"
        ),
        {"observation_id": observation_id, "model_version": model_version},
    )
    return int(identifier)


async def raise_alert(session: AsyncSession, *, verdict_id: int, verdict: InferenceVerdict) -> str:
    """Raise the alert for a flagged verdict and return its handle.

    The handle is derived from the verdict's own id rather than generated, so it
    is stable, unique without a second sequence, and traceable: `ALERT-000042`
    is the alert for verdict 42, and anyone reading one in a support thread can
    find the other. A random id would be none of those things and would still
    have to be stored.
    """
    faulty = verdict.root_cause.faulty_variable
    alert_id = f"ALERT-{verdict_id:06d}"

    await session.execute(
        _INSERT_ALERT,
        {
            "id": alert_id,
            "verdict_id": verdict_id,
            "station_id": verdict.station_id,
            "raised_at": verdict.timestamp,
            "severity": verdict.anomaly.severity.value,
            "root_cause": verdict.root_cause.type.value,
            "faulty_variable": None if faulty is None else faulty.value,
            "anomaly_score": verdict.anomaly.score,
        },
    )
    return alert_id
