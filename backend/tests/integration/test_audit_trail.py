"""§13.3's governance, tested where it is actually enforced: in the database.

> Every correction row stores: `observation_id, raw_value, corrected_value,
> method, confidence, prediction_interval, reason_text, model_version,
> created_at`. Raw is **never** mutated. A human override writes a `feedback`
> row; it does not edit history either. The audit trail is queryable and
> exportable.

ADR-0005 made the *raw observation* append-only and proved it with triggers
rather than with ORM manners. P7.3 extends the same argument to everything the
serving path writes, because §13.3's second sentence is about history in
general, not about `observations` alone: an alert whose `acknowledged` flag is
UPDATEd in place has had its history edited exactly as surely as a mutated
reading would. So acknowledgement and the human verdict are not columns here.
They are `feedback` rows, and the current state is read off the latest one.

Every test below writes raw SQL against a really-migrated database, which is
the only way to test a guarantee that must hold for callers who never touch our
ORM — a maintenance script, a `psql` session, or next year's teammate.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.exc import DatabaseError

from app.db.repositories.audit import correction_audit, export_csv, export_json
from app.db.session import create_sync_engine
from app.schemas.common import (
    EvidenceChannel,
    GuardVerdict,
    RootCauseType,
    Variable,
    severity_for,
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

BACKEND = Path(__file__).resolve().parents[2]

STATION = "AWS-042"
OBSERVED_AT = datetime(2026, 9, 20, 9, 30, tzinfo=UTC)
MODEL_VERSION = "skyguard-bundle-0.1.0"

#: §13.3's list, transcribed from the roadmap rather than from the code. If the
#: export and this list disagree, the export is wrong — that is the direction
#: the dependency has to run, or the test only proves the code agrees with
#: itself.
SECTION_13_3_FIELDS = (
    "observation_id",
    "raw_value",
    "corrected_value",
    "method",
    "confidence",
    "prediction_interval",
    "reason_text",
    "model_version",
    "created_at",
)


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    """A migrated SQLite database, built the way production is built."""
    database_url = f"sqlite:///{(tmp_path / 'skyguard.db').as_posix()}"
    command.upgrade(_alembic_config(database_url), "head")
    return create_sync_engine(database_url)


def _verdict(score: float = 0.981, *, applied: bool = True) -> InferenceVerdict:
    """A valid frozen verdict.

    The severity comes from `severity_for` rather than being written in:
    the contract validates the two against each other, so hardcoding a band
    would make this helper a restatement of the rule it is meant to exercise.
    """
    return InferenceVerdict(
        station_id=STATION,
        timestamp=OBSERVED_AT,
        observed=ObservedValues(temperature=55.2, pressure=1006.2, humidity=72.1),
        derived=DerivedValues(dew_point=48.9, vapour_pressure=113.4),
        qc_flags=QCFlags(),
        anomaly=Anomaly(
            score=score,
            calibrated_probability=0.967,
            # Every caller passes a score far above any operating point; this
            # helper builds a flagged verdict, which is what an audit trail is of.
            flagged=True,
            severity=severity_for(score, flagged=True),
            detection_confidence=0.8,
            evidence=EvidenceScores(
                statistical=0.94,
                isolation=0.88,
                temporal=0.99,
                coherence=1.0,
                persistence=0.10,
                reanalysis=0.0,
            ),
            extreme_guard=ExtremeGuard(
                G=0.04,
                verdict=GuardVerdict.SENSOR_FAULT,
                reasons=["isolated_sample"],
            ),
        ),
        root_cause=RootCause(
            type=RootCauseType.SPIKE,
            faulty_variable=Variable.TEMPERATURE,
            confidence=0.94,
        ),
        explanation=Explanation(
            contributions=[
                ChannelContribution(channel=EvidenceChannel.COHERENCE, weight=0.6),
                ChannelContribution(channel=EvidenceChannel.TEMPORAL, weight=0.4),
            ],
            narrative="Temperature reported 55.2 °C against an expected 31.8 °C.",
        ),
        correction=Correction(
            applied=applied,
            value=31.7 if applied else None,
            confidence=0.94 if applied else None,
            prediction_interval=(30.9, 32.5) if applied else None,
            method="ensemble_v1" if applied else None,
            model_version=MODEL_VERSION if applied else None,
        ),
        trust_score=TrustScore(observation=22, station=61),
    )


def _seed_observation(engine: Engine, *, at: datetime = OBSERVED_AT) -> int:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT OR IGNORE INTO stations (id, name, latitude, longitude, elevation_m) "
                "VALUES (:id, :name, :lat, :lon, :elev)"
            ),
            {"id": STATION, "name": "Test Station", "lat": 19.09, "lon": 72.87, "elev": 14.0},
        )
        conn.execute(
            text(
                "INSERT INTO observations (station_id, observed_at, temperature_c, "
                "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                "VALUES (:s, :at, 55.2, 1006.2, 'MSL', 72.1, 'test')"
            ),
            {"s": STATION, "at": at},
        )
        return int(
            conn.execute(
                text("SELECT id FROM observations WHERE station_id = :s AND observed_at = :at"),
                {"s": STATION, "at": at},
            ).scalar_one()
        )


def _insert_verdict(
    engine: Engine,
    observation_id: int,
    verdict: InferenceVerdict,
    *,
    model_version: str = MODEL_VERSION,
) -> int:
    faulty = verdict.root_cause.faulty_variable
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO inference_verdicts (observation_id, station_id, observed_at, "
                "model_version, anomaly_score, calibrated_probability, severity, "
                "detection_confidence, guard_g, guard_verdict, root_cause, faulty_variable, "
                "root_cause_confidence, trust_observation, trust_station, correction_applied, "
                "payload) VALUES (:obs, :station, :at, :version, :score, :prob, :severity, "
                ":detconf, :g, :guard, :cause, :variable, :causeconf, :trust_obs, "
                ":trust_station, :applied, :payload)"
            ),
            {
                "obs": observation_id,
                "station": verdict.station_id,
                "at": verdict.timestamp,
                "version": model_version,
                "score": verdict.anomaly.score,
                "prob": verdict.anomaly.calibrated_probability,
                "severity": verdict.anomaly.severity.value,
                "detconf": verdict.anomaly.detection_confidence,
                "g": verdict.anomaly.extreme_guard.G,
                "guard": verdict.anomaly.extreme_guard.verdict.value,
                "cause": verdict.root_cause.type.value,
                "variable": faulty.value if faulty is not None else None,
                "causeconf": verdict.root_cause.confidence,
                "trust_obs": verdict.trust_score.observation,
                "trust_station": verdict.trust_score.station,
                "applied": verdict.correction.applied,
                "payload": json.dumps(verdict.model_dump(mode="json")),
            },
        )
        return int(conn.execute(text("SELECT max(id) FROM inference_verdicts")).scalar_one())


def _insert_alert(engine: Engine, verdict_id: int, verdict: InferenceVerdict, alert_id: str) -> str:
    faulty = verdict.root_cause.faulty_variable
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO alerts (id, verdict_id, station_id, raised_at, severity, "
                "root_cause, faulty_variable, anomaly_score) "
                "VALUES (:id, :vid, :station, :at, :severity, :cause, :variable, :score)"
            ),
            {
                "id": alert_id,
                "vid": verdict_id,
                "station": verdict.station_id,
                "at": verdict.timestamp,
                "severity": verdict.anomaly.severity.value,
                "cause": verdict.root_cause.type.value,
                "variable": faulty.value if faulty is not None else None,
                "score": verdict.anomaly.score,
            },
        )
    return alert_id


def _insert_correction(
    engine: Engine,
    observation_id: int,
    *,
    raw_value: float | None = 55.2,
    proposed_value: float = 31.7,
    reason_text: str = "coherence and temporal both flagged temperature",
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO corrections (observation_id, variable, raw_value, proposed_value, "
                "method, model_version, confidence, pi_lower, pi_upper, reason_text) "
                "VALUES (:obs, 'temperature', :raw, :value, 'ensemble_v1', :version, 0.94, "
                "30.9, 32.5, :reason)"
            ),
            {
                "obs": observation_id,
                "raw": raw_value,
                "value": proposed_value,
                "version": MODEL_VERSION,
                "reason": reason_text,
            },
        )


def _insert_feedback(
    engine: Engine, alert_id: str, decision: str, *, note: str | None = None
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO feedback (alert_id, decision, note, reviewer) "
                "VALUES (:alert, :decision, :note, 'duty-forecaster')"
            ),
            {"alert": alert_id, "decision": decision, "note": note},
        )


# ---------------------------------------------------------------------------
# The migration
# ---------------------------------------------------------------------------

SERVING_TABLES = {"inference_verdicts", "alerts", "sensor_health", "feedback"}


def _table_names(engine: Engine) -> set[str]:
    with engine.connect() as conn:
        return {
            row[0]
            for row in conn.execute(text("SELECT name FROM sqlite_master WHERE type = 'table'"))
        }


def test_the_migration_creates_every_table_the_serving_path_writes(engine: Engine) -> None:
    assert _table_names(engine) >= SERVING_TABLES


def test_the_core_three_survive_the_second_migration(engine: Engine) -> None:
    """0002 extends the spine; it does not rebuild it."""
    assert {"stations", "observations", "corrections"} <= _table_names(engine)


def test_downgrading_one_revision_leaves_the_spine_intact(tmp_path: Path) -> None:
    """A migration that cannot be reversed is a migration nobody dares run."""
    database_url = f"sqlite:///{(tmp_path / 'roundtrip.db').as_posix()}"
    config = _alembic_config(database_url)

    command.upgrade(config, "head")
    command.downgrade(config, "0001")

    engine = create_sync_engine(database_url)
    names = _table_names(engine)

    assert not (SERVING_TABLES & names), "the serving tables should be gone"
    assert {"stations", "observations", "corrections"} <= names, "the spine should remain"


def test_the_correction_table_carries_every_field_section_13_3_names(engine: Engine) -> None:
    """`raw_value` and `reason_text` are named by §13.3 and were not in 0001."""
    with engine.connect() as conn:
        columns = {row[1] for row in conn.execute(text("PRAGMA table_info(corrections)"))}

    assert "raw_value" in columns
    assert "reason_text" in columns


def test_the_human_decision_column_is_gone_from_corrections(engine: Engine) -> None:
    """§13.3: a human override writes a `feedback` row. A nullable decision
    column on `corrections` is an invitation to UPDATE history instead."""
    with engine.connect() as conn:
        columns = {row[1] for row in conn.execute(text("PRAGMA table_info(corrections)"))}

    assert "human_decision" not in columns


# ---------------------------------------------------------------------------
# Append-only, enforced by the database, for everything history is made of
# ---------------------------------------------------------------------------


def test_a_verdict_cannot_be_updated(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    verdict_id = _insert_verdict(engine, observation_id, _verdict())

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(
            text("UPDATE inference_verdicts SET anomaly_score = 0.1 WHERE id = :id"),
            {"id": verdict_id},
        )


def test_a_verdict_cannot_be_deleted(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    verdict_id = _insert_verdict(engine, observation_id, _verdict())

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("DELETE FROM inference_verdicts WHERE id = :id"), {"id": verdict_id})


def test_a_correction_cannot_be_updated(engine: Engine) -> None:
    """The audit trail is the record of what we proposed, not of what we now think."""
    observation_id = _seed_observation(engine)
    _insert_correction(engine, observation_id)

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("UPDATE corrections SET proposed_value = 99.9"))


def test_an_alert_cannot_be_updated(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    verdict_id = _insert_verdict(engine, observation_id, verdict)
    alert_id = _insert_alert(engine, verdict_id, verdict, "ALERT-0001")

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("UPDATE alerts SET severity = 'NORMAL' WHERE id = :id"), {"id": alert_id})


def test_feedback_cannot_be_updated(engine: Engine) -> None:
    """An operator who changes their mind writes a second row. Both are the record."""
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    verdict_id = _insert_verdict(engine, observation_id, verdict)
    alert_id = _insert_alert(engine, verdict_id, verdict, "ALERT-0001")
    _insert_feedback(engine, alert_id, "confirmed")

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("UPDATE feedback SET decision = 'false_alarm'"))


def test_a_health_sample_cannot_be_updated(engine: Engine) -> None:
    """A health series is a series. Revising yesterday's point erases the drift."""
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT OR IGNORE INTO stations (id, name, latitude, longitude, elevation_m) "
                "VALUES (:id, 'Test Station', 19.09, 72.87, 14.0)"
            ),
            {"id": STATION},
        )
        conn.execute(
            text(
                "INSERT INTO sensor_health (station_id, variable, computed_at, health, "
                "degradation_risk, penalties) VALUES (:s, 'temperature', :at, 61, 'LOW', '{}')"
            ),
            {"s": STATION, "at": OBSERVED_AT},
        )

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("UPDATE sensor_health SET health = 100"))


def test_a_human_override_writes_a_row_and_leaves_the_alert_as_raised(engine: Engine) -> None:
    """The §13.3 sentence, end to end: the override is recorded, history is not edited."""
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    verdict_id = _insert_verdict(engine, observation_id, verdict)
    alert_id = _insert_alert(engine, verdict_id, verdict, "ALERT-0001")

    _insert_feedback(engine, alert_id, "false_alarm", note="station was being serviced")

    with engine.connect() as conn:
        severity = conn.execute(
            text("SELECT severity FROM alerts WHERE id = :id"), {"id": alert_id}
        ).scalar_one()
        decisions = [
            row[0]
            for row in conn.execute(
                text("SELECT decision FROM feedback WHERE alert_id = :id ORDER BY id"),
                {"id": alert_id},
            )
        ]

    assert severity == verdict.anomaly.severity.value, "the alert as raised is untouched"
    assert decisions == ["false_alarm"]


def test_an_operator_may_change_their_mind_and_both_rows_survive(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    verdict_id = _insert_verdict(engine, observation_id, verdict)
    alert_id = _insert_alert(engine, verdict_id, verdict, "ALERT-0001")

    _insert_feedback(engine, alert_id, "confirmed")
    _insert_feedback(engine, alert_id, "genuine")

    with engine.connect() as conn:
        decisions = [
            row[0]
            for row in conn.execute(
                text("SELECT decision FROM feedback WHERE alert_id = :id ORDER BY id"),
                {"id": alert_id},
            )
        ]

    assert decisions == ["confirmed", "genuine"]


# ---------------------------------------------------------------------------
# Referential integrity and the duplicate rules
# ---------------------------------------------------------------------------


def test_feedback_cannot_reference_an_alert_that_does_not_exist(engine: Engine) -> None:
    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(text("INSERT INTO feedback (alert_id, decision) VALUES ('NOPE', 'confirmed')"))


def test_a_feedback_decision_outside_the_closed_set_is_rejected(engine: Engine) -> None:
    """The three labels are training signal (§13.5). Free text cannot be counted."""
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    verdict_id = _insert_verdict(engine, observation_id, verdict)
    alert_id = _insert_alert(engine, verdict_id, verdict, "ALERT-0001")

    with pytest.raises(DatabaseError), engine.begin() as conn:
        conn.execute(
            text("INSERT INTO feedback (alert_id, decision) VALUES (:id, 'probably_fine')"),
            {"id": alert_id},
        )


def test_one_bundle_cannot_judge_the_same_observation_twice(engine: Engine) -> None:
    """Replaying the same window through the same bundle must not double the record."""
    observation_id = _seed_observation(engine)
    _insert_verdict(engine, observation_id, _verdict())

    with pytest.raises(DatabaseError):
        _insert_verdict(engine, observation_id, _verdict())


def test_a_new_bundle_may_re_judge_an_observation(engine: Engine) -> None:
    """Re-judging under a new model version is a new row, not an overwrite —
    which is the only way to show what the old bundle said and what changed."""
    observation_id = _seed_observation(engine)
    _insert_verdict(engine, observation_id, _verdict())
    _insert_verdict(engine, observation_id, _verdict(), model_version="skyguard-bundle-0.2.0")

    with engine.connect() as conn:
        count = conn.execute(
            text("SELECT count(*) FROM inference_verdicts WHERE observation_id = :id"),
            {"id": observation_id},
        ).scalar_one()

    assert count == 2


def test_one_alert_per_verdict(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    verdict_id = _insert_verdict(engine, observation_id, verdict)
    _insert_alert(engine, verdict_id, verdict, "ALERT-0001")

    with pytest.raises(DatabaseError):
        _insert_alert(engine, verdict_id, verdict, "ALERT-0002")


# ---------------------------------------------------------------------------
# The stored payload is the verdict, exactly
# ---------------------------------------------------------------------------


def test_the_stored_payload_reconstructs_the_frozen_verdict(engine: Engine) -> None:
    """The columns beside it are an index. This is the record."""
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    _insert_verdict(engine, observation_id, verdict)

    with engine.connect() as conn:
        payload = conn.execute(
            text("SELECT payload FROM inference_verdicts WHERE observation_id = :id"),
            {"id": observation_id},
        ).scalar_one()

    assert InferenceVerdict.model_validate(json.loads(payload)) == verdict


def test_the_indexed_columns_agree_with_the_payload_they_index(engine: Engine) -> None:
    """Two representations of one fact drift unless something checks. This checks."""
    observation_id = _seed_observation(engine)
    verdict = _verdict()
    _insert_verdict(engine, observation_id, verdict)

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT anomaly_score, severity, root_cause, faulty_variable, "
                "trust_observation, payload FROM inference_verdicts WHERE observation_id = :id"
            ),
            {"id": observation_id},
        ).one()

    stored = InferenceVerdict.model_validate(json.loads(row.payload))

    assert row.anomaly_score == pytest.approx(stored.anomaly.score)
    assert row.severity == stored.anomaly.severity.value
    assert row.root_cause == stored.root_cause.type.value
    assert row.faulty_variable == stored.root_cause.faulty_variable
    assert row.trust_observation == stored.trust_score.observation


# ---------------------------------------------------------------------------
# "Queryable and exportable" — §13.3's last sentence
# ---------------------------------------------------------------------------


def test_the_audit_query_returns_a_row_per_correction(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    _insert_correction(engine, observation_id)

    rows = correction_audit(engine)

    assert len(rows) == 1
    assert rows[0].observation_id == observation_id
    assert rows[0].raw_value == pytest.approx(55.2)
    assert rows[0].corrected_value == pytest.approx(31.7)
    assert rows[0].prediction_interval == pytest.approx((30.9, 32.5))


def test_the_audit_query_filters_by_station_and_window(engine: Engine) -> None:
    first = _seed_observation(engine)
    second = _seed_observation(engine, at=OBSERVED_AT + timedelta(hours=2))
    _insert_correction(engine, first, proposed_value=31.7)
    _insert_correction(engine, second, proposed_value=32.4)

    within = correction_audit(
        engine,
        station_id=STATION,
        start=OBSERVED_AT + timedelta(hours=1),
        end=OBSERVED_AT + timedelta(hours=3),
    )
    elsewhere = correction_audit(engine, station_id="AWS-999")

    assert [row.corrected_value for row in within] == [pytest.approx(32.4)]
    assert elsewhere == []


def test_a_correction_with_no_raw_value_is_still_auditable(engine: Engine) -> None:
    """A MISSING reading has nothing to put in `raw_value`, and the audit row
    must say so rather than invent a number to fill the column."""
    observation_id = _seed_observation(engine)
    _insert_correction(engine, observation_id, raw_value=None)

    rows = correction_audit(engine)

    assert rows[0].raw_value is None


def test_the_csv_export_carries_every_field_section_13_3_names(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    _insert_correction(engine, observation_id)

    reader = csv.DictReader(io.StringIO(export_csv(correction_audit(engine))))
    header = reader.fieldnames or []

    assert set(SECTION_13_3_FIELDS) <= set(header)
    assert len(list(reader)) == 1


def test_the_json_export_carries_every_field_section_13_3_names(engine: Engine) -> None:
    observation_id = _seed_observation(engine)
    _insert_correction(engine, observation_id)

    exported = json.loads(export_json(correction_audit(engine)))

    assert len(exported) == 1
    assert set(SECTION_13_3_FIELDS) <= set(exported[0])


def test_the_json_export_round_trips_the_reason_and_the_interval(engine: Engine) -> None:
    """The two fields §13.3 names that 0001 had nowhere to put."""
    observation_id = _seed_observation(engine)
    _insert_correction(engine, observation_id, reason_text="humidity unchanged across the spike")

    exported = json.loads(export_json(correction_audit(engine)))[0]

    assert exported["reason_text"] == "humidity unchanged across the spike"
    assert exported["prediction_interval"] == [pytest.approx(30.9), pytest.approx(32.5)]


def test_an_empty_audit_trail_exports_a_header_and_no_rows(engine: Engine) -> None:
    """An export with nothing to say must still be a well-formed export."""
    reader = csv.DictReader(io.StringIO(export_csv(correction_audit(engine))))

    assert set(SECTION_13_3_FIELDS) <= set(reader.fieldnames or [])
    assert list(reader) == []
    assert json.loads(export_json(correction_audit(engine))) == []
