"""The alert stream, read back from the database that ingest wrote to.

P7.4c. These routes served `fixtures.ALERTS` until now — invented rows at
stations (`AWS-042` and friends) that the vendored network does not contain.
The premise of this file is the opposite one: **nothing is returned that was
not written down first**, and the tests put it there themselves.

Two things here are not simply "read a row back".

**`acknowledged` and `human_decision` are not columns** (ADR-0053 §2). They are
derived from the latest `feedback` row, because storing them on `alerts` would
mean an UPDATE against the row recording that the alert was raised, which §13.3
forbids. Both fields have defaults on `AlertSummary` — `False` and `None` — so a
handler that forgets the join returns a well-formed alert claiming nobody has
looked at it. Nothing raises. That is the failure these tests exist to make
impossible.

**A verdict is served from the record, not recomputed.** The alert detail reads
back the payload that was stored when the alert was raised. Re-scoring now would
answer a different question — what today's bundle thinks — and could contradict
the alert shown beside it.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import canonical_fixtures as fixtures
import httpx
import pytest
from sqlalchemy import text

from app.api.v1.alerts import ALERT_PAGE_DEFAULT, ALERT_PAGE_MAXIMUM
from app.schemas.common import HumanDecision, RootCauseType, Severity, Variable
from app.schemas.inference import InferenceVerdict
from main import app

STATION = "AWS-001"
AT = datetime(2026, 9, 15, 9, 30, tzinfo=UTC)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


def _verdict_for(station_id: str, at: datetime, *, severity: Severity) -> InferenceVerdict:
    """§15.1's own worked example, rebased onto one station and instant.

    Reused as a test *input* rather than invented again: the roadmap, the
    contract test and this file then all talk about the same payload, so a
    change to the verdict's shape breaks them together instead of leaving two
    plausible variants that disagree.
    """
    verdict = fixtures.CANONICAL_VERDICT.model_copy(
        update={"station_id": station_id, "timestamp": at}
    )
    return verdict.model_copy(
        update={"anomaly": verdict.anomaly.model_copy(update={"severity": severity})}
    )


async def _store_alert(
    *,
    alert_id: str,
    station_id: str = STATION,
    at: datetime = AT,
    severity: Severity = Severity.CRITICAL,
    root_cause: RootCauseType = RootCauseType.DRIFT,
    faulty_variable: Variable | None = Variable.TEMPERATURE,
    anomaly_score: float = 0.87,
) -> InferenceVerdict:
    """Put one alert in the database the way ingest would have.

    The whole foreign-key chain is written — observation, verdict, alert —
    because the alert routes join across it, and a test that inserted only the
    alert row would be exercising a shape the schema does not permit.
    """
    verdict = _verdict_for(station_id, at, severity=severity)

    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO observations (station_id, observed_at, temperature_c, "
                "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                "VALUES (:s, :at, 30.1, 1006.2, 'MSL', 72.1, 'test')"
            ),
            {"s": station_id, "at": at},
        )
        observation_id = await session.scalar(
            text("SELECT id FROM observations WHERE station_id = :s AND observed_at = :at"),
            {"s": station_id, "at": at},
        )
        await session.execute(
            text(
                "INSERT INTO inference_verdicts (observation_id, station_id, observed_at, "
                "model_version, anomaly_score, calibrated_probability, severity, "
                "detection_confidence, guard_g, guard_verdict, root_cause, faulty_variable, "
                "root_cause_confidence, trust_observation, trust_station, correction_applied, "
                "payload) VALUES (:oid, :s, :at, 'test-bundle', :score, 0.9, :sev, 0.8, 0.2, "
                "'SENSOR_FAULT', :rc, :fv, 0.75, 40, 60, 0, :payload)"
            ),
            {
                "oid": observation_id,
                "s": station_id,
                "at": at,
                "score": anomaly_score,
                "sev": severity.value,
                "rc": root_cause.value,
                "fv": None if faulty_variable is None else faulty_variable.value,
                "payload": verdict.model_dump_json(),
            },
        )
        verdict_id = await session.scalar(
            text(
                "SELECT id FROM inference_verdicts WHERE observation_id = :oid "
                "AND model_version = 'test-bundle'"
            ),
            {"oid": observation_id},
        )
        await session.execute(
            text(
                "INSERT INTO alerts (id, verdict_id, station_id, raised_at, severity, "
                "root_cause, faulty_variable, anomaly_score) "
                "VALUES (:id, :vid, :s, :at, :sev, :rc, :fv, :score)"
            ),
            {
                "id": alert_id,
                "vid": verdict_id,
                "s": station_id,
                "at": at,
                "sev": severity.value,
                "rc": root_cause.value,
                "fv": None if faulty_variable is None else faulty_variable.value,
                "score": anomaly_score,
            },
        )
        await session.commit()

    return verdict


async def _store_feedback(
    *, alert_id: str, decision: HumanDecision, reviewer: str | None = None
) -> None:
    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO feedback (alert_id, decision, reviewer) "
                "VALUES (:id, :decision, :reviewer)"
            ),
            {"id": alert_id, "decision": decision.value, "reviewer": reviewer},
        )
        await session.commit()


# ---------------------------------------------------------------------------
# The list serves what was written, and only that
# ---------------------------------------------------------------------------


async def test_the_list_serves_the_alert_that_was_written() -> None:
    """The premise change: the stream is the record, not a fixture."""
    await _store_alert(alert_id="ALERT-000001")

    async with _client() as client:
        response = await client.get("/api/v1/alerts")

    body = response.json()
    assert response.status_code == 200
    assert [alert["id"] for alert in body["alerts"]] == ["ALERT-000001"]
    assert body["total"] == 1


async def test_an_alert_with_feedback_reports_the_human_decision() -> None:
    """The two fields that are not columns (ADR-0053 section 2).

    Both default on `AlertSummary` -- `False` and `None` -- so a handler that
    never joins `feedback` returns a well-formed alert saying nobody has looked
    at this one. Nothing raises, and an operator sees an untouched alert they
    personally dismissed.
    """
    await _store_alert(alert_id="ALERT-000001")
    await _store_feedback(alert_id="ALERT-000001", decision=HumanDecision.FALSE_ALARM)

    async with _client() as client:
        response = await client.get("/api/v1/alerts")

    alert = response.json()["alerts"][0]
    assert alert["acknowledged"] is True
    assert alert["human_decision"] == "false_alarm"


async def test_the_latest_decision_wins_and_the_earlier_one_survives() -> None:
    """Changing your mind appends; it does not edit (section 13.3, ADR-0053).

    The alert must report the second decision. The first must still be in the
    table, because it is evidence of what was believed when -- an UPDATE here
    would destroy exactly the audit trail section 13.3 asks for.
    """
    await _store_alert(alert_id="ALERT-000001")
    await _store_feedback(alert_id="ALERT-000001", decision=HumanDecision.CONFIRMED)
    await _store_feedback(alert_id="ALERT-000001", decision=HumanDecision.FALSE_ALARM)

    async with _client() as client:
        response = await client.get("/api/v1/alerts")

    assert response.json()["alerts"][0]["human_decision"] == "false_alarm"

    async with app.state.runtime.session_factory() as session:
        recorded = list(
            await session.scalars(
                text("SELECT decision FROM feedback WHERE alert_id = :id ORDER BY id"),
                {"id": "ALERT-000001"},
            )
        )
    assert recorded == ["confirmed", "false_alarm"]


async def test_two_decisions_in_the_same_second_are_broken_by_insertion_order() -> None:
    """Measured, not assumed: SQLite's CURRENT_TIMESTAMP has one-second resolution.

    Two decisions recorded on one alert inside the same second carry an
    identical `created_at` -- confirmed directly against SQLite, where both rows
    came back stamped `2026-09-20 21:22:32`. Ordering by the timestamp alone is
    therefore a tie, and a tie broken by the query planner means the operator
    sees whichever of two opposing verdicts happened to come back first.

    The id is monotonic and breaks it the way the wall clock would have. This
    test writes the tie explicitly rather than racing for one.
    """
    await _store_alert(alert_id="ALERT-000001")

    tied = "2026-09-15 09:30:00"
    async with app.state.runtime.session_factory() as session:
        for decision in ("confirmed", "false_alarm"):
            await session.execute(
                text(
                    "INSERT INTO feedback (alert_id, decision, created_at) "
                    "VALUES ('ALERT-000001', :d, :at)"
                ),
                {"d": decision, "at": tied},
            )
        await session.commit()

    async with _client() as client:
        response = await client.get("/api/v1/alerts")

    assert response.json()["alerts"][0]["human_decision"] == "false_alarm"


async def _two_alerts() -> None:
    await _store_alert(
        alert_id="ALERT-000001",
        station_id="AWS-001",
        at=AT,
        severity=Severity.CRITICAL,
        root_cause=RootCauseType.DRIFT,
        faulty_variable=Variable.TEMPERATURE,
    )
    await _store_alert(
        alert_id="ALERT-000002",
        station_id="AWS-002",
        at=AT + timedelta(hours=2),
        severity=Severity.WATCH,
        root_cause=RootCauseType.SPIKE,
        faulty_variable=Variable.PRESSURE,
    )


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("severity=CRITICAL", ["ALERT-000001"]),
        ("station_id=AWS-002", ["ALERT-000002"]),
        ("root_cause=SPIKE", ["ALERT-000002"]),
        ("variable=temperature", ["ALERT-000001"]),
        ("since=2026-09-15T10:00:00Z", ["ALERT-000002"]),
        ("until=2026-09-15T10:00:00Z", ["ALERT-000001"]),
    ],
)
async def test_each_filter_narrows_the_stream(query: str, expected: list[str]) -> None:
    """Every filter section 15.1 names, one case each.

    They are applied in the database rather than after it: the alert stream is
    the one table that grows with every flagged reading at every station, so a
    handler that loaded all of them to drop most would get slower in exactly the
    deployment where the page matters most.
    """
    await _two_alerts()

    async with _client() as client:
        response = await client.get(f"/api/v1/alerts?{query}")

    body = response.json()
    assert [alert["id"] for alert in body["alerts"]] == expected
    assert body["total"] == len(expected)


async def _three_alerts() -> None:
    for hour in range(3):
        await _store_alert(alert_id=f"ALERT-00000{hour + 1}", at=AT + timedelta(hours=hour))


async def test_a_page_is_newest_first_and_total_counts_every_match() -> None:
    """ADR-0067 §4: the stream was unbounded. A page bounds it; `total` is still
    the count after filtering, so a client can see it holds only part of it.
    """
    await _three_alerts()

    async with _client() as client:
        first = (await client.get("/api/v1/alerts?limit=2")).json()
        second = (await client.get("/api/v1/alerts?limit=2&offset=2")).json()

    assert [alert["id"] for alert in first["alerts"]] == ["ALERT-000003", "ALERT-000002"]
    assert [alert["id"] for alert in second["alerts"]] == ["ALERT-000001"]
    assert first["total"] == second["total"] == 3


async def test_the_default_page_is_bounded() -> None:
    """A client that asks for nothing still gets a bounded answer; the default is
    part of the contract, not a server whim.
    """
    parameters = {
        parameter["name"]: parameter["schema"]
        for parameter in app.openapi()["paths"]["/api/v1/alerts"]["get"]["parameters"]
    }

    assert parameters["limit"]["default"] == ALERT_PAGE_DEFAULT
    assert parameters["limit"]["maximum"] == ALERT_PAGE_MAXIMUM
    assert ALERT_PAGE_DEFAULT <= ALERT_PAGE_MAXIMUM


@pytest.mark.parametrize("query", ["limit=0", f"limit={1_000_000}", "offset=-1"])
async def test_a_page_outside_its_bounds_is_refused(query: str) -> None:
    async with _client() as client:
        response = await client.get(f"/api/v1/alerts?{query}")

    assert response.status_code == 422


async def test_the_detail_serves_the_verdict_that_was_written_down() -> None:
    """Read back from the record, never recomputed.

    Re-scoring the reading now would answer a different question -- what today's
    bundle thinks -- and could contradict the alert shown beside it on the page.
    Section 13.3 wants the record of what was decided, which is what was written
    at the time.
    """
    stored = await _store_alert(alert_id="ALERT-000001")

    async with _client() as client:
        response = await client.get("/api/v1/alerts/ALERT-000001")

    body = response.json()
    assert response.status_code == 200
    assert body["alert"]["id"] == "ALERT-000001"
    assert InferenceVerdict.model_validate(body["verdict"]) == stored


async def test_an_unknown_alert_is_404_not_an_empty_success() -> None:
    """A handle nobody raised is a client error, not an alert with blank fields."""
    async with _client() as client:
        response = await client.get("/api/v1/alerts/ALERT-999999")

    assert response.status_code == 404
    assert "ALERT-999999" in response.json()["detail"]


async def test_an_empty_stream_is_a_real_answer() -> None:
    """A network with nothing wrong raises no alerts.

    The route has to be reachable against an empty database and must not invent
    a row to prove it works -- which is precisely what it used to do.
    """
    async with _client() as client:
        response = await client.get("/api/v1/alerts")

    assert response.status_code == 200
    assert response.json() == {"alerts": [], "total": 0}


async def test_posting_feedback_makes_the_alert_acknowledged() -> None:
    """The loop section 13.5 closes: what the operator said comes back on the alert.

    The mock acknowledged without persisting, which is the failure mode this
    project keeps meeting -- a well-formed reply that nothing contradicts. The
    only way to tell the difference is to ask the alert afterwards.
    """
    await _store_alert(alert_id="ALERT-000001")

    async with _client() as client:
        ack = await client.post(
            "/api/v1/alerts/ALERT-000001/feedback",
            json={"decision": "genuine", "reviewer": "duty-forecaster"},
        )
        listing = await client.get("/api/v1/alerts")

    assert ack.status_code == 200
    assert ack.json()["decision"] == "genuine"

    alert = listing.json()["alerts"][0]
    assert alert["acknowledged"] is True
    assert alert["human_decision"] == "genuine"


async def test_feedback_on_an_unknown_alert_is_refused() -> None:
    """A decision about an alert nobody raised is not a row worth keeping."""
    async with _client() as client:
        response = await client.post(
            "/api/v1/alerts/ALERT-999999/feedback", json={"decision": "confirmed"}
        )

    assert response.status_code == 404
