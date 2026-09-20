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
from app.schemas.stations import VariableHealth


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
