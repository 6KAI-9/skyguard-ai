"""Deterministic fixtures behind the Day-2 mock server.

Five teammates build against these for two weeks (§15.1), so the governing
property is **determinism**: same request, same bytes, every time, on every
machine. Nothing here reads the clock, the database, or a random source. A mock
that drifts is worse than no mock, because the bug it produces looks like a
frontend bug.

These are *shapes to build against*, not measurements. Every number is invented
and none of it may ever be copied into a document — §14.6 and §1.1 reserve that
for `benchmarks/results/*.json`. The canonical verdict below is §15.1's own
worked example, so the mock, the roadmap and the contract test all show the same
payload rather than three plausible variants of it.

This module is replaced, not extended, when the real engine lands at P6.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.schemas.alerts import AlertDetail, AlertSummary
from app.schemas.common import (
    EvidenceChannel,
    FaultType,
    GuardVerdict,
    PressureReference,
    QCFlag,
    RootCauseType,
    Severity,
    SeverityBand,
    Variable,
)
from app.schemas.faultlab import FaultScenario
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
from app.schemas.stations import (
    DigitalTwinProfile,
    StationDetail,
    StationSummary,
)
from app.schemas.system import LoadedModel, ModelMetricSnapshot, ModelStatus

#: The fixed instant every fixture is expressed at. §15.1's example uses it, so
#: the mock's "now" and the roadmap's "now" are the same moment.
FIXTURE_NOW = datetime(2026, 9, 15, 9, 30, tzinfo=UTC)

#: A small network spanning the climate zones §6.2 vendors for. Six is enough to
#: exceed the network-consistency minimum of five and still allow a demo of the
#: insufficient-coverage path by filtering one out.
STATIONS: tuple[StationSummary, ...] = (
    StationSummary(
        id="AWS-042",
        name="Nagpur",
        latitude=21.146,
        longitude=79.088,
        elevation_m=310.0,
        climate_zone="inland arid",
        status=Severity.CRITICAL,
        health=54,
        trust=61,
        last_reported_at=FIXTURE_NOW,
    ),
    StationSummary(
        id="AWS-011",
        name="Chennai Coastal",
        latitude=13.083,
        longitude=80.270,
        elevation_m=6.0,
        climate_zone="coastal humid",
        status=Severity.NORMAL,
        health=96,
        trust=94,
        last_reported_at=FIXTURE_NOW,
    ),
    StationSummary(
        id="AWS-019",
        name="Shillong",
        latitude=25.578,
        longitude=91.893,
        elevation_m=1496.0,
        climate_zone="monsoon-heavy",
        status=Severity.WATCH,
        health=81,
        trust=79,
        last_reported_at=FIXTURE_NOW,
    ),
    StationSummary(
        id="AWS-027",
        name="Leh",
        latitude=34.153,
        longitude=77.577,
        elevation_m=3500.0,
        climate_zone="high altitude",
        status=Severity.NORMAL,
        health=91,
        trust=90,
        last_reported_at=FIXTURE_NOW,
    ),
    StationSummary(
        id="AWS-005",
        name="Jaisalmer",
        latitude=26.915,
        longitude=70.923,
        elevation_m=225.0,
        climate_zone="inland arid",
        status=Severity.NORMAL,
        health=88,
        trust=87,
        last_reported_at=FIXTURE_NOW,
    ),
    StationSummary(
        id="AWS-063",
        name="Kochi",
        latitude=9.931,
        longitude=76.267,
        elevation_m=3.0,
        climate_zone="coastal humid",
        status=Severity.SUSPICIOUS,
        health=72,
        trust=68,
        last_reported_at=FIXTURE_NOW,
    ),
)

STATIONS_BY_ID: dict[str, StationSummary] = {s.id: s for s in STATIONS}

#: Temperature at FIXTURE_NOW per station. AWS-042 is the spiking one, and its
#: distance from the others is what makes the network-consistency panel show
#: something worth looking at.
NETWORK_TEMPERATURES: dict[str, float] = {
    "AWS-042": 55.2,
    "AWS-011": 30.9,
    "AWS-019": 24.4,
    "AWS-027": 18.1,
    "AWS-005": 33.6,
    "AWS-063": 31.2,
}

#: §15.1's worked example, as objects. The one verdict the whole contract is
#: written around.
CANONICAL_VERDICT = InferenceVerdict(
    station_id="AWS-042",
    timestamp=FIXTURE_NOW,
    observed=ObservedValues(temperature=55.2, pressure=1006.2, humidity=72.1),
    derived=DerivedValues(dew_point=48.9, vapour_pressure=113.4),
    qc_flags=QCFlags(temperature=QCFlag.DOUBTFUL),
    anomaly=Anomaly(
        score=0.981,
        calibrated_probability=0.967,
        severity=Severity.CRITICAL,
        detection_confidence=0.967,
        evidence=EvidenceScores(
            statistical=0.94,
            isolation=0.88,
            temporal=0.99,
            coherence=1.00,
            persistence=0.10,
        ),
        extreme_guard=ExtremeGuard(
            G=0.04,
            verdict=GuardVerdict.SENSOR_FAULT,
            reasons=[
                "isolated_sample",
                "vapour_pressure_discontinuity",
                "no_cross_variable_corroboration",
            ],
        ),
    ),
    root_cause=RootCause(
        type=RootCauseType.SPIKE,
        faulty_variable=Variable.TEMPERATURE,
        confidence=0.94,
    ),
    explanation=Explanation(
        contributions=[
            ChannelContribution(channel=EvidenceChannel.COHERENCE, weight=0.41),
            ChannelContribution(channel=EvidenceChannel.TEMPORAL, weight=0.33),
            ChannelContribution(channel=EvidenceChannel.STATISTICAL, weight=0.19),
            ChannelContribution(channel=EvidenceChannel.ISOLATION, weight=0.05),
            ChannelContribution(channel=EvidenceChannel.PERSISTENCE, weight=0.02),
        ],
        narrative=(
            "Temperature reported 55.2 °C against an expected 31.8 °C. Humidity did not "
            "change, which would require atmospheric water vapour to have tripled in one "
            "minute — physically impossible."
        ),
    ),
    correction=Correction(
        applied=True,
        value=31.7,
        confidence=0.94,
        prediction_interval=(30.9, 32.5),
        method="ensemble_v1",
        model_version="skyguard-temporal-lgbm-1.2.0",
    ),
    trust_score=TrustScore(observation=22, station=61),
)

ALERTS: tuple[AlertSummary, ...] = (
    AlertSummary(
        id="ALERT-0001",
        station_id="AWS-042",
        raised_at=FIXTURE_NOW,
        severity=Severity.CRITICAL,
        root_cause=RootCauseType.SPIKE,
        faulty_variable=Variable.TEMPERATURE,
        anomaly_score=0.981,
    ),
    AlertSummary(
        id="ALERT-0002",
        station_id="AWS-063",
        raised_at=FIXTURE_NOW - timedelta(hours=3),
        severity=Severity.SUSPICIOUS,
        root_cause=RootCauseType.DRIFT,
        faulty_variable=Variable.HUMIDITY,
        anomaly_score=0.74,
        acknowledged=True,
    ),
    AlertSummary(
        id="ALERT-0003",
        station_id="AWS-019",
        raised_at=FIXTURE_NOW - timedelta(hours=11),
        severity=Severity.WATCH,
        root_cause=RootCauseType.FROZEN,
        faulty_variable=Variable.PRESSURE,
        anomaly_score=0.41,
    ),
)

ALERTS_BY_ID: dict[str, AlertSummary] = {a.id: a for a in ALERTS}

SCENARIOS: tuple[FaultScenario, ...] = (
    FaultScenario(
        id="spike-ladder",
        name="Temperature spike ladder",
        description="Single-sample excursions at k ∈ {3, 6, 12, 25}·sigma_r (§9.1).",
        fault_type=FaultType.SPIKE,
        severity_bands=[
            SeverityBand.MILD,
            SeverityBand.MODERATE,
            SeverityBand.SEVERE,
            SeverityBand.GROSS,
        ],
        variables=[Variable.TEMPERATURE],
    ),
    FaultScenario(
        id="slow-drift",
        name="Slow hygrometer drift",
        description="Gradual same-sign residual; includes a genuinely hard slow case (§9.1).",
        fault_type=FaultType.DRIFT,
        severity_bands=[SeverityBand.MILD, SeverityBand.MODERATE],
        variables=[Variable.HUMIDITY],
    ),
    FaultScenario(
        id="comms-blackout",
        name="Communication blackout",
        description="All variables absent, no heartbeat, D ∈ {1, 6, 24} h (§9.1).",
        fault_type=FaultType.COMMUNICATION,
        severity_bands=[SeverityBand.SEVERE, SeverityBand.GROSS],
        variables=[],
    ),
    FaultScenario(
        id="sealed-test-suite",
        name="Sealed test suite",
        description="The held-out evaluation suite. Not injectable — §1.1 forbids touching it.",
        fault_type=FaultType.MULTIVARIATE,
        severity_bands=[SeverityBand.MODERATE, SeverityBand.SEVERE],
        variables=[Variable.TEMPERATURE, Variable.HUMIDITY],
        sealed=True,
    ),
)


def station_detail(station: StationSummary) -> StationDetail:
    """Detail view for one station. Pure function of the summary — no clock, no I/O."""
    return StationDetail(
        station=station,
        pressure_reference=PressureReference.MSL,
        profile=DigitalTwinProfile(
            observations_used=52_560,
            trained_at=FIXTURE_NOW - timedelta(days=7),
            diurnal_amplitude_c=9.4,
            residual_scale={
                Variable.TEMPERATURE: 0.82,
                Variable.PRESSURE: 0.41,
                Variable.HUMIDITY: 3.10,
            },
        ),
        health_by_variable={
            Variable.TEMPERATURE: max(0, station.health - 30),
            Variable.PRESSURE: station.health,
            Variable.HUMIDITY: station.health,
        },
    )


def alert_detail(alert: AlertSummary) -> AlertDetail:
    """The full XAI payload for an alert.

    Every alert carries the canonical verdict with its station id and timestamp
    swapped in. Fabricating a distinct plausible verdict per alert would mean
    inventing evidence breakdowns, and an invented breakdown that happens to
    look convincing is the thing §1.1 is most concerned about.
    """
    verdict = CANONICAL_VERDICT.model_copy(
        update={"station_id": alert.station_id, "timestamp": alert.raised_at}
    )
    return AlertDetail(alert=alert, verdict=verdict)


MODEL_STATUS = ModelStatus(
    models=[
        LoadedModel(
            name="skyguard-temporal-lgbm",
            version="0.0.0-mock",
            trained_at=None,
            station_id=None,
            metrics=[
                ModelMetricSnapshot(
                    name="placeholder",
                    value=0.0,
                    source="benchmarks/results/.gitkeep",
                    severity_band=None,
                )
            ],
        )
    ],
    #: False, and truthfully so: there is no trained model until P3. A mock that
    #: claimed otherwise would let the dashboard ship a "model loaded" badge
    #: nobody ever verified.
    temporal_model_loaded=False,
)
