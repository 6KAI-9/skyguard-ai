"""Property-based tests for the synthetic generator (ROADMAP §6.4, last paragraph).

Verbatim: *"for any seed and any duration, the generated series must satisfy
`Td <= T` at every timestep, `0 < RH <= 100`, and `|dP/dt| < 10 hPa/h`."*

"Any duration" is bounded to a practical range for the same reason the physics
property tests bound their domain to what QC layer 0 admits (§10.1): a
`days` strategy that let `hypothesis` draw, say, 50 000 would make each example
generate 1.2 million hourly rows, and the point of the property is to hunt
adversarial *values*, not to stress-test runtime. `MAX_DAYS_UNDER_TEST` covers
more than a year, which exercises the annual-cycle wraparound the temperature
and pressure formulas depend on (day-of-year modulo 365.25) at least once.
"""

from __future__ import annotations

import itertools

from hypothesis import given, settings
from hypothesis import strategies as st

from app.engine.physics import dew_point
from app.engine.simulator.generator import generate_series

#: More than a year, so the annual-cycle wraparound in the temperature and
#: pressure formulas is exercised at least once per property run.
MAX_DAYS_UNDER_TEST = 400

SEED = st.integers(min_value=0, max_value=2**31 - 1)
DAYS = st.integers(min_value=1, max_value=MAX_DAYS_UNDER_TEST)


@given(seed=SEED, days=DAYS)
@settings(max_examples=25, deadline=None)
def test_dew_point_never_exceeds_temperature_at_any_timestep(seed: int, days: int) -> None:
    """The generator must produce (T, RH) pairs `physics.dew_point` accepts and
    that never violate `Td <= T` — the same invariant `physics.py`'s own
    property suite holds, now checked against what the generator actually
    emits rather than against arbitrary inputs.
    """
    df = generate_series("AWS-001", days=days, seed=seed)
    for t, rh in zip(df["temperature"].to_list(), df["humidity"].to_list(), strict=True):
        assert dew_point(t, rh) <= t


@given(seed=SEED, days=DAYS)
@settings(max_examples=25, deadline=None)
def test_humidity_stays_in_the_admissible_range_at_every_timestep(seed: int, days: int) -> None:
    """`0 < RH <= 100`, §10.1's own bound. Humidity is derived as
    `100 * e / e_s(T)`; nothing in that derivation guarantees the result stays
    admissible unless the generator's own clamping does the work.
    """
    df = generate_series("AWS-001", days=days, seed=seed)
    for rh in df["humidity"].to_list():
        assert 0.0 < rh <= 100.0


@given(seed=SEED, days=DAYS)
@settings(max_examples=25, deadline=None)
def test_pressure_rate_of_change_never_reaches_ten_hpa_per_hour(seed: int, days: int) -> None:
    """`|dP/dt| < 10 hPa/h`, checked as the per-hour delta since the series is
    hourly. This must hold structurally — a random-walk step that is merely
    *usually* small is exactly what `hypothesis` is built to find the one
    seed that breaks.
    """
    pressures = df_pressure(seed=seed, days=days)
    for earlier, later in itertools.pairwise(pressures):
        assert abs(later - earlier) < 10.0


def df_pressure(*, seed: int, days: int) -> list[float]:
    df = generate_series("AWS-001", days=days, seed=seed)
    values = df["pressure"].to_list()
    assert isinstance(values, list)
    return values
