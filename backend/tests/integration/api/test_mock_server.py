"""The Day-2 mock server's behaviour — the part five teammates actually consume.

§15.1 calls the mock "the highest-leverage scheduling decision in the entire
plan", and its value rests on one property: **determinism**. A mock whose
answers move is a mock that produces frontend bugs which do not exist. Most of
this file is about that, plus the refusals that must not be softened later
(sealed suites, unknown stations, naive timestamps).

Nothing here asserts a *quality* — these are invented fixtures, and a test that
checked a score against a threshold would be checking a number nobody measured.
"""

from __future__ import annotations

import httpx
import pytest

from app.schemas.inference import InferenceVerdict
from main import app


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/stations",
        "/api/v1/stations/AWS-042",
        "/api/v1/stations/AWS-042/history",
        "/api/v1/stations/AWS-042/health",
        "/api/v1/stations/network-consistency",
        "/api/v1/alerts",
        "/api/v1/alerts/ALERT-0001",
        "/api/v1/faultlab/scenarios",
        # `/api/v1/models/status` stays here after P7.4a made it real: it reports
        # the loaded bundle, and a bundle does not change while the process runs.
        "/api/v1/models/status",
        # `/api/v1/health` has left this list. It is no longer a mock — it reports
        # dependency state at a real instant, so `checked_at` moves between calls
        # by design. A readiness probe that answered identically whether or not
        # the database was up would be worse than useless. The property below
        # still binds every route that has not yet been made real, which is the
        # whole point of removing one route rather than weakening the assertion.
    ],
)
async def test_every_get_is_byte_identical_across_calls(path: str) -> None:
    """The property the whole mock rests on. No clock, no random, no database."""
    async with _client() as client:
        first = await client.get(path)
        second = await client.get(path)

    assert first.status_code == 200
    assert first.content == second.content


async def test_alert_detail_carries_a_verdict_that_validates() -> None:
    """The detail route promises the *full* XAI payload (§15.1), not a summary."""
    async with _client() as client:
        response = await client.get("/api/v1/alerts/ALERT-0001")

    verdict = InferenceVerdict.model_validate(response.json()["verdict"])

    assert verdict.station_id == "AWS-042"
    assert verdict.explanation.contributions
    assert verdict.anomaly.extreme_guard.verdict


async def test_alert_detail_verdict_is_rebased_onto_its_own_station() -> None:
    """A canonical verdict copied without rebasing would report the wrong station."""
    async with _client() as client:
        response = await client.get("/api/v1/alerts/ALERT-0002")

    body = response.json()

    assert body["alert"]["station_id"] == "AWS-063"
    assert body["verdict"]["station_id"] == "AWS-063"


async def test_alert_filters_narrow_the_result() -> None:
    async with _client() as client:
        everything = await client.get("/api/v1/alerts")
        critical = await client.get("/api/v1/alerts", params={"severity": "CRITICAL"})

    assert everything.json()["total"] == 3
    assert critical.json()["total"] == 1
    assert critical.json()["alerts"][0]["id"] == "ALERT-0001"


async def test_unknown_station_and_alert_are_404_not_empty_success() -> None:
    """A 200 with an empty body would let a frontend render a blank station page
    and never learn the id was wrong."""
    async with _client() as client:
        station = await client.get("/api/v1/stations/AWS-999")
        alert = await client.get("/api/v1/alerts/ALERT-9999")

    assert station.status_code == 404
    assert alert.status_code == 404


# `test_ingest_returns_one_verdict_per_observation` was here, and is gone. It
# asserted the Day-2 mock's behaviour — one echoed fixture verdict per submitted
# row, for `AWS-042` and `AWS-011` — and P7.4b retired the premise it rested on:
# ingest now stores, scores and persists for real. It is removed rather than
# adapted, because the thing it described no longer exists; what replaces it
# lives in `test_ingest.py`, against a migrated database and a fitted bundle,
# where a verdict can be checked against something that produced it.
#
# The two refusals below stay, and are not mock behaviour: FastAPI validates the
# body before the handler runs, so they bind the real route exactly as they bound
# the mock. This is the same removal-with-a-reason `/api/v1/health` got above.


async def test_ingest_without_a_bundle_is_503_not_an_empty_success() -> None:
    """What this app — no lifespan, no bundle — must say when asked to score.

    An empty `202` would be the worse answer and the easy one: a client cannot
    tell "nothing was wrong with your rows" from "this service has no model" by
    looking at an empty list, and `/api/v1/models/status` on this same app
    already admits no model is loaded. The two must not disagree.
    """
    payload = {
        "observations": [
            {
                "station_id": "AWS-001",
                "observed_at": "2026-09-15T09:30:00Z",
                "temperature_c": 30.9,
                "pressure_hpa": 1008.1,
                "relative_humidity_pct": 80.0,
                "pressure_reference": "MSL",
                "source": "simulator",
            }
        ]
    }
    async with _client() as client:
        response = await client.post("/api/v1/observations", json=payload)

    assert response.status_code == 503
    assert "no model bundle is loaded" in response.json()["detail"]


async def test_ingest_rejects_a_naive_timestamp() -> None:
    """§6.5 at the boundary where external timestamps actually arrive."""
    payload = {
        "observations": [
            {
                "station_id": "AWS-042",
                "observed_at": "2026-09-15T09:30:00",
                "pressure_reference": "MSL",
                "source": "simulator",
            }
        ]
    }
    async with _client() as client:
        response = await client.post("/api/v1/observations", json=payload)

    assert response.status_code == 422
    assert "timezone-aware" in response.text


async def test_ingest_rejects_an_empty_batch() -> None:
    """An empty ingest is a client bug, and answering 202 would hide it."""
    async with _client() as client:
        response = await client.post("/api/v1/observations", json={"observations": []})

    assert response.status_code == 422


async def test_faultlab_inject_is_replayable_by_seed() -> None:
    """§9.2: scenario + seed → byte-identical output."""
    request = {
        "station_id": "AWS-042",
        "fault_type": "SPIKE",
        "severity_band": "gross",
        "variable": "temperature",
        "duration_minutes": 30,
        "seed": 4242,
    }
    async with _client() as client:
        first = await client.post("/api/v1/faultlab/inject", json=request)
        second = await client.post("/api/v1/faultlab/inject", json=request)

    assert first.status_code == 202
    assert first.content == second.content
    assert first.json()["seed"] == 4242


async def test_faultlab_inject_into_an_unknown_station_is_refused() -> None:
    """The demo button that appears to work and does nothing is the worst
    failure available at a judging table."""
    async with _client() as client:
        response = await client.post(
            "/api/v1/faultlab/inject",
            json={
                "station_id": "AWS-999",
                "fault_type": "SPIKE",
                "severity_band": "mild",
                "variable": "temperature",
            },
        )

    assert response.status_code == 404


async def test_communication_fault_may_not_name_a_single_variable() -> None:
    """§9.1: COMMUNICATION removes every variable at once."""
    async with _client() as client:
        response = await client.post(
            "/api/v1/faultlab/inject",
            json={
                "station_id": "AWS-042",
                "fault_type": "COMMUNICATION",
                "severity_band": "severe",
                "variable": "temperature",
            },
        )

    assert response.status_code == 422


async def test_sealed_scenarios_are_flagged_in_the_listing() -> None:
    """§1.1 forbids modifying a sealed suite; the listing must say which are."""
    async with _client() as client:
        response = await client.get("/api/v1/faultlab/scenarios")

    scenarios = response.json()["scenarios"]

    assert any(s["sealed"] for s in scenarios)
    assert any(not s["sealed"] for s in scenarios)


async def test_model_status_admits_when_no_model_is_loaded() -> None:
    """A dashboard that looks the same with and without a model cannot tell you
    the model failed to load.

    On Day 2 this was truthful because nothing had ever been trained. After
    P7.4a it is truthful because the app under test is pointed at a bundle
    directory that does not exist (see `conftest.py`) — the fresh-clone state.
    The assertion is unchanged; what it proves is now a property of the code
    rather than of the calendar."""
    async with _client() as client:
        response = await client.get("/api/v1/models/status")

    assert response.json()["temporal_model_loaded"] is False
    assert response.json()["models"] == []


async def test_every_model_metric_names_the_results_file_it_came_from() -> None:
    """§14.6 has no exemption for metrics served over HTTP."""
    async with _client() as client:
        response = await client.get("/api/v1/models/status")

    for model in response.json()["models"]:
        for metric in model["metrics"]:
            assert metric["source"], f"{model['name']} serves an unsourced metric"
