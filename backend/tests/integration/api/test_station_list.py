"""The station list, read from the record rather than from the Day-2 fixture.

P7.4c-2 remainder. The mock listed stations the vendored network does not
contain (`AWS-042` and friends), each with a confident status, health and trust.
The real list is the `stations` registry, and every number on a row is read from
what the system actually wrote about that station:

- **health** is the *worst* variable's latest `sensor_health` point (ADR-0060).
  §12.3's own example is a healthy barometer beside a dying hygrometer; a mean
  would average the hygrometer away on exactly the grid that should show it.
- **status** and **trust** come off the station's latest verdict.
- **last_reported_at** is its latest stored reading.

**Each of them is null when its source is empty** (ADR-0060). That is the trap
P7.4c's note names: a list route's failure mode is a quiet, plausible answer.
Every test here that writes nothing asserts null, because "never assessed" and
"assessed and fine" must not share a value.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from data_acquisition import STATIONS
from sqlalchemy import text

from main import app

STATION = "AWS-001"
AT = datetime(2026, 9, 15, 9, 0, tzinfo=UTC)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


async def _listed() -> dict[str, dict[str, object]]:
    async with _client() as client:
        response = await client.get("/api/v1/stations")
    assert response.status_code == 200
    return {row["id"]: row for row in response.json()["stations"]}


async def _store_reading(at: datetime, *, station_id: str = STATION) -> int:
    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO observations (station_id, observed_at, temperature_c, "
                "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                "VALUES (:s, :at, 30.0, 1006.0, 'MSL', 70.0, 'test')"
            ),
            {"s": station_id, "at": at},
        )
        identifier = await session.scalar(
            text("SELECT id FROM observations WHERE station_id = :s AND observed_at = :at"),
            {"s": station_id, "at": at},
        )
        await session.commit()
    return int(identifier)


async def _store_verdict(
    observation_id: int, at: datetime, *, severity: str, trust: int, version: str = "v1"
) -> None:
    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO inference_verdicts (observation_id, station_id, observed_at, "
                "model_version, anomaly_score, severity, detection_confidence, guard_g, "
                "guard_verdict, root_cause, root_cause_confidence, trust_observation, "
                "trust_station, correction_applied, payload) "
                "VALUES (:oid, :s, :at, :v, 0.5, :sev, 0.8, 0.2, 'SENSOR_FAULT', "
                "'DRIFT', 0.7, 40, :trust, 0, '{}')"
            ),
            {
                "oid": observation_id,
                "s": STATION,
                "at": at,
                "v": version,
                "sev": severity,
                "trust": trust,
            },
        )
        await session.commit()


async def _store_health(variable: str, at: datetime, health: int) -> None:
    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO sensor_health (station_id, variable, computed_at, health, "
                "degradation_risk, penalties) VALUES (:s, :v, :at, :h, 'LOW', '{}')"
            ),
            {"s": STATION, "v": variable, "at": at, "h": health},
        )
        await session.commit()


async def test_the_list_is_the_vendored_network_and_nothing_the_mock_invented() -> None:
    listed = await _listed()

    assert set(listed) == {spec.station_id for spec in STATIONS}
    assert "AWS-042" not in listed


async def test_a_station_nothing_has_assessed_reports_null_not_a_default() -> None:
    """The case the three nullable fields exist for (ADR-0060)."""
    row = (await _listed())[STATION]

    assert row["status"] is None
    assert row["health"] is None
    assert row["trust"] is None
    assert row["last_reported_at"] is None


async def test_a_station_that_reported_but_was_never_scored_says_so() -> None:
    """Reported is not assessed: ingest stores readings it refuses to score."""
    await _store_reading(AT)

    row = (await _listed())[STATION]

    assert datetime.fromisoformat(str(row["last_reported_at"])) == AT
    assert row["status"] is None
    assert row["health"] is None
    assert row["trust"] is None


async def test_station_health_is_the_worst_variables_latest_point() -> None:
    """Latest per variable, then the minimum across them.

    The older temperature point is the lowest number written, and it must not
    win: a sensor that has recovered is not still dying. Among the latest
    points humidity is worst, and that is what the grid shows.
    """
    await _store_health("temperature", AT, 10)
    await _store_health("temperature", AT + timedelta(hours=1), 90)
    await _store_health("pressure", AT + timedelta(hours=1), 70)
    await _store_health("humidity", AT + timedelta(hours=1), 40)

    assert (await _listed())[STATION]["health"] == 40


async def test_status_and_trust_come_off_the_latest_verdict() -> None:
    earlier = await _store_reading(AT)
    later = await _store_reading(AT + timedelta(hours=1))
    await _store_verdict(earlier, AT, severity="CRITICAL", trust=20)
    await _store_verdict(later, AT + timedelta(hours=1), severity="WATCH", trust=65)

    row = (await _listed())[STATION]

    assert row["status"] == "WATCH"
    assert row["trust"] == 65


async def test_a_rejudged_reading_reports_the_newest_bundles_verdict() -> None:
    """`(observation_id, model_version)` is the grain (ADR-0053 §4).

    A new bundle re-judging a reading writes a second verdict at the same
    instant. The later-written one is the current view, as history already
    reads it (ADR-0058 §3).
    """
    observation = await _store_reading(AT)
    await _store_verdict(observation, AT, severity="CRITICAL", trust=20, version="v1")
    await _store_verdict(observation, AT, severity="NORMAL", trust=90, version="v2")

    row = (await _listed())[STATION]

    assert row["status"] == "NORMAL"
    assert row["trust"] == 90
