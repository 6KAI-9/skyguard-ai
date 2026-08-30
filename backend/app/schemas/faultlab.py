"""FaultLab injection and scenario listing — the demo button, and what it can do.

§15.1 calls `/faultlab/inject` "the demo button", which is exactly right about
its importance: it is the moment a judge watches a healthy station go bad and
the system catch it. The request model is therefore strict about severity, because
"inject a spike" without a magnitude is a demo that produces a different result
every time it is run.

`seed` is on the request for the reason §9.2 gives: scenario plus seed must
produce byte-identical output. A demo that cannot be replayed cannot be
rehearsed, and an injection that cannot be replayed cannot be a test fixture.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field, model_validator

from app.schemas.common import FaultType, SeverityBand, Variable
from app.schemas.inference import ContractModel


class FaultInjectionRequest(ContractModel):
    """§15.1 `POST /faultlab/inject` — station, fault type, severity, duration."""

    station_id: str
    fault_type: FaultType
    severity_band: SeverityBand
    #: Null for station-wide faults. COMMUNICATION removes every variable at
    #: once (§9.1), so naming one variable for it would be a lie about scope.
    variable: Variable | None = None
    duration_minutes: int | None = Field(default=None, gt=0)
    #: §9.2: scenario + seed → byte-identical output. Assert this in a test.
    seed: int | None = None

    @model_validator(mode="after")
    def _station_wide_faults_do_not_name_a_variable(self) -> FaultInjectionRequest:
        if self.fault_type is FaultType.COMMUNICATION and self.variable is not None:
            raise ValueError(
                "COMMUNICATION removes every variable at once (§9.1); naming one "
                "misrepresents what the injection does"
            )
        if self.fault_type is not FaultType.COMMUNICATION and self.variable is None:
            raise ValueError(f"{self.fault_type} acts on a single variable and needs one named")
        return self


class FaultInjectionAck(ContractModel):
    """Confirmation that an injection is live, and how to identify it later."""

    injection_id: str
    station_id: str
    fault_type: FaultType
    severity_band: SeverityBand
    variable: Variable | None = None
    starts_at: datetime
    ends_at: datetime | None = None
    seed: int


class FaultScenario(ContractModel):
    """One entry of `faultlab/scenarios/*.yaml` (§9.3)."""

    id: str
    name: str
    description: str
    fault_type: FaultType
    severity_bands: list[SeverityBand]
    variables: list[Variable]
    #: Sealed suites must never be injectable from the demo button — §1.1
    #: forbids modifying `faultlab/scenarios/test/` once sealed, and an endpoint
    #: that can fire them is an endpoint that can contaminate the test set.
    sealed: bool = False


class FaultScenarioList(ContractModel):
    scenarios: list[FaultScenario]
