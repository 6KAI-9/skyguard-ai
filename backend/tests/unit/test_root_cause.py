"""Tests for §12.1 stage 1, the interpretable root-cause tree (ADR-0039).

`docs/TESTING_MATRIX.md` named this file and four of its cases before it existed:

* **TM-05** frozen value for N or more intervals -> `FROZEN`
* **TM-07** calibration step offset -> `CALIBRATION_OFFSET`, **not** `SPIKE`
* **TM-09** all variables absent -> `COMMUNICATION`, one alert rather than three
* **TM-10** multivariate inconsistency, all values individually in range ->
  `MULTIVARIATE_INCONSISTENCY` (the label half; P4 covered the detection half)

The rest of the file pins **ordering**, which ADR-0039 decision 1 makes part of the
specification rather than an implementation detail. TM-07 is the sharpest of those: a
sustained step satisfies "isolated excursion" for exactly one sample, so it comes out
`CALIBRATION_OFFSET` only because the spike rule also requires the series to *return*.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.engine.root_cause import SIGMA_R_MULTIPLE, classify
from app.schemas.common import EvidenceChannel, RootCauseType

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)
SCALES = {"temperature": 1.0, "pressure": 1.0, "humidity": 1.0}
ROWS = 48


def _frame(
    temperature: list[float | None] | None = None,
    *,
    pressure: list[float | None] | None = None,
    humidity: list[float | None] | None = None,
) -> pl.DataFrame:
    """A calm record unless a variable is given. Calm means no rule should fire."""
    base = [20.0 + 0.05 * (index % 3) for index in range(ROWS)]
    calm_pressure = [1010.0 + 0.05 * (index % 3) for index in range(ROWS)]
    calm_humidity = [60.0 + 0.05 * (index % 3) for index in range(ROWS)]
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * ROWS,
            "time": [START + dt.timedelta(hours=index) for index in range(ROWS)],
            "temperature": temperature if temperature is not None else base,
            "pressure": pressure if pressure is not None else calm_pressure,
            "humidity": humidity if humidity is not None else calm_humidity,
        },
        schema_overrides={
            "temperature": pl.Float64,
            "pressure": pl.Float64,
            "humidity": pl.Float64,
        },
    )


def _verdicts(frame: pl.DataFrame, **kwargs: object) -> list[str]:
    return classify(frame, scales=SCALES, **kwargs).to_list()  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# The matrix rows this file was named for
# ---------------------------------------------------------------------------


def test_tm09_all_variables_absent_is_one_communication_alert_not_three() -> None:
    """§12.1's first rule, and the reason it is first."""
    blank: list[float | None] = [None, None, None]
    temperature = [*[20.0] * 10, *blank, *[20.0] * (ROWS - 13)]
    pressure = [*[1010.0] * 10, *blank, *[1010.0] * (ROWS - 13)]
    humidity = [*[60.0] * 10, *blank, *[60.0] * (ROWS - 13)]

    verdicts = _verdicts(_frame(temperature, pressure=pressure, humidity=humidity))
    assert verdicts[10:13] == [RootCauseType.COMMUNICATION] * 3
    assert RootCauseType.MISSING not in verdicts[10:13]


def test_a_single_variable_gap_is_missing_not_communication() -> None:
    """The outage rule needs *all* variables absent; one sensor is not the link."""
    temperature: list[float | None] = [*[20.0] * 10, None, None, *[20.0] * (ROWS - 12)]
    verdicts = _verdicts(_frame(temperature))
    assert verdicts[10:12] == [RootCauseType.MISSING] * 2


def test_tm05_a_frozen_run_is_frozen() -> None:
    frozen = [*[20.0] * 10, *[21.5] * 12, *[20.0 + 0.05 * i for i in range(ROWS - 22)]]
    verdicts = _verdicts(_frame(frozen))
    assert RootCauseType.FROZEN in verdicts[12:22]


def test_tm07_a_sustained_step_is_calibration_offset_and_not_a_spike() -> None:
    """The mirror of the spike rule: a step never returns, so it is not a spike.

    This is the case §12.1 most obviously gets wrong if the rules are evaluated as
    independent predicates rather than in order.
    """
    before = [20.0 + 0.05 * (index % 3) for index in range(20)]
    after = [28.0 + 0.05 * (index % 3) for index in range(ROWS - 20)]
    verdicts = _verdicts(_frame([*before, *after]))
    assert verdicts[20] == RootCauseType.CALIBRATION_OFFSET
    assert verdicts[20] != RootCauseType.SPIKE


def test_tm10_multivariate_inconsistency_needs_every_value_in_range() -> None:
    """§12.1: `s_D` high **and** all values individually plausible. A value out of
    range is a different fault, and this rule must not claim it."""
    frame = _frame()
    high_coherence = pl.Series("s", [0.95] * ROWS, dtype=pl.Float64)
    verdicts = _verdicts(frame, channel_scores={EvidenceChannel.COHERENCE: high_coherence})
    assert verdicts[-1] == RootCauseType.MULTIVARIATE_INCONSISTENCY


# ---------------------------------------------------------------------------
# Spike, drop, drift, noise
# ---------------------------------------------------------------------------


def test_an_isolated_excursion_that_returns_is_a_spike() -> None:
    values = [20.0 + 0.05 * (index % 3) for index in range(ROWS)]
    values[30] = 20.0 + 2 * SIGMA_R_MULTIPLE
    verdicts = _verdicts(_frame(values))
    assert verdicts[30] == RootCauseType.SPIKE


def test_a_downward_excursion_is_a_drop_not_a_spike() -> None:
    values = [20.0 + 0.05 * (index % 3) for index in range(ROWS)]
    values[30] = 20.0 - 2 * SIGMA_R_MULTIPLE
    verdicts = _verdicts(_frame(values))
    assert verdicts[30] == RootCauseType.DROP


def test_a_monotone_ramp_is_drift() -> None:
    values = [20.0 + 0.4 * index for index in range(ROWS)]
    verdicts = _verdicts(_frame(values))
    assert RootCauseType.DRIFT in verdicts


def test_a_burst_of_variance_is_noise_and_not_a_run_of_spikes() -> None:
    """The increments stay **below** the spike threshold, so only the ratio fires.

    This is the case that corrected the rule: §12.1 says "rolling std *ratio*", and
    the first implementation read it as a multiple of `sigma_r` -- which made NOISE
    unreachable, since any window that spread out that far must contain increments
    past the spike threshold, and SPIKE is evaluated first.
    """
    values = [20.0 + 0.05 * (index % 3) for index in range(ROWS)]
    for index in range(28, 44):
        values[index] = 20.0 + (1.2 if index % 2 else -1.2)
    verdicts = _verdicts(_frame(values))
    assert RootCauseType.NOISE in verdicts[28:44]
    assert RootCauseType.SPIKE not in verdicts[28:44]


# ---------------------------------------------------------------------------
# Ordering and the refusal (ADR-0039 decisions 1 and 4)
# ---------------------------------------------------------------------------


def test_a_gap_is_never_called_frozen() -> None:
    """`MISSING` precedes `FROZEN` for this reason: a window of nulls has no
    variance either, and a variance test alone would happily call it stuck."""
    temperature: list[float | None] = [*[20.0] * 10, *[None] * 14, *[20.0] * (ROWS - 24)]
    verdicts = _verdicts(_frame(temperature))
    assert RootCauseType.FROZEN not in verdicts[10:24]
    assert verdicts[10] == RootCauseType.MISSING


def test_a_calm_record_is_unknown_rather_than_invented() -> None:
    """`UNKNOWN` is an answer. No rule matching is not a licence to guess."""
    verdicts = _verdicts(_frame())
    assert set(verdicts) == {RootCauseType.UNKNOWN}


def test_multivariate_inconsistency_is_not_claimed_without_the_channel() -> None:
    """Its evidence is `s_D`. Absent, the rule cannot fire and must not."""
    verdicts = _verdicts(_frame())
    assert RootCauseType.MULTIVARIATE_INCONSISTENCY not in verdicts


def test_it_classifies_every_row_it_is_given() -> None:
    frame = _frame()
    assert len(classify(frame, scales=SCALES)) == frame.height


def test_it_refuses_a_frame_missing_a_measured_variable() -> None:
    with pytest.raises(ValueError, match="temperature"):
        classify(_frame().drop("temperature"), scales=SCALES)


def test_it_refuses_a_scale_that_is_not_positive() -> None:
    with pytest.raises(ValueError, match="positive"):
        classify(_frame(), scales={**SCALES, "temperature": 0.0})


@pytest.mark.parametrize("sign", [1.0, -1.0])
def test_the_hour_a_spike_returns_is_not_a_calibration_offset(sign: float) -> None:
    """P6 phase-end review, finding 2 (ADR-0048).

    The return from a spike is itself a large step, and it does not reverse on the
    next sample -- the series is back to normal. The first implementation therefore
    called every recovery hour a CALIBRATION_OFFSET, so each spike alert would have
    been followed by a false offset alert. The spike tests above only ever looked at
    the spike's own row.
    """
    values = [20.0 + 0.05 * (index % 3) for index in range(ROWS)]
    values[30] = 20.0 + sign * 2 * SIGMA_R_MULTIPLE
    verdicts = _verdicts(_frame(values))
    assert verdicts[30] == (RootCauseType.SPIKE if sign > 0 else RootCauseType.DROP)
    assert verdicts[31] != RootCauseType.CALIBRATION_OFFSET
