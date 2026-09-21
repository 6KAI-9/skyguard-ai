"""Station list, detail, history, health - and ADR-0008's network-consistency view.

The first four are §15.1's station routes. The fifth is the panel ADR-0008
accepted into P8; its endpoint is frozen here on Day 2 because adding it after
the freeze would defeat the freeze (§15.1).

Read the network-consistency model with ADR-0008's constraint in mind: it is a
**presentation-layer view**, explicitly not a sixth evidence channel and not
spatial interpolation. Nothing in this module feeds the fusion, and the UI is
forbidden from letting it read as evidence that produced a verdict.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from app.schemas.common import DegradationRisk, PressureReference, Severity, Variable
from app.schemas.inference import ContractModel, ObservedValues

#: Below this many reporting stations a robust z-score is not worth computing:
#: it uses a median and a MAD, and with a handful of stations the MAD is set by
#: one or two of them, so the "deviation" is mostly an artefact of who happened
#: to report. ADR-0008 requires the panel to say "insufficient network coverage"
#: rather than show a confident number derived from two stations.
#:
#: The value itself is a judgement, not a measurement - it is exposed as a query
#: parameter so it is visible and adjustable rather than buried, and P8 may
#: revise it against the vendored network (§6.2) with an ADR.
DEFAULT_MINIMUM_REPORTING_STATIONS = 5


class StationSummary(ContractModel):
    """One row of the Command Centre grid (§15.2).

    `status`, `health` and `trust` are **null when the station has never been
    assessed** (ADR-0060) — seeded and silent, or reporting but never scored.
    They were required until P7.4c-2, which left a real list only one way to
    show such a station: fill the fields, and every filler (NORMAL, 100, 100)
    is a confident claim about an instrument nobody has looked at. Null is the
    fourth state the grid must render as "no data", never as healthy.
    """

    id: str
    name: str
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    elevation_m: float
    climate_zone: str | None = None

    #: Severity of the station's latest verdict. Null: never scored.
    status: Severity | None = None
    #: §12.3's index, 0-100: the **worst** variable's latest point (ADR-0060),
    #: so one failing sensor is not averaged away by two sound ones. The
    #: per-variable breakdown is on the health route. Null: never assessed.
    health: int | None = Field(default=None, ge=0, le=100)
    #: §12.4's station trust off the latest verdict. Null: never scored.
    trust: int | None = Field(default=None, ge=0, le=100)
    last_reported_at: datetime | None = None


class StationList(ContractModel):
    stations: list[StationSummary]


class DigitalTwinProfile(ContractModel):
    """The station's learned normal behaviour (§10.2).

    Present on the detail route so the operator can see what "expected" means
    for *this* station rather than for a global average - a 40 degrees C
    afternoon is unremarkable in an inland arid zone and alarming on a coastal
    one.
    """

    #: How many rows the twin was fitted on. **Null: not recorded** — the bundle
    #: does not store its fit size (ADR-0061). Zero would claim a twin fitted
    #: on nothing, and any other number would be a guess under a counted name.
    observations_used: int | None = Field(default=None, ge=0)
    trained_at: datetime | None = None
    diurnal_amplitude_c: float | None = None
    residual_scale: dict[Variable, float] = Field(
        default_factory=dict,
        description="Robust MAD-based sigma_r per variable, the unit FaultLab injects in (§9.1)",
    )


class StationDetail(ContractModel):
    """§15.1 `/stations/{id}` - summary plus the digital-twin profile."""

    station: StationSummary
    #: The reference of the station's latest reading. **Null: it has never
    #: reported** (ADR-0061) — the reference is a property of readings, and a
    #: network-wide default would be wrong for a live feed sending STATION.
    pressure_reference: PressureReference | None = None
    profile: DigitalTwinProfile
    health_by_variable: dict[Variable, int] = Field(
        default_factory=dict,
        description="§12.3 is explicit that health is per variable: a station can "
        "have a healthy barometer and a dying hygrometer.",
    )


class HistoryPoint(ContractModel):
    """One downsampled point: what was observed against what was expected."""

    timestamp: datetime
    observed: ObservedValues
    expected: ObservedValues
    anomaly_score: float | None = Field(default=None, ge=0.0, le=1.0)


class StationHistory(ContractModel):
    """§15.1 `/stations/{id}/history` - a time window, downsampled.

    `downsampled_from` is reported rather than hidden: a chart drawn from 500
    points out of 40 000 is a different claim from one drawn from all of them,
    and the operator is entitled to know which they are looking at.
    """

    station_id: str
    start: datetime
    end: datetime
    interval_seconds: int = Field(gt=0)
    downsampled_from: int = Field(ge=0)
    points: list[HistoryPoint]


class DriftEstimate(ContractModel):
    """Theil-Sen slope with an interval (§12.4).

    `time_to_threshold_hours` is deliberately *not* a predicted failure date.
    §20.1 forbids that outright; this is time to threshold under linear
    continuation, and the interval is what makes that honest.
    """

    slope_per_day: float
    confidence_interval: tuple[float, float]
    time_to_threshold_hours: float | None = None


class VariableHealth(ContractModel):
    """One variable's health, with §12.3's own risk level (ADR-0057).

    `degradation_risk` was a float in [0, 1] until P7.4c. §12.3 produces three
    levels and `sensor_health.degradation_risk` stores exactly those strings, so
    the float was fake precision — there is no fourth level between MEDIUM and
    HIGH for a number to express, and any value put there was a presentation
    choice dressed as a measurement (§14.6).
    """

    health: int = Field(ge=0, le=100)
    drift: DriftEstimate | None = None
    degradation_risk: DegradationRisk


class HealthPoint(ContractModel):
    timestamp: datetime
    health_by_variable: dict[Variable, int]


class StationHealth(ContractModel):
    """§15.1 `/stations/{id}/health` - series, drift estimate + CI, degradation risk."""

    station_id: str
    current: dict[Variable, VariableHealth]
    series: list[HealthPoint]
    maintenance_recommendation: str | None = None


class StationDeviation(ContractModel):
    """One station's standing relative to its contemporaries (ADR-0008)."""

    station_id: str
    value: float | None = None
    robust_z: float | None = Field(
        default=None,
        description="Deviation from the network median in MAD units at this timestamp",
    )
    reported: bool = Field(description="False when this station had no reading at the timestamp")


class NetworkConsistency(ContractModel):
    """ADR-0008 `/stations/network-consistency` - the network context view.

    Never "spatial anomaly detection" (§20.1 framing rule, restated by ADR-0008):
    this shows what the neighbours read at the same moment. It does not infer a
    value anywhere, and it does not feed the anomaly score.

    When `sufficient_coverage` is false, `deviations` still lists who reported -
    the operator should be able to see *that* the network was quiet - but every
    `robust_z` is null. A z-score is withheld, not faked and not silently zeroed.
    """

    timestamp: datetime
    variable: Variable
    reporting_stations: int = Field(ge=0)
    minimum_stations: int = Field(ge=1)
    sufficient_coverage: bool
    network_median: float | None = None
    network_mad: float | None = None
    deviations: list[StationDeviation] = Field(default_factory=list)
    note: str | None = Field(
        default=None,
        description="Human-readable reason when coverage is insufficient (ADR-0008)",
    )
