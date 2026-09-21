"""How one `HealthReport` becomes one `sensor_health` row.

`engine.health.assess` already produces every field the table has a column for;
until P7.4c-2 `inference._health_for` kept only the number and threw the rest
away. The mapping is small, but three decisions in it change what the record
says, and each is pinned here because none of them would raise if got wrong.

1. **Units.** Theil-Sen runs over positions on the hourly grid, so its slope is
   per *hour*; the column is `drift_slope_per_day`. Storing the raw slope would
   understate every drift 24-fold and nothing would notice — both are floats.
2. **An unfitted slope is null, not zero.** `theil_sen` reports "could not fit"
   as `slope=None` with a `(0.0, 0.0)` interval. Copying that interval would
   store a confident zero-width interval around nothing, which §20.1 forbids.
3. **The integer never overstates health.** Floored, as trust is, so 59.9 is
   stored as 59 and does not cross §12.3's risk boundary at 60 by rounding.
"""

from __future__ import annotations

import pytest

from app.db.repositories.health import health_columns
from app.engine.health import DegradationOutlook, DegradationRisk, HealthReport, SlopeEstimate

_BASIS = "linear continuation of the Theil-Sen drift, with a 95% interval"


def _report(
    *,
    health: float = 80.0,
    drift: SlopeEstimate | None = None,
    risk: DegradationRisk = DegradationRisk.LOW,
    hours: float | None = None,
) -> HealthReport:
    return HealthReport(
        health=health,
        penalties={"anomaly": 0.1, "drift": 0.0, "missing": 0.0, "instability": 0.05},
        drift=drift or SlopeEstimate(slope=0.01, low=0.005, high=0.02, significant=True),
        risk=risk,
        outlook=DegradationOutlook(hours, None, None, _BASIS),
    )


def test_the_hourly_slope_is_stored_per_day_with_its_interval() -> None:
    columns = health_columns(
        _report(drift=SlopeEstimate(slope=0.01, low=0.005, high=0.02, significant=True))
    )

    assert columns["drift_slope_per_day"] == pytest.approx(0.24)
    assert columns["drift_ci_low"] == pytest.approx(0.12)
    assert columns["drift_ci_high"] == pytest.approx(0.48)
    assert columns["drift_significant"] is True


def test_a_slope_that_could_not_be_fitted_is_stored_as_null_not_zero() -> None:
    columns = health_columns(
        _report(drift=SlopeEstimate(slope=None, low=0.0, high=0.0, significant=False))
    )

    assert columns["drift_slope_per_day"] is None
    assert columns["drift_ci_low"] is None
    assert columns["drift_ci_high"] is None
    assert columns["drift_significant"] is None


def test_health_is_floored_so_it_cannot_round_across_a_risk_boundary() -> None:
    assert health_columns(_report(health=59.9))["health"] == 59
    assert health_columns(_report(health=100.0))["health"] == 100
    assert health_columns(_report(health=0.0))["health"] == 0


def test_risk_outlook_and_penalties_are_carried_as_the_engine_stated_them() -> None:
    report = _report(risk=DegradationRisk.HIGH, hours=36.5)

    columns = health_columns(report)

    assert columns["degradation_risk"] == "HIGH"
    assert columns["hours_to_threshold"] == pytest.approx(36.5)
    assert columns["penalties"] == report.penalties


def test_no_reachable_threshold_is_stored_as_null() -> None:
    assert health_columns(_report(hours=None))["hours_to_threshold"] is None
