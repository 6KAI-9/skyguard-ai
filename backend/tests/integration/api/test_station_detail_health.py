"""The station detail and health routes, read from the record (ADR-0061).

The last two station routes on the Day-2 fixture. The detail mock gave every
station a 52 560-row twin fitted a week ago, and the health mock gave every
station a failing thermometer with an invented drift, a HIGH risk and a
maintenance note. Both now read what was written:

- **Detail** — the ADR-0060 summary; the pressure reference of the station's
  latest reading; the twin's sigma_r off the loaded bundle; per-variable health off
  the latest `sensor_health` point per variable.
- **Health** — the latest point per variable, with its drift and interval; a
  series over the 7 days ending at the station's latest point; a maintenance
  recommendation naming each variable at HIGH risk, and nothing otherwise.

Every "never" state is asserted as null or empty, never as a default. That is
the P7.4c trap: a read route that cannot tell "nothing to report" from "did not
look" answers the second with the first.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

from app.services.registry import ModelBundle
from main import app

STATION = "AWS-001"
AT = datetime(2026, 9, 15, 9, 0, tzinfo=UTC)


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


async def _get(path: str) -> httpx.Response:
    async with _client() as client:
        return await client.get(path)


async def _store_reading(at: datetime, *, reference: str = "MSL") -> None:
    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO observations (station_id, observed_at, temperature_c, "
                "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                "VALUES (:s, :at, 30.0, 1006.0, :ref, 70.0, 'test')"
            ),
            {"s": STATION, "at": at, "ref": reference},
        )
        await session.commit()


async def _store_health(
    variable: str,
    at: datetime,
    health: int,
    *,
    risk: str = "LOW",
    slope: float | None = None,
    ci: tuple[float, float] | None = None,
    hours: float | None = None,
) -> None:
    async with app.state.runtime.session_factory() as session:
        await session.execute(
            text(
                "INSERT INTO sensor_health (station_id, variable, computed_at, health, "
                "drift_slope_per_day, drift_ci_low, drift_ci_high, drift_significant, "
                "degradation_risk, hours_to_threshold, penalties) "
                "VALUES (:s, :v, :at, :h, :slope, :low, :high, :sig, :risk, :hours, '{}')"
            ),
            {
                "s": STATION,
                "v": variable,
                "at": at,
                "h": health,
                "slope": slope,
                "low": None if ci is None else ci[0],
                "high": None if ci is None else ci[1],
                "sig": None if slope is None else True,
                "risk": risk,
                "hours": hours,
            },
        )
        await session.commit()


@pytest.fixture
def loaded_bundle() -> Iterator[ModelBundle]:
    """A bundle carrying sigma_r for the station — the only twin state the detail reads."""
    bundle = ModelBundle(
        version="test-detail",
        scales={
            STATION: {
                "temperature": 0.6,
                "pressure": 0.3,
                "humidity": 3.0,
                "vapour_pressure": 0.9,
            }
        },
    )
    original = app.state.runtime
    app.state.runtime = replace(original, bundle=bundle)
    try:
        yield bundle
    finally:
        app.state.runtime = original


# ---------------------------------------------------------------------------
# Detail
# ---------------------------------------------------------------------------


async def test_detail_for_an_unknown_station_is_404() -> None:
    assert (await _get("/api/v1/stations/AWS-999")).status_code == 404


async def test_detail_of_a_station_that_never_reported_invents_nothing() -> None:
    body = (await _get(f"/api/v1/stations/{STATION}")).json()

    assert body["station"]["id"] == STATION
    assert body["station"]["health"] is None
    assert body["pressure_reference"] is None
    assert body["health_by_variable"] == {}
    assert body["profile"]["observations_used"] is None
    assert body["profile"]["trained_at"] is None
    assert body["profile"]["residual_scale"] == {}


async def test_the_pressure_reference_is_the_latest_readings() -> None:
    await _store_reading(AT, reference="MSL")
    await _store_reading(AT + timedelta(hours=1), reference="STATION")

    body = (await _get(f"/api/v1/stations/{STATION}")).json()

    assert body["pressure_reference"] == "STATION"


async def test_detail_health_is_the_latest_point_per_variable() -> None:
    await _store_health("temperature", AT, 20)
    await _store_health("temperature", AT + timedelta(hours=1), 85)
    await _store_health("humidity", AT + timedelta(hours=1), 45)

    body = (await _get(f"/api/v1/stations/{STATION}")).json()

    assert body["health_by_variable"] == {"temperature": 85, "humidity": 45}


async def test_the_twins_residual_scale_is_the_bundles_sigma_r(
    loaded_bundle: ModelBundle,
) -> None:
    """The unit FaultLab injects in, for the three measured variables only.

    Vapour pressure's sigma_r is in the bundle for §12.1's tree, but it is derived,
    not measured, and `Variable` has no member for it (§2).
    """
    body = (await _get(f"/api/v1/stations/{STATION}")).json()

    assert body["profile"]["residual_scale"] == {
        "temperature": 0.6,
        "pressure": 0.3,
        "humidity": 3.0,
    }


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


async def test_health_for_an_unknown_station_is_404() -> None:
    assert (await _get("/api/v1/stations/AWS-999/health")).status_code == 404


async def test_health_of_a_station_never_assessed_is_empty_not_healthy() -> None:
    response = await _get(f"/api/v1/stations/{STATION}/health")
    body = response.json()

    assert response.status_code == 200
    assert body["current"] == {}
    assert body["series"] == []
    assert body["maintenance_recommendation"] is None


async def test_current_health_carries_the_drift_and_its_interval() -> None:
    await _store_health("temperature", AT, 55, risk="HIGH", slope=0.24, ci=(0.12, 0.48), hours=36.5)
    await _store_health("pressure", AT, 95)

    current = (await _get(f"/api/v1/stations/{STATION}/health")).json()["current"]

    assert current["temperature"] == {
        "health": 55,
        "drift": {
            "slope_per_day": 0.24,
            "confidence_interval": [0.12, 0.48],
            "time_to_threshold_hours": 36.5,
        },
        "degradation_risk": "HIGH",
    }
    assert current["pressure"]["drift"] is None, "an unfitted slope is no drift, not zero"


async def test_the_series_is_the_seven_days_ending_at_the_latest_point() -> None:
    """Anchored to the record, not the clock (ADR-0058 §2), and grouped by instant."""
    latest = AT + timedelta(days=10)
    await _store_health("temperature", AT, 30)  # ten days before: outside
    await _store_health("temperature", latest - timedelta(days=6), 60)
    await _store_health("humidity", latest - timedelta(days=6), 70)
    await _store_health("temperature", latest, 80)

    series = (await _get(f"/api/v1/stations/{STATION}/health")).json()["series"]

    assert [datetime.fromisoformat(point["timestamp"]) for point in series] == [
        latest - timedelta(days=6),
        latest,
    ]
    assert series[0]["health_by_variable"] == {"temperature": 60, "humidity": 70}
    assert series[1]["health_by_variable"] == {"temperature": 80}


async def test_maintenance_is_recommended_for_each_variable_at_high_risk() -> None:
    await _store_health("temperature", AT, 40, risk="HIGH")
    await _store_health("humidity", AT, 50, risk="HIGH")
    await _store_health("pressure", AT, 70, risk="MEDIUM")

    note = (await _get(f"/api/v1/stations/{STATION}/health")).json()["maintenance_recommendation"]

    assert "temperature" in note
    assert "humidity" in note
    assert "pressure" not in note


async def test_medium_risk_alone_recommends_nothing() -> None:
    await _store_health("temperature", AT, 55, risk="MEDIUM")

    body = (await _get(f"/api/v1/stations/{STATION}/health")).json()

    assert body["maintenance_recommendation"] is None
