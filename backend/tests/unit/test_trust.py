"""Tests for §12.4's trust score (ADR-0047).

Nothing here can test that trust is *accurate*: no label says how much a consumer
should rely on an observation, so ADR-0047 decision 4 registers no benchmark and
claims no accuracy. What these tests fix instead is the shape an index of this kind
must have -- bounded, full on a clean row, zeroed by any conclusive evidence alone,
never zeroed by circumstantial evidence alone, never raised by more evidence, and
recovering as a station behaves. Every expected value is hand-computed from
ADR-0047's formula, not read off the module.
"""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from app.engine.qc_layer0 import QCVerdict
from app.engine.trust import WEIGHTS, ObservationTrust, observation_trust, station_trust
from app.schemas.common import QCFlag, Variable

GOOD = QCVerdict(temperature=QCFlag.GOOD, pressure=QCFlag.GOOD, humidity=QCFlag.GOOD)
HEALTHY = {Variable.TEMPERATURE: 100.0, Variable.PRESSURE: 100.0, Variable.HUMIDITY: 100.0}


def _trust(
    probability: float | None = 0.0,
    flags: QCVerdict = GOOD,
    health: dict[Variable, float] | None = None,
) -> ObservationTrust:
    return observation_trust(
        calibrated_probability=probability,
        flags=flags,
        health=HEALTHY if health is None else health,
    )


# ---------------------------------------------------------------------------
# Observation trust: the fixed points (ADR-0047 decisions 1 and 2)
# ---------------------------------------------------------------------------


def test_a_clean_complete_healthy_normal_row_scores_the_full_scale() -> None:
    assert _trust().trust == 100


def test_the_anomaly_term_prices_the_calibrated_probability_in_points() -> None:
    # 100 - 100 * 0.5
    assert _trust(0.5).trust == 50


def test_float_noise_in_the_penalty_does_not_cost_a_whole_point() -> None:
    """100 * 0.55 evaluates to 55.000...01, so 100 minus it is 44.999..., which a
    bare floor turns into 44.

    Decision 1's floor exists so that rounding can never *overstate* trust, not so
    that binary floating point can understate it by one. (The first draft used 0.3,
    which is exact in this arithmetic and so tested nothing -- caught by mutating
    the tolerance away and watching this test still pass.)
    """
    assert _trust(0.55).trust == 45


def test_a_certain_fault_alone_zeroes_trust() -> None:
    assert _trust(1.0).trust == 0


def test_an_unscored_row_takes_the_full_anomaly_penalty() -> None:
    """Refusal by default: a row the detector could not vouch for is not vouched for."""
    result = _trust(None)
    assert result.trust == 0
    assert result.terms["anomaly"] == 1.0


def test_one_missing_variable_costs_a_third() -> None:
    flags = QCVerdict(temperature=QCFlag.GOOD, pressure=QCFlag.MISSING, humidity=QCFlag.GOOD)
    # 100 - 100/3 = 66.67
    assert _trust(flags=flags).trust == 66


def test_every_variable_missing_alone_zeroes_trust() -> None:
    flags = QCVerdict(temperature=QCFlag.MISSING, pressure=QCFlag.MISSING, humidity=QCFlag.MISSING)
    assert _trust(flags=flags).trust == 0


def test_an_erroneous_variable_costs_a_full_third() -> None:
    flags = QCVerdict(temperature=QCFlag.GOOD, pressure=QCFlag.GOOD, humidity=QCFlag.ERRONEOUS)
    assert _trust(flags=flags).trust == 66


def test_every_variable_erroneous_alone_zeroes_trust() -> None:
    flags = QCVerdict(
        temperature=QCFlag.ERRONEOUS, pressure=QCFlag.ERRONEOUS, humidity=QCFlag.ERRONEOUS
    )
    assert _trust(flags=flags).trust == 0


@pytest.mark.parametrize("flag", [QCFlag.INCONSISTENT, QCFlag.DOUBTFUL])
def test_weaker_qc_flags_count_half(flag: QCFlag) -> None:
    flags = QCVerdict(temperature=QCFlag.GOOD, pressure=flag, humidity=QCFlag.GOOD)
    # 100 - 100 * (0.5 / 3) = 83.33
    assert _trust(flags=flags).trust == 83


def test_missing_is_priced_once_not_also_as_an_inconsistency() -> None:
    flags = QCVerdict(temperature=QCFlag.MISSING, pressure=QCFlag.GOOD, humidity=QCFlag.GOOD)
    assert _trust(flags=flags).terms["inconsistency"] == 0.0


def test_the_weakest_sensor_sets_the_degradation_term() -> None:
    health = {Variable.TEMPERATURE: 100.0, Variable.PRESSURE: 90.0, Variable.HUMIDITY: 60.0}
    # 100 - 25 * (1 - 0.6) = 90
    assert _trust(health=health).trust == 90


def test_degradation_alone_cannot_zero_trust() -> None:
    """Circumstantial evidence: a dead-health sensor may still read correctly now."""
    dead = dict.fromkeys(HEALTHY, 0.0)
    assert _trust(health=dead).trust == 100 - int(WEIGHTS["degradation"])


def test_terms_compound_rather_than_taking_a_minimum() -> None:
    flags = QCVerdict(temperature=QCFlag.GOOD, pressure=QCFlag.MISSING, humidity=QCFlag.GOOD)
    health = {Variable.TEMPERATURE: 80.0, Variable.PRESSURE: 100.0, Variable.HUMIDITY: 100.0}
    # 100 - 20 - 33.33 - 5 = 41.67
    assert _trust(0.2, flags, health).trust == 41


def test_the_penalties_account_for_every_point_lost() -> None:
    flags = QCVerdict(temperature=QCFlag.GOOD, pressure=QCFlag.MISSING, humidity=QCFlag.GOOD)
    result = _trust(0.2, flags)
    assert set(result.terms) == set(WEIGHTS) == set(result.penalties)
    for name, weight in WEIGHTS.items():
        assert result.penalties[name] == pytest.approx(weight * result.terms[name])
    assert result.trust == int(100 - sum(result.penalties.values()) + 1e-9)


# ---------------------------------------------------------------------------
# Observation trust: refusals
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("probability", [-0.01, 1.01, float("nan")])
def test_a_probability_outside_the_unit_interval_is_refused(probability: float) -> None:
    with pytest.raises(ValueError, match="calibrated_probability"):
        _trust(probability)


@pytest.mark.parametrize("value", [-1.0, 100.5, float("nan")])
def test_a_health_outside_its_scale_is_refused(value: float) -> None:
    with pytest.raises(ValueError, match="health"):
        _trust(health={**HEALTHY, Variable.HUMIDITY: value})


def test_health_for_every_measured_variable_is_required() -> None:
    with pytest.raises(ValueError, match="health"):
        _trust(health={Variable.TEMPERATURE: 100.0, Variable.PRESSURE: 100.0})


# ---------------------------------------------------------------------------
# Observation trust: properties (ADR-0047 decision 4)
# ---------------------------------------------------------------------------

_FLAG = st.sampled_from(list(QCFlag))
_PROBABILITY = st.one_of(st.none(), st.floats(0.0, 1.0))
_HEALTH = st.floats(0.0, 100.0)


def _verdict(flags: tuple[QCFlag, QCFlag, QCFlag]) -> QCVerdict:
    return QCVerdict(temperature=flags[0], pressure=flags[1], humidity=flags[2])


def _health(values: tuple[float, float, float]) -> dict[Variable, float]:
    return dict(zip(HEALTHY, values, strict=True))


@given(_PROBABILITY, st.tuples(_FLAG, _FLAG, _FLAG), st.tuples(_HEALTH, _HEALTH, _HEALTH))
def test_trust_stays_on_the_contract_scale(
    probability: float | None,
    flags: tuple[QCFlag, QCFlag, QCFlag],
    health: tuple[float, float, float],
) -> None:
    result = _trust(probability, _verdict(flags), _health(health))
    assert isinstance(result.trust, int)
    assert 0 <= result.trust <= 100


@given(st.floats(0.0, 1.0), st.floats(0.0, 1.0), st.tuples(_HEALTH, _HEALTH, _HEALTH))
def test_a_higher_fault_probability_never_raises_trust(
    first: float, second: float, health: tuple[float, float, float]
) -> None:
    low, high = sorted((first, second))
    assert _trust(high, health=_health(health)).trust <= _trust(low, health=_health(health)).trust


@given(st.floats(0.0, 1.0), _HEALTH, _HEALTH)
def test_a_less_healthy_sensor_never_raises_trust(
    probability: float, first: float, second: float
) -> None:
    worse, better = sorted((first, second))
    at = {**HEALTHY, Variable.PRESSURE: worse}
    above = {**HEALTHY, Variable.PRESSURE: better}
    assert _trust(probability, health=at).trust <= _trust(probability, health=above).trust


@given(st.floats(0.0, 1.0), _FLAG)
def test_any_qc_flag_never_raises_trust_above_good(probability: float, flag: QCFlag) -> None:
    flagged = QCVerdict(temperature=flag, pressure=QCFlag.GOOD, humidity=QCFlag.GOOD)
    assert _trust(probability, flagged).trust <= _trust(probability).trust


# ---------------------------------------------------------------------------
# Station trust (ADR-0047 decision 3)
# ---------------------------------------------------------------------------


def test_a_station_of_trusted_rows_and_healthy_sensors_scores_the_full_scale() -> None:
    assert station_trust(recent=[100] * 48, health=HEALTHY) == 100


def test_station_trust_is_half_recent_trust_and_half_mean_health() -> None:
    health = {Variable.TEMPERATURE: 100.0, Variable.PRESSURE: 100.0, Variable.HUMIDITY: 40.0}
    # 0.5 * 100 + 0.5 * mean(100, 100, 40) = 50 + 40
    assert station_trust(recent=[100] * 10, health=health) == 90


def test_a_station_with_no_recent_observations_has_earned_no_recent_trust() -> None:
    assert station_trust(recent=[], health=HEALTHY) == 50


def test_station_trust_recovers_as_clean_observations_accumulate() -> None:
    history: list[float] = [0.0] * 48
    scores = []
    for _ in range(240):
        history.append(100.0)
        scores.append(station_trust(recent=history, health=HEALTHY))
    assert scores == sorted(scores)
    assert scores[0] < 60
    assert scores[-1] >= 99


def test_recent_trust_outside_the_scale_is_refused() -> None:
    with pytest.raises(ValueError, match="recent"):
        station_trust(recent=[100, 101], health=HEALTHY)


@given(st.lists(st.floats(0.0, 100.0), max_size=200), st.tuples(_HEALTH, _HEALTH, _HEALTH))
def test_station_trust_stays_on_the_contract_scale(
    recent: list[float], health: tuple[float, float, float]
) -> None:
    result = station_trust(recent=recent, health=_health(health))
    assert isinstance(result, int)
    assert 0 <= result <= 100
