"""§12.2 -- which sensor is faulty, not just what kind of fault.

ROADMAP §12.2: "Beyond *what kind of fault*, report *which sensor*. Use the
`dT / dRH / de` decision table in §10.4 plus per-variable residual magnitudes."
It is what converts "an anomaly occurred at AWS-042" into "AWS-042's temperature
sensor is faulty; pressure and humidity remain trustworthy" -- §12.2's own words
for the difference between an alert and an **actionable** alert.

**Two of §10.4's four rows name no sensor**, and that is the whole shape of this
module (ADR-0040 decision 1). The table's third and fourth rows conclude "real
event -- preserve": a genuine warm-air advection raises `T` while `e` stays put,
so `RH` falls to compensate. An attribution layer that always answers turns every
heatwave into a maintenance ticket, in the field an operator is most likely to act
on. `faulty_variable` is therefore optional by construction.

**Pressure is not in §10.4's table at all.** It is reached only through §12.2's
"plus per-variable residual magnitudes" -- the second route, tried when the
thermodynamic signature does not match (decision 2). That is deliberate routing,
not an unimplemented branch.

**`confidence` is a margin, and it is not a probability** (decision 3). It is the
separation between the winning variable's evidence and the runner-up's: "how much
more does this look like the temperature sensor than the next candidate", which is
what someone deciding where to send an engineer needs. Nothing here is calibrated,
and ADR-0034 spent a whole item earning the word "probability" for a field that
was. The two travel as separate fields in §15's payload for that reason.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import numpy.typing as npt
import polars as pl

from app.engine.physics import vapour_pressure

__all__ = ["Attribution", "Signature", "attribute"]

FloatArray = npt.NDArray[np.float64]

MEASURED_VARIABLES: tuple[str, ...] = ("temperature", "pressure", "humidity")


class Signature(StrEnum):
    """Which row of §10.4's table matched, reported so the verdict is auditable."""

    TEMPERATURE_SENSOR = "TEMPERATURE_SENSOR"
    HUMIDITY_SENSOR = "HUMIDITY_SENSOR"
    REAL_EVENT = "REAL_EVENT"
    RESIDUAL_MAGNITUDE = "RESIDUAL_MAGNITUDE"
    STUCK_SENSOR = "STUCK_SENSOR"
    SILENT_SENSOR = "SILENT_SENSOR"
    NONE = "NONE"


@dataclass(frozen=True)
class Attribution:
    """§12.2's output per row: the sensor, how clearly, and on what grounds."""

    faulty_variable: pl.Series
    confidence: pl.Series
    signature: pl.Series


#: Where a standardised change counts as "large" in §10.4's table.
#: <!-- threshold: a decision-table cut point, an input, not a measurement -->
_LARGE = 3.0

#: Where it counts as "~0" -- small enough that the table calls it unchanged.
#: <!-- threshold: a decision-table cut point, an input, not a measurement -->
_SMALL = 1.0

#: How far the winning margin must stretch before confidence saturates at 1.
#: Taken from §9.1's **gross** severity multiple (`SPIKE_K[GROSS]`), so the field
#: spans the range of faults this system is actually built for: a mild spike earns
#: a modest confidence and only a textbook one reaches 1.0. The first draft used 6,
#: which is barely above the mild rung -- every fault above trivial saturated, and a
#: confidence that is always 1.00 tells an operator nothing while looking certain.
#: <!-- threshold: §9.1's gross severity multiple, an input, not a measurement -->
_MARGIN_SATURATION = 25.0


def _column(frame: pl.DataFrame, name: str) -> FloatArray:
    return np.asarray(frame[name].cast(pl.Float64).to_numpy(), dtype=np.float64)


def _deltas(values: FloatArray) -> FloatArray:
    change = np.full(values.size, np.nan, dtype=np.float64)
    change[1:] = values[1:] - values[:-1]
    return change


def _vapour_pressure(temperature: FloatArray, humidity: FloatArray) -> FloatArray:
    """`e` per row, or NaN where either input is absent or out of physical range."""
    out = np.full(temperature.size, np.nan, dtype=np.float64)
    for index in range(temperature.size):
        t_value, rh_value = temperature[index], humidity[index]
        if np.isnan(t_value) or np.isnan(rh_value):
            continue
        try:
            out[index] = vapour_pressure(float(t_value), float(rh_value))
        except (ValueError, ArithmeticError):
            continue
    return out


def _confidence(margin: float) -> float:
    return float(min(max(margin, 0.0) / _MARGIN_SATURATION, 1.0))


def _validate(frame: pl.DataFrame, scales: Mapping[str, float]) -> None:
    missing = [name for name in MEASURED_VARIABLES if name not in frame.columns]
    if missing:
        raise ValueError(f"attribution.attribute: frame is missing {missing}")
    for name in (*MEASURED_VARIABLES, "vapour_pressure"):
        scale = scales.get(name)
        if scale is None or scale <= 0.0:
            raise ValueError(
                f"attribution.attribute: scale for {name} must be positive; got {scale}"
            )


def _by_residual(
    changes: Mapping[str, FloatArray], scales: Mapping[str, float], index: int
) -> tuple[str | None, float | None, str]:
    """§12.2's second route -- and the only way pressure is ever named."""
    standardised = {name: abs(changes[name][index]) / scales[name] for name in MEASURED_VARIABLES}
    ranked = sorted(standardised.items(), key=lambda pair: (-pair[1], pair[0]))
    leader, best = ranked[0]
    runner_up = ranked[1][1] if len(ranked) > 1 else 0.0
    if np.isnan(best) or best < _LARGE:
        return None, None, Signature.NONE
    return leader, _confidence(best - runner_up), Signature.RESIDUAL_MAGNITUDE


def _runs(values: FloatArray, *, of_missing: bool) -> FloatArray:
    """Per row, how long this variable has repeated its value -- or been absent.

    Repetitions count *repeats* (a fresh value is 0), the same quantity Channel
    E's repetition view scores, so a stuck sensor and the channel that caught it
    are describing one thing.
    """
    runs = np.zeros(values.size, dtype=np.float64)
    for index in range(values.size):
        current, previous = values[index], values[index - 1] if index else np.nan
        if of_missing:
            held = bool(np.isnan(current))
        else:
            held = index > 0 and not np.isnan(current) and current == previous
        if held:
            runs[index] = (runs[index - 1] if index else 0.0) + 1.0
    return runs


def _by_run(
    runs: Mapping[str, FloatArray], index: int, signature: Signature
) -> tuple[str | None, float | None, str]:
    """Name the variable held longest at this row, or nobody on a tie or no run.

    Confidence is the leader's share of lead over the runner-up, `(a - b) / a`:
    1 when only one sensor is held, falling toward 0 as another catches up.
    """
    ranked = sorted(((runs[name][index], name) for name in MEASURED_VARIABLES), reverse=True)
    (best, leader), (runner_up, _) = ranked[0], ranked[1]
    if best <= 0.0 or best == runner_up:
        return None, None, Signature.NONE
    return leader, float((best - runner_up) / best), signature


#: The tree's causes whose signature is the *absence* of change, and the run
#: that names their sensor. The table and the residual route read changes, so
#: on these they name whichever sensor is still moving -- the working one.
_BY_RUN: dict[str, tuple[bool, Signature]] = {
    "FROZEN": (False, Signature.STUCK_SENSOR),
    "MISSING": (True, Signature.SILENT_SENSOR),
}


def attribute(
    frame: pl.DataFrame,
    *,
    scales: Mapping[str, float],
    root_causes: Sequence[str | None] | None = None,
) -> Attribution:
    """§10.4's table first, per-variable residual magnitude second.

    `scales` gives the per-variable change scale from the clean record -- inputs to
    the table, never fitted here, so this runs unchanged on real observations where
    no label exists (ADR-0040 decision 4).

    `root_causes`, when given, is §12.1's answer per row. On FROZEN and MISSING
    rows the sensor is named by its run instead: those faults are the absence of
    change, which a change-based table cannot see -- it named the working sensor
    beside a stuck hygrometer (BLOCKERS 2026-09-24 finding 3), the same
    blindness ADR-0024 recorded for Channel D.
    """
    _validate(frame, scales)

    values = {name: _column(frame, name) for name in MEASURED_VARIABLES}
    runs = {
        of_missing: {
            name: _runs(values[name], of_missing=of_missing) for name in MEASURED_VARIABLES
        }
        for of_missing in (False, True)
    }
    changes = {name: _deltas(values[name]) for name in MEASURED_VARIABLES}
    delta_e = _deltas(_vapour_pressure(values["temperature"], values["humidity"]))

    variables: list[str | None] = []
    confidences: list[float | None] = []
    signatures: list[str] = []

    for index in range(frame.height):
        cause = None if root_causes is None else root_causes[index]
        if cause in _BY_RUN:
            of_missing, run_signature = _BY_RUN[cause]
            variable, confidence, signature = _by_run(runs[of_missing], index, run_signature)
            variables.append(variable)
            confidences.append(confidence)
            signatures.append(signature)
            continue

        d_t = changes["temperature"][index] / scales["temperature"]
        d_rh = changes["humidity"][index] / scales["humidity"]
        d_e = delta_e[index] / scales["vapour_pressure"]

        if np.isnan(d_t) or np.isnan(d_rh) or np.isnan(d_e):
            variables.append(None)
            confidences.append(None)
            signatures.append(Signature.NONE)
            continue

        big_t, big_rh, big_e = abs(d_t) >= _LARGE, abs(d_rh) >= _LARGE, abs(d_e) >= _LARGE
        flat_t, flat_rh = abs(d_t) <= _SMALL, abs(d_rh) <= _SMALL
        opposed = big_t and big_rh and bool(np.sign(d_t) == -np.sign(d_rh))

        # Rows 3 and 4 first: `e` holding while T and RH move against each other is
        # the air behaving, and must not be read as either sensor failing.
        if opposed and not big_e:
            variables.append(None)
            confidences.append(None)
            signatures.append(Signature.REAL_EVENT)
        elif big_e and big_t and flat_rh:
            variables.append("temperature")
            confidences.append(_confidence(abs(d_e) - abs(d_rh)))
            signatures.append(Signature.TEMPERATURE_SENSOR)
        elif big_e and big_rh and flat_t:
            variables.append("humidity")
            confidences.append(_confidence(abs(d_e) - abs(d_t)))
            signatures.append(Signature.HUMIDITY_SENSOR)
        else:
            variable, confidence, signature = _by_residual(changes, scales, index)
            variables.append(variable)
            confidences.append(confidence)
            signatures.append(signature)

    return Attribution(
        faulty_variable=pl.Series("faulty_variable", variables, dtype=pl.String),
        confidence=pl.Series("attribution_confidence", confidences, dtype=pl.Float64),
        signature=pl.Series("signature", signatures, dtype=pl.String),
    )
