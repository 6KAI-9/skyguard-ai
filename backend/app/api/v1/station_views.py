"""The two station surfaces that are assembled rather than read: the twin, and the advice.

Everything else on the detail and health routes is a row the record already
holds. These two are composed — the profile from the loaded bundle, the
maintenance note from §12.3's own risk levels — so the rule each follows is
stated here, in one place, rather than inline in a handler (ADR-0061).
"""

from __future__ import annotations

from collections.abc import Mapping

from app.api.v1.system import bundle_written_at
from app.schemas.common import DegradationRisk, Variable
from app.schemas.stations import DigitalTwinProfile, VariableHealth
from app.services.runtime import Runtime


def twin_profile(runtime: Runtime, station_id: str) -> DigitalTwinProfile:
    """What the loaded bundle knows of this station's learned normal (§10.2).

    - `residual_scale` is the bundle's sigma_r for the three measured variables —
      the unit FaultLab injects in. Vapour pressure's sigma_r is in the bundle for
      §12.1's tree but is derived, and `Variable` has no member for it (§2).
    - `trained_at` is when the bundle landed, the same fact `/models/status`
      reports, and only for a station the bundle actually fitted.
    - `observations_used` and `diurnal_amplitude_c` are **null**: the bundle
      records neither, and computing a stand-in from stored readings would
      describe the record, not the twin (ADR-0061).
    """
    bundle = runtime.bundle
    if bundle is None or station_id not in bundle.scales:
        return DigitalTwinProfile()

    scales = bundle.scales[station_id]
    return DigitalTwinProfile(
        trained_at=bundle_written_at(runtime) if station_id in bundle.stations else None,
        residual_scale={
            variable: scales[variable.value] for variable in Variable if variable.value in scales
        },
    )


def maintenance_recommendation(current: Mapping[Variable, VariableHealth]) -> str | None:
    """One sentence naming each variable at HIGH degradation risk; otherwise nothing.

    A human decision (ADR-0061): HIGH only. §12.3 raises MEDIUM for any
    significant drift or anomaly penalty, so a note at MEDIUM would fire often
    enough to be ignored. HIGH is a significant drift *and* low health. There is
    no date in the sentence, by §20.1: a visit is recommended, not a failure
    predicted.
    """
    failing = [
        variable.value
        for variable in Variable
        if variable in current and current[variable].degradation_risk is DegradationRisk.HIGH
    ]
    if not failing:
        return None

    named = failing[0] if len(failing) == 1 else ", ".join(failing[:-1]) + " and " + failing[-1]
    plural = "sensor" if len(failing) == 1 else "sensors"
    return (
        f"Inspect the {named} {plural} at the next scheduled visit: degradation risk is "
        f"HIGH, from a significant drift with low health."
    )
