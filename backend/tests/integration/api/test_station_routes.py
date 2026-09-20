"""The station routes that do not need §12.3's health: history, and the network view.

P7.4c-2, first half. Health is still blocked on a write path nothing performs
(ADR-0056 §7, ADR-0057 §5), so the two routes whose sources already exist go
first — the order the human set.

Both were fixture-backed, and both were fixture-backed in a way that hid
something.

**History invented its own expectation.** The mock walked backwards from a fixed
instant emitting `28.0 + 4.0 * ((index % 24) / 24.0)` as "expected" and the same
number plus 0.3 as "observed", so every chart drawn against it showed a system
tracking its own prediction almost perfectly. The real expectation is sparse:
the only per-row estimate this system persists is the corrector's, and only for
rows where a correction was applied.

**The network view ignored the variable it was asked about.** It read
`fixtures.NETWORK_TEMPERATURES` whatever `?variable=` said, so a request for
pressure returned temperatures in a field labelled pressure.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import text

from main import app

STATION = "AWS-001"
AT = datetime(2026, 9, 15, 9, 0, tzinfo=UTC)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


async def _store_readings(
    *,
    station_id: str = STATION,
    start: datetime = AT,
    count: int = 6,
    step: timedelta = timedelta(hours=1),
    temperature: float = 30.0,
) -> list[datetime]:
    """A contiguous run of readings, one per step, at one station."""
    stamps = [start + step * index for index in range(count)]

    async with app.state.runtime.session_factory() as session:
        for index, at in enumerate(stamps):
            await session.execute(
                text(
                    "INSERT INTO observations (station_id, observed_at, temperature_c, "
                    "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                    "VALUES (:s, :at, :t, :p, 'MSL', :rh, 'test')"
                ),
                {
                    "s": station_id,
                    "at": at,
                    "t": temperature + index,
                    "p": 1006.0 + index,
                    "rh": 70.0 + index,
                },
            )
        await session.commit()

    return stamps


# ---------------------------------------------------------------------------
# History
# ---------------------------------------------------------------------------


async def test_history_serves_the_readings_that_were_stored() -> None:
    """The premise change: the series is the record, not a generated wobble."""
    await _store_readings(count=3)

    async with _client() as client:
        response = await client.get(
            f"/api/v1/stations/{STATION}/history",
            params={"hours": 24, "interval_seconds": 3600},
        )

    body = response.json()
    assert response.status_code == 200
    assert body["station_id"] == STATION
    assert [point["observed"]["temperature"] for point in body["points"]] == [30.0, 31.0, 32.0]
    assert [point["observed"]["pressure"] for point in body["points"]] == [1006.0, 1007.0, 1008.0]


async def test_history_downsamples_to_the_requested_interval() -> None:
    """One point per bucket, and the raw count reported beside it.

    `downsampled_from` is the honest half: a chart drawn from 3 points out of 6
    is a different claim from one drawn from all 6, and the operator is entitled
    to know which they are looking at.
    """
    await _store_readings(count=6)

    async with _client() as client:
        response = await client.get(
            f"/api/v1/stations/{STATION}/history",
            params={"hours": 24, "interval_seconds": 7200},
        )

    body = response.json()
    assert body["downsampled_from"] == 6
    assert len(body["points"]) == 3
    assert [point["observed"]["temperature"] for point in body["points"]] == [30.0, 32.0, 34.0]


async def test_history_carries_the_anomaly_score_that_was_recorded() -> None:
    """The score comes off the stored verdict, not from re-scoring the row."""
    stamps = await _store_readings(count=2)

    async with app.state.runtime.session_factory() as session:
        observation_id = await session.scalar(
            text("SELECT id FROM observations WHERE station_id = :s AND observed_at = :at"),
            {"s": STATION, "at": stamps[1]},
        )
        await session.execute(
            text(
                "INSERT INTO inference_verdicts (observation_id, station_id, observed_at, "
                "model_version, anomaly_score, severity, detection_confidence, guard_g, "
                "guard_verdict, root_cause, root_cause_confidence, trust_observation, "
                "trust_station, correction_applied, payload) "
                "VALUES (:oid, :s, :at, 'v1', 0.73, 'SUSPICIOUS', 0.8, 0.2, 'SENSOR_FAULT', "
                "'DRIFT', 0.7, 40, 60, 0, '{}')"
            ),
            {"oid": observation_id, "s": STATION, "at": stamps[1]},
        )
        await session.commit()

    async with _client() as client:
        response = await client.get(
            f"/api/v1/stations/{STATION}/history", params={"interval_seconds": 3600}
        )

    scores = [point["anomaly_score"] for point in response.json()["points"]]
    assert scores == [None, 0.73]


async def test_history_for_an_unknown_station_is_404() -> None:
    """A handle the registry never had is a client error, not an empty chart."""
    async with _client() as client:
        response = await client.get("/api/v1/stations/AWS-999/history")

    assert response.status_code == 404


async def test_history_for_a_station_that_never_reported_is_empty_not_404() -> None:
    """Seeded but silent is a real state, and it is not the same as a bad handle."""
    async with _client() as client:
        response = await client.get(f"/api/v1/stations/{STATION}/history")

    body = response.json()
    assert response.status_code == 200
    assert body["points"] == []
    assert body["downsampled_from"] == 0


# ---------------------------------------------------------------------------
# Network consistency (ADR-0008)
# ---------------------------------------------------------------------------


async def _store_network(at: datetime, readings: dict[str, tuple[float, float]]) -> None:
    """One instant, several stations, each with a temperature and a pressure."""
    async with app.state.runtime.session_factory() as session:
        for station_id, (temperature, pressure) in readings.items():
            await session.execute(
                text(
                    "INSERT INTO observations (station_id, observed_at, temperature_c, "
                    "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                    "VALUES (:s, :at, :t, :p, 'MSL', 70.0, 'test')"
                ),
                {"s": station_id, "at": at, "t": temperature, "p": pressure},
            )
        await session.commit()


NETWORK = {
    "AWS-001": (30.0, 1006.0),
    "AWS-002": (30.5, 1006.5),
    "AWS-003": (31.0, 1007.0),
    "AWS-004": (29.5, 1005.5),
    "AWS-005": (44.0, 1004.0),
}


async def test_the_network_view_reads_the_stored_readings() -> None:
    """What the neighbours read at the same moment, from the record."""
    await _store_network(AT, NETWORK)

    async with _client() as client:
        response = await client.get("/api/v1/stations/network-consistency")

    body = response.json()
    assert response.status_code == 200
    assert body["reporting_stations"] == 5
    assert body["sufficient_coverage"] is True

    by_station = {row["station_id"]: row["value"] for row in body["deviations"]}
    assert by_station == {sid: values[0] for sid, values in NETWORK.items()}


async def test_the_network_view_answers_about_the_variable_it_was_asked() -> None:
    """The fixture ignored `?variable=` and always served temperatures.

    A request for pressure came back with temperatures sitting in a field the
    client had every reason to read as pressure -- around 30 where the value
    should have been around 1006. Nothing raised, because both are floats.
    """
    await _store_network(AT, NETWORK)

    async with _client() as client:
        response = await client.get(
            "/api/v1/stations/network-consistency", params={"variable": "pressure"}
        )

    body = response.json()
    assert body["variable"] == "pressure"

    by_station = {row["station_id"]: row["value"] for row in body["deviations"]}
    assert by_station == {sid: values[1] for sid, values in NETWORK.items()}


async def test_the_network_view_withholds_z_scores_below_the_minimum() -> None:
    """ADR-0008: a z-score from two stations is a confident number with nothing
    behind it, so it is withheld rather than computed."""
    await _store_network(AT, {"AWS-001": (30.0, 1006.0), "AWS-002": (30.5, 1006.5)})

    async with _client() as client:
        response = await client.get("/api/v1/stations/network-consistency")

    body = response.json()
    assert body["sufficient_coverage"] is False
    assert body["note"] == "insufficient network coverage"
    assert [row["robust_z"] for row in body["deviations"]] == [None, None]
    assert body["reporting_stations"] == 2


async def test_the_network_view_on_an_empty_database_says_nobody_reported() -> None:
    """A network that has never reported is not an error and not a crash."""
    async with _client() as client:
        response = await client.get("/api/v1/stations/network-consistency")

    body = response.json()
    assert response.status_code == 200
    assert body["reporting_stations"] == 0
    assert body["sufficient_coverage"] is False
    assert body["deviations"] == []
