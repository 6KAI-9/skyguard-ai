"""ADR-0008's network-consistency view, including the degradation rule.

ADR-0008 makes one behaviour explicitly testable rather than a nicety: *"With
few stations reporting at a timestamp the z-score is meaningless. The panel must
show 'insufficient network coverage' rather than a confident number computed
from two stations."* That is the substance of this file, and it is the row
`docs/TESTING_MATRIX.md` carries for this endpoint.

The other thing under test is the framing constraint. ADR-0008 and §20.1 both
forbid presenting this as spatial anomaly detection, so the response must not
carry an anomaly score, a severity, or anything else that would let the panel
read as evidence that fed a verdict.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text

from app.schemas.stations import DEFAULT_MINIMUM_REPORTING_STATIONS
from main import app

#: The network these assertions describe. P7.4c-2 moved this route off
#: `fixtures.NETWORK_TEMPERATURES` and onto the `observations` table, so the
#: readings are written here instead of invented in the app. Every assertion
#: below is unchanged: ADR-0008's rules are about the *view*, not about where
#: its numbers came from.
#:
#: `AWS-006` is the outlier, replacing the fixture's `AWS-042` — a handle the
#: mock invented and the vendored network (`AWS-001`..`AWS-009`) does not have.
_AT = datetime(2026, 9, 15, 9, 0, tzinfo=UTC)
_NETWORK: dict[str, float] = {
    "AWS-001": 30.0,
    "AWS-002": 30.5,
    "AWS-003": 31.0,
    "AWS-004": 29.5,
    "AWS-005": 30.2,
    "AWS-006": 44.0,
}


@pytest.fixture(autouse=True)
async def _network() -> None:
    """Put the network in the database the route now reads."""
    async with app.state.runtime.session_factory() as session:
        for station_id, temperature in _NETWORK.items():
            await session.execute(
                text(
                    "INSERT INTO observations (station_id, observed_at, temperature_c, "
                    "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                    "VALUES (:s, :at, :t, 1006.0, 'MSL', 70.0, 'test')"
                ),
                {"s": station_id, "at": _AT, "t": temperature},
            )
        await session.commit()


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


async def _get(**params: object) -> httpx.Response:
    async with _client() as client:
        return await client.get("/api/v1/stations/network-consistency", params=params)


#: One hour past the full network above. Writing here moves the network's
#: latest instant, which is what the route reads.
_LATER = _AT + timedelta(hours=1)


async def _only(count: int) -> None:
    """Make exactly `count` stations the network's latest reporters.

    The route answers for the most recent instant *any* station reported and
    returns the stations stamped exactly there, so a thin network is produced
    by writing one. It used to be produced by a `reporting=` query parameter
    that truncated the result after the query — a published parameter that made
    the endpoint under-report on request, which is the one thing these routes
    are not allowed to do. Removed in P7.7's review; the state it faked is
    written here instead, so these assertions now describe a network the route
    could actually meet.

    `count == 0` is a station that reported with its thermometer dropped: the
    row exists at the latest instant and the reading does not. That is the
    honest zero, and it exercises the `IS NOT NULL` filter the route relies on.
    """
    async with app.state.runtime.session_factory() as session:
        for index, station_id in enumerate(list(_NETWORK)[: count or 1]):
            await session.execute(
                text(
                    "INSERT INTO observations (station_id, observed_at, temperature_c, "
                    "pressure_hpa, pressure_reference, relative_humidity_pct, source) "
                    "VALUES (:s, :at, :t, 1006.0, 'MSL', 70.0, 'test')"
                ),
                {"s": station_id, "at": _LATER, "t": None if count == 0 else 30.0 + index},
            )
        await session.commit()


async def test_full_network_reports_z_scores() -> None:
    response = await _get()
    body = response.json()

    assert response.status_code == 200
    assert body["sufficient_coverage"] is True
    assert body["reporting_stations"] >= DEFAULT_MINIMUM_REPORTING_STATIONS
    assert body["note"] is None
    assert all(d["robust_z"] is not None for d in body["deviations"])


@pytest.mark.parametrize("reporting", [0, 1, 2, DEFAULT_MINIMUM_REPORTING_STATIONS - 1])
async def test_thin_network_withholds_every_z_score(reporting: int) -> None:
    """ADR-0008's rule, at every count below the floor — including two stations,
    the case the ADR names specifically."""
    await _only(reporting)
    response = await _get()
    body = response.json()

    assert response.status_code == 200
    assert body["reporting_stations"] == reporting
    assert body["sufficient_coverage"] is False
    assert body["note"] == "insufficient network coverage"
    assert all(d["robust_z"] is None for d in body["deviations"])


async def test_thin_network_still_shows_who_reported() -> None:
    """Withholding the z-score is not the same as withholding the data.

    The operator should be able to see *that* the network was quiet. Returning
    an empty list would make "two stations reported" indistinguishable from
    "the endpoint is broken".
    """
    await _only(2)
    response = await _get()
    body = response.json()

    assert len(body["deviations"]) == 2
    assert all(d["reported"] is True for d in body["deviations"])
    assert all(d["value"] is not None for d in body["deviations"])


async def test_a_withheld_z_score_is_null_and_never_zero() -> None:
    """Zero is a claim: it says this station sits exactly at the network median.

    Substituting it for "we don't know" is the precise failure ADR-0008 is
    guarding against, and it would render as a perfectly centred bar rather
    than as an absent one.
    """
    await _only(2)
    values = [d["robust_z"] for d in (await _get()).json()["deviations"]]

    assert values, "no rows came back, so this asserts nothing"
    assert all(value is None for value in values)
    assert 0 not in values and 0.0 not in values


async def test_the_floor_is_caller_visible_and_adjustable() -> None:
    """The threshold is a judgement, so it is in the payload rather than implied."""
    body = (await _get(minimum_stations=99)).json()

    assert body["minimum_stations"] == 99
    assert body["sufficient_coverage"] is False


async def test_the_outlier_station_has_the_largest_deviation() -> None:
    """AWS-006 is the spiking station in the network written above.

    Not a claim about the algorithm's quality — the readings are fixed — but it
    does prove the z-scores are computed against the network rather than being
    a constant, which a shape-only assertion would not catch.
    """
    body = (await _get()).json()
    by_magnitude = sorted(body["deviations"], key=lambda d: abs(d["robust_z"]), reverse=True)

    assert by_magnitude[0]["station_id"] == "AWS-006"


async def test_the_panel_carries_no_verdict_fields() -> None:
    """§20.1 / ADR-0008: this is context, never evidence that fed a verdict."""
    body = (await _get()).json()
    forbidden = {"anomaly", "anomaly_score", "severity", "score", "verdict", "extreme_guard"}

    assert not forbidden & set(body)
    for deviation in body["deviations"]:
        assert not forbidden & set(deviation)
