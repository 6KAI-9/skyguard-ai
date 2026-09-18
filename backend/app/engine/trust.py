"""§12.4 -- the trust score: a product-level reliability index, not a standard.

    observation_trust = 100 - anomaly - missingness - inconsistency - degradation
    station_trust     = weighted aggregate over recent window and per-variable health

§12.4: "Present it as a **product-level reliability index**, explicitly not a
scientific standard." Nothing here is measured, because nothing could be: no label
says how much a consumer should rely on an observation, so ADR-0047 decision 4
registers no benchmark and claims no accuracy. The weights are product inputs,
marked as such.

**Conclusive evidence alone may zero trust; circumstantial evidence may not**
(ADR-0047 decision 2). A certain fault, an observation with nothing in it, and one
that is physically impossible each reach zero on their own. A degrading sensor
cannot, because it may still read correctly now.

**Trust is not the anomaly score inverted** (the frozen contract's own words). The
anomaly term reads `calibrated_probability` -- the one number this project may call
a probability (ADR-0034) -- never the raw fused score, and it is one term of four.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from app.engine.health import MAX_HEALTH, ewma_penalty
from app.engine.qc_layer0 import QCVerdict
from app.schemas.common import QCFlag, Variable

__all__ = [
    "MAX_TRUST",
    "WEIGHTS",
    "ObservationTrust",
    "observation_trust",
    "station_trust",
]

#: The contract's scale (`schemas.inference.TrustScore`): integers in `[0, 100]`.
MAX_TRUST = 100

#: ADR-0047 decision 2. Full-scale weights on the three terms whose evidence is
#: conclusive about this observation; a capped weight on the circumstantial one.
#: <!-- threshold: ADR-0047 decision 2, product inputs, not measurements -->
WEIGHTS: dict[str, float] = {
    "anomaly": 100.0,
    "missingness": 100.0,
    "inconsistency": 100.0,
    "degradation": 25.0,
}

#: How much each Layer-0 flag counts toward the inconsistency term. `MISSING` is
#: zero here because the missingness term already prices it, once.
#: <!-- threshold: ADR-0047 decision 2, product inputs, not measurements -->
_INCONSISTENCY: dict[QCFlag, float] = {
    QCFlag.GOOD: 0.0,
    QCFlag.INCONSISTENT: 0.5,
    QCFlag.DOUBTFUL: 0.5,
    QCFlag.ERRONEOUS: 1.0,
    QCFlag.MISSING: 0.0,
}

#: Station trust's two halves (ADR-0047 decision 3).
#: <!-- threshold: ADR-0047 decision 3, a product input, not a measurement -->
_RECENT_SHARE = 0.5

#: Tolerance absorbed before flooring, so binary floating point cannot cost a
#: whole point: 100 - 100 * 0.55 is 44.999..., and is meant as 45.
_FLOOR_TOLERANCE = 1e-9


@dataclass(frozen=True)
class ObservationTrust:
    """One observation's trust, with every term and penalty that produced it.

    `terms` are in `[0, 1]`; `penalties` are the points each one cost, so a
    displayed trust can always be taken apart into its causes.
    """

    trust: int
    terms: dict[str, float]
    penalties: dict[str, float]


def _to_scale(value: float) -> int:
    """Clamp to the contract's scale, then floor: rounding may never overstate trust."""
    clamped = min(max(value, 0.0), float(MAX_TRUST))
    return math.floor(clamped + _FLOOR_TOLERANCE)


def _flags(verdict: QCVerdict) -> tuple[QCFlag, QCFlag, QCFlag]:
    return (verdict.temperature, verdict.pressure, verdict.humidity)


def _checked_health(health: Mapping[Variable, float]) -> dict[Variable, float]:
    missing = [variable for variable in Variable if variable not in health]
    if missing:
        raise ValueError(
            f"trust: health is required for every measured variable; missing {missing}"
        )
    checked: dict[Variable, float] = {}
    for variable in Variable:
        value = float(health[variable])
        if not 0.0 <= value <= MAX_HEALTH:
            raise ValueError(
                f"trust: health for {variable} must be in [0, {MAX_HEALTH}]; got {value}"
            )
        checked[variable] = value
    return checked


def observation_trust(
    *,
    calibrated_probability: float | None,
    flags: QCVerdict,
    health: Mapping[Variable, float],
) -> ObservationTrust:
    """§12.4's observation trust for one row (ADR-0047 decisions 1 and 2).

    Args:
        calibrated_probability: Isotonic-calibrated P(fault), or ``None`` when the
            row could not be scored -- which takes the full anomaly penalty.
        flags: Layer-0's per-variable verdict for the row.
        health: §12.3's health for each of the three measured variables.
    """
    if calibrated_probability is not None and not 0.0 <= calibrated_probability <= 1.0:
        raise ValueError(
            f"trust: calibrated_probability must be in [0, 1] or None; got {calibrated_probability}"
        )
    checked = _checked_health(health)
    row = _flags(flags)

    terms = {
        "anomaly": 1.0 if calibrated_probability is None else float(calibrated_probability),
        "missingness": sum(flag is QCFlag.MISSING for flag in row) / len(row),
        "inconsistency": sum(_INCONSISTENCY[flag] for flag in row) / len(row),
        "degradation": 1.0 - min(checked.values()) / MAX_HEALTH,
    }
    penalties = {name: WEIGHTS[name] * value for name, value in terms.items()}
    return ObservationTrust(
        trust=_to_scale(MAX_TRUST - sum(penalties.values())),
        terms=terms,
        penalties=penalties,
    )


def station_trust(*, recent: Sequence[float], health: Mapping[Variable, float]) -> int:
    """§12.4's station trust (ADR-0047 decision 3).

    Half an EWMA of the window's observation trusts, at §12.3's half-life so both
    indices forget at the same rate, and half the mean per-variable health. An
    empty window contributes zero: a station with no recent observations has
    earned no recent trust.
    """
    for value in recent:
        if not 0.0 <= float(value) <= MAX_TRUST:
            raise ValueError(
                f"trust: recent observation trust must be in [0, {MAX_TRUST}]; got {value}"
            )
    checked = _checked_health(health)

    recent_trust = MAX_TRUST * ewma_penalty([float(value) / MAX_TRUST for value in recent])
    mean_health = sum(checked.values()) / len(checked) * (MAX_TRUST / MAX_HEALTH)
    return _to_scale(_RECENT_SHARE * recent_trust + (1.0 - _RECENT_SHARE) * mean_health)
