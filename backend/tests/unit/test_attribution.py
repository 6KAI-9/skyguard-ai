"""Tests for §12.2's faulty-variable attribution (ADR-0040).

§10.4's decision table is the specification, and the thing most easily got wrong is
that **two of its four rows name no sensor at all**.
`test_genuine_advection_names_no_sensor` is therefore the load-bearing test here: an
attribution layer that always answers converts every real heat surge into a maintenance
ticket, in the one field an operator is most likely to act on.

The table, from §10.4:

| `dT`     | `dRH`                 | `de`                   | conclusion            |
|----------|-----------------------|------------------------|-----------------------|
| large    | ~0                    | large                  | temperature is faulty |
| ~0       | large                 | large                  | humidity is faulty    |
| large    | large, opposite sign  | small                  | real -- advection     |
| moderate | moderate              | moderate but sustained | real -- air mass      |
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.engine.attribution import Signature, attribute

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)
SCALES = {"temperature": 1.0, "pressure": 1.0, "humidity": 2.0, "vapour_pressure": 1.0}

Row = tuple[float | None, float | None, float | None]


def _frame(rows: list[Row]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * len(rows),
            "time": [START + dt.timedelta(hours=index) for index in range(len(rows))],
            "temperature": [row[0] for row in rows],
            "pressure": [row[1] for row in rows],
            "humidity": [row[2] for row in rows],
        },
        schema_overrides={
            "temperature": pl.Float64,
            "pressure": pl.Float64,
            "humidity": pl.Float64,
        },
    )


def _calm(count: int) -> list[Row]:
    return [(31.0, 1010.0, 72.0) for _ in range(count)]


# ---------------------------------------------------------------------------
# §10.4's four rows
# ---------------------------------------------------------------------------


def test_a_temperature_spike_with_unchanged_humidity_attributes_temperature() -> None:
    """§10.4's own worked example: T 31->55 at RH 72 implies `e` tripled."""
    rows = [*_calm(6), (55.0, 1010.0, 72.0), *_calm(3)]
    result = attribute(_frame(rows), scales=SCALES)

    assert result.faulty_variable[6] == "temperature"
    assert result.signature[6] == Signature.TEMPERATURE_SENSOR
    assert result.confidence[6] is not None
    assert 0.0 <= float(result.confidence[6]) <= 1.0


def test_a_humidity_jump_with_unchanged_temperature_attributes_humidity() -> None:
    rows = [*_calm(6), (31.0, 1010.0, 20.0), *_calm(3)]
    result = attribute(_frame(rows), scales=SCALES)

    assert result.faulty_variable[6] == "humidity"
    assert result.signature[6] == Signature.HUMIDITY_SENSOR


def test_genuine_advection_names_no_sensor() -> None:
    """The row that matters most. T rises, RH falls to compensate, `e` barely
    moves -- real weather. Naming a sensor here sends an engineer to a heatwave."""
    rows = [*_calm(6), (38.0, 1010.0, 48.0), *_calm(3)]
    result = attribute(_frame(rows), scales=SCALES)

    assert result.faulty_variable[6] is None
    assert result.signature[6] == Signature.REAL_EVENT


def test_a_calm_row_attributes_nothing() -> None:
    result = attribute(_frame(_calm(10)), scales=SCALES)
    assert set(result.faulty_variable.to_list()) == {None}
    assert set(result.signature.to_list()) == {Signature.NONE}


# ---------------------------------------------------------------------------
# The residual route, which is the only way pressure is ever reached
# ---------------------------------------------------------------------------


def test_pressure_is_attributed_through_the_residual_route() -> None:
    """§10.4's table has no pressure row at all; §12.2's "plus per-variable
    residual magnitudes" is what covers it, and this is that path."""
    rows = [*_calm(6), (31.0, 1030.0, 72.0), *_calm(3)]
    result = attribute(_frame(rows), scales=SCALES)

    assert result.faulty_variable[6] == "pressure"
    assert result.signature[6] == Signature.RESIDUAL_MAGNITUDE


def test_the_thermodynamic_signature_outranks_the_residual_route() -> None:
    """A T spike moves both the table and the residuals; the table decides, because
    it is the one that knows *why*."""
    rows = [*_calm(6), (55.0, 1010.0, 72.0), *_calm(3)]
    result = attribute(_frame(rows), scales=SCALES)
    assert result.signature[6] == Signature.TEMPERATURE_SENSOR


# ---------------------------------------------------------------------------
# Confidence, and what it is not
# ---------------------------------------------------------------------------


def test_confidence_is_absent_when_no_variable_is_named() -> None:
    """A confidence attached to nothing is a number waiting to be misread."""
    result = attribute(_frame(_calm(10)), scales=SCALES)
    assert set(result.confidence.to_list()) == {None}


def test_a_clearer_signature_earns_a_higher_confidence() -> None:
    mild = attribute(_frame([*_calm(6), (36.0, 1010.0, 72.0), *_calm(3)]), scales=SCALES)
    blatant = attribute(_frame([*_calm(6), (55.0, 1010.0, 72.0), *_calm(3)]), scales=SCALES)

    assert mild.confidence[6] is not None
    assert blatant.confidence[6] is not None
    assert float(blatant.confidence[6]) > float(mild.confidence[6])


# ---------------------------------------------------------------------------
# Missing data and validation
# ---------------------------------------------------------------------------


def test_a_row_with_a_missing_value_attributes_nothing() -> None:
    """An absent reading is not evidence about which sensor failed."""
    rows = [*_calm(6), (None, 1010.0, 72.0), *_calm(3)]
    result = attribute(_frame(rows), scales=SCALES)
    assert result.faulty_variable[6] is None


def test_the_opening_row_has_no_deltas_and_attributes_nothing() -> None:
    result = attribute(_frame(_calm(4)), scales=SCALES)
    assert result.faulty_variable[0] is None


def test_it_refuses_a_frame_missing_a_measured_variable() -> None:
    with pytest.raises(ValueError, match="humidity"):
        attribute(_frame(_calm(4)).drop("humidity"), scales=SCALES)


def test_it_refuses_a_scale_that_is_not_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        attribute(_frame(_calm(4)), scales={**SCALES, "vapour_pressure": 0.0})


# ---------------------------------------------------------------------------
# faults whose signature is the absence of change
# ---------------------------------------------------------------------------


def _warming_with_humidity_stuck(stuck_hours: int) -> list[Row]:
    """Temperature climbs 4 degC an hour; the hygrometer holds one value.

    A working hygrometer would fall as the air warms. A stuck one does not, so
    `e` rises with T while RH stays flat -- §10.4's row 1, "temperature sensor",
    read off a sensor that is the only one still working correctly.
    """
    return [(20.0 + 4.0 * hour, 1010.0 + 0.5 * hour, 72.0) for hour in range(stuck_hours)]


def test_a_frozen_hygrometer_is_named_when_the_tree_says_frozen() -> None:
    """BLOCKERS 2026-09-24 finding 3: a frozen humidity alert named temperature.

    The table and the residual route both read *changes*, so both name whatever
    moved -- and a stuck sensor is the one that did not. The tree already knows
    the fault is FROZEN; the stuck variable is then the one whose value repeats.
    """
    rows = _warming_with_humidity_stuck(8)
    causes: list[str | None] = [None] * 7 + ["FROZEN"]

    result = attribute(_frame(rows), scales=SCALES, root_causes=causes)

    assert result.faulty_variable[7] == "humidity"
    assert result.signature[7] == Signature.STUCK_SENSOR
    assert 0.0 < float(result.confidence[7]) <= 1.0


def test_a_silent_sensor_is_named_when_the_tree_says_missing() -> None:
    rows: list[Row] = [*_calm(4), (31.0, 1010.0, None), (31.0, 1010.0, None)]
    causes: list[str | None] = [None] * 5 + ["MISSING"]

    result = attribute(_frame(rows), scales=SCALES, root_causes=causes)

    assert result.faulty_variable[5] == "humidity"
    assert result.signature[5] == Signature.SILENT_SENSOR


def test_sensors_stuck_equally_long_name_none_of_them() -> None:
    """A tie is not evidence for any of them; naming one would be a coin toss."""
    rows: list[Row] = [(35.0, 1010.0, 72.0) for _ in range(4)]
    causes: list[str | None] = [None] * 3 + ["FROZEN"]

    result = attribute(_frame(rows), scales=SCALES, root_causes=causes)

    assert result.faulty_variable[3] is None


def test_other_root_causes_keep_the_decision_table() -> None:
    rows = [*_calm(6), (55.0, 1010.0, 72.0), *_calm(3)]
    causes: list[str | None] = [None] * 6 + ["SPIKE"] + [None] * 3

    result = attribute(_frame(rows), scales=SCALES, root_causes=causes)

    assert result.faulty_variable[6] == "temperature"
    assert result.signature[6] == Signature.TEMPERATURE_SENSOR


def test_every_row_gets_an_answer() -> None:
    frame = _frame(_calm(10))
    result = attribute(frame, scales=SCALES)
    assert len(result.faulty_variable) == frame.height
    assert len(result.confidence) == frame.height
    assert len(result.signature) == frame.height
