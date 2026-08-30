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

import httpx
import pytest

from app.schemas.stations import DEFAULT_MINIMUM_REPORTING_STATIONS
from main import app


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://skyguard.test"
    )


async def _get(**params: object) -> httpx.Response:
    async with _client() as client:
        return await client.get("/api/v1/stations/network-consistency", params=params)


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
    response = await _get(reporting=reporting)
    body = response.json()

    assert response.status_code == 200
    assert body["sufficient_coverage"] is False
    assert body["note"] == "insufficient network coverage"
    assert all(d["robust_z"] is None for d in body["deviations"])


async def test_thin_network_still_shows_who_reported() -> None:
    """Withholding the z-score is not the same as withholding the data.

    The operator should be able to see *that* the network was quiet. Returning
    an empty list would make "two stations reported" indistinguishable from
    "the endpoint is broken".
    """
    response = await _get(reporting=2)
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
    values = [d["robust_z"] for d in (await _get(reporting=2)).json()["deviations"]]

    assert values, "the fixture produced no rows, so this asserts nothing"
    assert all(value is None for value in values)
    assert 0 not in values and 0.0 not in values


async def test_the_floor_is_caller_visible_and_adjustable() -> None:
    """The threshold is a judgement, so it is in the payload rather than implied."""
    body = (await _get(minimum_stations=99)).json()

    assert body["minimum_stations"] == 99
    assert body["sufficient_coverage"] is False


async def test_the_outlier_station_has_the_largest_deviation() -> None:
    """AWS-042 is the spiking station in the fixture network.

    Not a claim about the algorithm's quality — it is a fixed fixture — but it
    does prove the z-scores are computed against the network rather than being
    a constant, which a shape-only assertion would not catch.
    """
    body = (await _get()).json()
    by_magnitude = sorted(body["deviations"], key=lambda d: abs(d["robust_z"]), reverse=True)

    assert by_magnitude[0]["station_id"] == "AWS-042"


async def test_the_panel_carries_no_verdict_fields() -> None:
    """§20.1 / ADR-0008: this is context, never evidence that fed a verdict."""
    body = (await _get()).json()
    forbidden = {"anomaly", "anomaly_score", "severity", "score", "verdict", "extreme_guard"}

    assert not forbidden & set(body)
    for deviation in body["deviations"]:
        assert not forbidden & set(deviation)
