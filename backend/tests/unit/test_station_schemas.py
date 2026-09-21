"""Where the station contract meets §12.3's actual output.

One field in this contract was invented before the engine that fills it existed,
and it was invented wrong. `VariableHealth.degradation_risk` was a float in
[0, 1] — the Day-2 fixture put 0.62, 0.08 and 0.11 in it — while §12.3 produces
three levels and the `sensor_health` column stores exactly those three strings.

ADR-0057 widens the contract to the enum rather than mapping the levels onto
numbers. These tests pin both halves of that: the levels are accepted, and a
float is not. The second half matters more than it looks — if the field stayed
permissive, the fixture's 0.62 would keep validating and the mismatch would
survive the rename.
"""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.engine.health import DegradationRisk
from app.schemas.stations import (
    DigitalTwinProfile,
    StationDetail,
    StationSummary,
    VariableHealth,
)


@pytest.mark.parametrize("level", ["LOW", "MEDIUM", "HIGH"])
def test_degradation_risk_accepts_the_three_levels_section_12_3_produces(level: str) -> None:
    """The wire form is the level, not a number standing in for one."""
    health = VariableHealth(health=80, degradation_risk=level)

    assert health.degradation_risk is DegradationRisk(level)


def test_degradation_risk_refuses_a_float() -> None:
    """The Day-2 fixture's 0.62 must stop validating, or nothing has changed.

    A float here was fake precision: §12.3 has no fourth level between MEDIUM
    and HIGH to express, so any number put in this field was a presentation
    choice dressed as a measurement (§14.6).
    """
    with pytest.raises(ValidationError):
        VariableHealth(health=80, degradation_risk=0.62)  # type: ignore[arg-type]


def test_the_contract_enum_is_the_engine_enum_not_a_copy() -> None:
    """One definition, imported, never transcribed.

    `app.engine.health` already imports `EvidenceChannel`, `QCFlag`,
    `RootCauseType` and `Variable` from `app.schemas.common`, so the direction
    is established. A second enum with the same three members would be two
    things that can drift, and the `sensor_health` CHECK constraint would then
    be pinned to whichever one the writer happened to import.
    """
    from app.schemas.common import DegradationRisk as ContractRisk

    assert DegradationRisk is ContractRisk


# ---------------------------------------------------------------------------
# "Never assessed" has a value of its own (ADR-0060)
# ---------------------------------------------------------------------------

_STATION = {
    "id": "AWS-001",
    "name": "Test station",
    "latitude": 28.6,
    "longitude": 77.2,
    "elevation_m": 216.0,
}


def test_a_station_never_assessed_carries_null_status_health_and_trust() -> None:
    """A seeded station nothing has scored is a real state, and it is not NORMAL.

    With the three fields required, the only way to list such a station was to
    fill them - and every filler (NORMAL, 100, 100) is a confident statement
    about an instrument nobody has looked at.
    """
    summary = StationSummary(**_STATION, status=None, health=None, trust=None)

    assert summary.status is None
    assert summary.health is None
    assert summary.trust is None


def test_an_assessed_station_is_still_held_to_the_scale() -> None:
    """Nullable widens the field by one value; it does not loosen the bounds."""
    with pytest.raises(ValidationError):
        StationSummary(**_STATION, status="NORMAL", health=101, trust=50)
    with pytest.raises(ValidationError):
        StationSummary(**_STATION, status="NORMAL", health=50, trust=-1)


def test_a_station_that_never_reported_has_no_pressure_reference() -> None:
    """The reference is a property of readings; with none, there is none (ADR-0061)."""
    detail = StationDetail(
        station=StationSummary(**_STATION),
        pressure_reference=None,
        profile=DigitalTwinProfile(),
    )

    assert detail.pressure_reference is None


def test_a_twin_whose_fit_size_was_not_recorded_says_so() -> None:
    """The bundle does not record how many rows a twin was fitted on (ADR-0061).

    Zero would claim a twin fitted on nothing; any other number would be a
    guess under a name that says it was counted.
    """
    assert DigitalTwinProfile().observations_used is None
    with pytest.raises(ValidationError):
        DigitalTwinProfile(observations_used=-1)
