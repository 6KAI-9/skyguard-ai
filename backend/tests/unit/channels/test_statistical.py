"""Tests for Channel A -- the statistical channel (ROADMAP §10.5).

§10.5 specifies three views of the same observation: the robust modified z-score
`M_i = 0.6745(x_i - x~)/MAD` on rolling windows, Tukey's IQR fence, and the
station's climatological percentile position.

Channel A is the **first consumer of the channel contract**, so these tests are
as much about the contract's shape as about the statistics. If `fit`/`score`
turns out to be the wrong protocol, it shows here, against one channel, while
changing it is still cheap.

Two things the tests deliberately pin, because both are easy to get wrong in a
way no assertion would otherwise notice:

* **Channel A composes, it does not reimplement.** The rolling median and MAD
  come from `features/rolling.py`, which implements the *exact* two-pass MAD;
  the climatology z-score comes from `features/context.py`, which builds its
  reference causally. A channel that recomputed either would drift from the
  library and quietly disagree with the leakage property test.
  `test_it_reads_the_columns_the_feature_library_actually_emits` is what stops
  the column names from rotting -- every other test here builds its frame by
  hand, so all of them would keep passing if the library renamed a column.
* **The fence is fitted on clean data, not on the data being scored.** The
  baseline ladder's IQR rung takes its quartiles from the frame it is scoring,
  so a contaminated frame widens its own fence and hides the contamination.
  Doing better than that is one of the reasons Channel A is expected to beat
  the rung it overlaps.

Expected values are hand-computed from named constants -- `MAD_TO_SIGMA`, a
fence multiplier of 1.5, quartiles of a 0..100 ramp that are exactly 25 and 75
-- rather than copied out of a run.
"""

from __future__ import annotations

import datetime as dt
import math

import polars as pl
import pytest

from app.engine.channels.base import saturate
from app.engine.channels.statistical import (
    FENCE_MULTIPLIER,
    ROBUST_WINDOWS_HOURS,
    StatisticalChannel,
)
from app.engine.features import build_features
from app.faultlab.residual_scale import MAD_TO_SIGMA
from app.schemas.common import EvidenceChannel

UTC = dt.UTC
START = dt.datetime(2024, 5, 1, tzinfo=UTC)
VARIABLES = ("temperature", "pressure", "humidity")


def _feature_frame(
    *,
    temperature: list[float | None],
    rollmedian: dict[int, list[float | None]] | None = None,
    rollmad: dict[int, list[float | None]] | None = None,
    climatology_z: list[float | None] | None = None,
) -> pl.DataFrame:
    """A frame carrying exactly the columns Channel A reads, and nothing else.

    Pressure and humidity are held flat and given a zero MAD, so they contribute
    nothing: a test that varies only temperature is then measuring only
    temperature, and the max-over-variables combination cannot smuggle in a
    contribution from somewhere else.
    """
    length = len(temperature)
    columns: dict[str, list[float | None] | list[str] | list[dt.datetime]] = {
        "station_id": ["AWS-001"] * length,
        "time": [START + dt.timedelta(hours=index) for index in range(length)],
        "temperature": temperature,
        "pressure": [1000.0] * length,
        "humidity": [50.0] * length,
    }
    for window in ROBUST_WINDOWS_HOURS:
        median = (rollmedian or {}).get(window, [0.0] * length)
        mad = (rollmad or {}).get(window, [1.0] * length)
        columns[f"temperature_rollmedian_{window}h"] = median
        columns[f"temperature_rollmad_{window}h"] = mad
        columns[f"pressure_rollmedian_{window}h"] = [1000.0] * length
        columns[f"pressure_rollmad_{window}h"] = [0.0] * length
        columns[f"humidity_rollmedian_{window}h"] = [50.0] * length
        columns[f"humidity_rollmad_{window}h"] = [0.0] * length
    columns["temperature_climatology_z"] = climatology_z or [0.0] * length
    columns["pressure_climatology_z"] = [0.0] * length
    columns["humidity_climatology_z"] = [0.0] * length
    return pl.DataFrame(columns)


def _ramp_clean() -> pl.DataFrame:
    """A 0..100 temperature ramp: quartiles are exactly 25 and 75, IQR exactly 50."""
    values = [float(index) for index in range(101)]
    return _feature_frame(
        temperature=values,
        rollmedian=dict.fromkeys(ROBUST_WINDOWS_HOURS, values),
        rollmad={window: [1.0] * 101 for window in ROBUST_WINDOWS_HOURS},
        climatology_z=[0.0] * 101,
    )


def _fitted() -> StatisticalChannel:
    channel = StatisticalChannel()
    channel.fit(_ramp_clean())
    return channel


# ---------------------------------------------------------------------------
# the contract, exercised by its first consumer
# ---------------------------------------------------------------------------


def test_it_identifies_itself_in_the_frozen_contracts_vocabulary() -> None:
    """`statistical` is the name the API contract froze on Day 2, not a new one."""
    assert StatisticalChannel().channel is EvidenceChannel.STATISTICAL


def test_scoring_before_fitting_raises() -> None:
    """An unfitted channel has no scale, and an unnormalised score is not a score.

    Silently scoring against a default would produce a number that looks like
    every other number in the fusion and means something different.
    """
    with pytest.raises(RuntimeError, match="not been fitted"):
        StatisticalChannel().score(_ramp_clean())


def test_fitting_on_a_frame_without_the_feature_columns_raises() -> None:
    """Channel A composes the feature library; it does not recompute it.

    A missing column means the caller passed raw observations rather than a
    feature frame. Raising names the column; silently skipping it would produce
    a channel that scores on two views instead of three and says nothing.
    """
    bare = pl.DataFrame({"station_id": ["AWS-001"], "temperature": [20.0]})
    with pytest.raises(ValueError, match="temperature_rollmedian"):
        StatisticalChannel().fit(bare)


def test_the_score_is_bounded_and_the_output_is_the_contract_type() -> None:
    output = _fitted().score(_ramp_clean())
    assert output.channel is EvidenceChannel.STATISTICAL
    scored = [value for value in output.score.to_list() if value is not None]
    assert scored, "the fixture should produce at least one scored row"
    assert all(0.0 <= value <= 1.0 for value in scored)


# ---------------------------------------------------------------------------
# what gets fitted, and from where
# ---------------------------------------------------------------------------


def test_the_fence_is_built_from_the_clean_quartiles() -> None:
    """Q1 = 25, Q3 = 75 on a 0..100 ramp, so the 1.5-IQR fence is [-50, 150].

    Fitted on clean data rather than on the frame being scored: a contaminated
    frame would otherwise widen its own fence and hide the contamination.
    """
    reference = _fitted().reference["temperature"]
    assert reference.fence_width == 50.0
    assert reference.fence_lower == 25.0 - FENCE_MULTIPLIER * 50.0
    assert reference.fence_upper == 75.0 + FENCE_MULTIPLIER * 50.0


def test_a_second_fit_replaces_the_first_rather_than_accumulating() -> None:
    """Refitting on another station must not blend two stations' references."""
    channel = _fitted()
    doubled = [float(index * 2) for index in range(101)]
    channel.fit(
        _feature_frame(
            temperature=doubled,
            rollmedian=dict.fromkeys(ROBUST_WINDOWS_HOURS, doubled),
            rollmad={window: [1.0] * 101 for window in ROBUST_WINDOWS_HOURS},
        )
    )
    assert channel.reference["temperature"].fence_width == 100.0


# ---------------------------------------------------------------------------
# the three evidence terms, hand-computed
# ---------------------------------------------------------------------------


def test_robust_z_evidence_is_the_modified_z_score() -> None:
    """`0.6745·(x - median)/MAD`, which is `(x - median)/(MAD·MAD_TO_SIGMA)`.

    Written the second way because `MAD_TO_SIGMA` is already defined and used by
    the residual-scale module; `0.6745` is its reciprocal to four figures, and
    keeping one constant means the two cannot drift apart.
    """
    frame = _feature_frame(
        temperature=[25.0],
        rollmedian={window: [20.0] for window in ROBUST_WINDOWS_HOURS},
        rollmad={window: [2.0] for window in ROBUST_WINDOWS_HOURS},
    )
    evidence = _fitted().score(frame).evidence["temperature_robust_z"]
    assert evidence.to_list() == [pytest.approx(5.0 / (2.0 * MAD_TO_SIGMA))]


def test_robust_z_takes_the_loudest_window() -> None:
    """§10.5 says "on rolling windows", plural. A fault visible at one timescale
    and not another is still a fault, so the windows combine by maximum."""
    short, long = ROBUST_WINDOWS_HOURS
    frame = _feature_frame(
        temperature=[30.0],
        rollmedian={short: [29.0], long: [20.0]},
        rollmad={short: [1.0], long: [1.0]},
    )
    evidence = _fitted().score(frame).evidence["temperature_robust_z"]
    assert evidence.to_list() == [pytest.approx(10.0 / MAD_TO_SIGMA)]


def test_a_zero_mad_window_scores_no_evidence_rather_than_infinity() -> None:
    """A dead-flat window carries no information about how unusual the next value is.

    The baseline ladder made the same call, and said why: an infinity here would
    swamp every combination it took part in.
    """
    frame = _feature_frame(
        temperature=[99.0],
        rollmedian={window: [20.0] for window in ROBUST_WINDOWS_HOURS},
        rollmad={window: [0.0] for window in ROBUST_WINDOWS_HOURS},
    )
    assert _fitted().score(frame).evidence["temperature_robust_z"].to_list() == [0.0]


def test_fence_excess_is_measured_in_iqrs() -> None:
    """The fence is [-50, 150] and the IQR is 50, so 200 sits one IQR outside."""
    frame = _feature_frame(temperature=[200.0])
    evidence = _fitted().score(frame).evidence["temperature_fence_excess"]
    assert evidence.to_list() == [pytest.approx(1.0)]


def test_a_value_inside_the_fence_has_no_fence_evidence() -> None:
    frame = _feature_frame(temperature=[60.0])
    assert _fitted().score(frame).evidence["temperature_fence_excess"].to_list() == [0.0]


def test_climatology_evidence_is_the_absolute_z_score() -> None:
    """Direction is not abnormality: four sigma below is as odd as four above."""
    frame = _feature_frame(temperature=[20.0, 20.0], climatology_z=[4.0, -4.0])
    evidence = _fitted().score(frame).evidence["temperature_climatology_z"]
    assert evidence.to_list() == [4.0, 4.0]


def test_a_row_with_no_climatology_yet_is_missing_that_evidence_only() -> None:
    """The climatology is null for the first rows of each cell (§10.3).

    That must not blank the whole observation: the other two views still have
    something to say, and scoring on the evidence that remains is the ladder's
    convention 3.
    """
    frame = _feature_frame(
        temperature=[200.0],
        climatology_z=[None],
    )
    output = _fitted().score(frame)
    assert output.evidence["temperature_climatology_z"].to_list() == [None]
    score = output.score.to_list()[0]
    assert score is not None and score > 0.0


# ---------------------------------------------------------------------------
# how the evidence becomes a score
# ---------------------------------------------------------------------------


def test_the_score_is_the_evidence_put_through_the_shared_normaliser() -> None:
    """Composition checked directly against `saturate` and the fitted scale.

    This is the join between the channel and the contract, so it is asserted
    rather than assumed: the score of a row whose only evidence is the fence
    excess must be exactly `saturate(excess, fence_scale)`.

    **The rolling median is pinned to the value being scored on purpose.** The
    first version of this test left the fixture's default median at 0.0, so a
    temperature of 200 carried a robust z of about 135 as well, that view won
    the maximum, and the assertion compared the score against the wrong term.
    The docstring claimed "a row whose only evidence is the fence excess" and
    the fixture did not make it one -- which is the same defect as ADR-0016 §3
    and ADR-0020's saturate test, and is caught the same way: by computing what
    the fixture actually produces instead of assuming it.
    """
    channel = _fitted()
    frame = _feature_frame(
        temperature=[200.0],
        rollmedian={window: [200.0] for window in ROBUST_WINDOWS_HOURS},
        rollmad={window: [1.0] for window in ROBUST_WINDOWS_HOURS},
        climatology_z=[0.0],
    )
    output = channel.score(frame)
    assert output.evidence["temperature_robust_z"].to_list() == [0.0], (
        "the fixture must leave the fence as the only speaking view"
    )
    expected = saturate(
        output.evidence["temperature_fence_excess"],
        scale=channel.reference["temperature"].fence_scale,
    )
    assert output.score.to_list() == expected.to_list()


def test_a_bigger_deviation_scores_higher() -> None:
    """Monotonicity end to end. Without it the severity bands of §14.3 are noise."""
    frame = _feature_frame(
        temperature=[160.0, 300.0, 1000.0],
        rollmedian={window: [0.0] * 3 for window in ROBUST_WINDOWS_HOURS},
        rollmad={window: [1.0] * 3 for window in ROBUST_WINDOWS_HOURS},
    )
    scores = _fitted().score(frame).score.to_list()
    assert scores == sorted(scores)
    assert len(set(scores)) == 3


def test_a_clean_row_scores_far_below_a_spike() -> None:
    frame = _feature_frame(
        temperature=[50.0, 5000.0],
        rollmedian={window: [50.0, 50.0] for window in ROBUST_WINDOWS_HOURS},
        rollmad={window: [1.0, 1.0] for window in ROBUST_WINDOWS_HOURS},
    )
    clean, spike = _fitted().score(frame).score.to_list()
    assert clean is not None and spike is not None
    assert clean < 0.5 < spike


def test_an_observation_with_nothing_readable_is_unscored() -> None:
    """`None` means "the channel said nothing", and must not be 0.0 -- that would
    credit Channel A with a correct rejection it never made."""
    frame = _feature_frame(
        temperature=[None],
        rollmedian={window: [None] for window in ROBUST_WINDOWS_HOURS},
        rollmad={window: [None] for window in ROBUST_WINDOWS_HOURS},
        climatology_z=[None],
    )
    frame = frame.with_columns(
        pl.lit(None, dtype=pl.Float64).alias("pressure"),
        pl.lit(None, dtype=pl.Float64).alias("humidity"),
        pl.lit(None, dtype=pl.Float64).alias("pressure_climatology_z"),
        pl.lit(None, dtype=pl.Float64).alias("humidity_climatology_z"),
    )
    for window in ROBUST_WINDOWS_HOURS:
        frame = frame.with_columns(
            pl.lit(None, dtype=pl.Float64).alias(f"pressure_rollmad_{window}h"),
            pl.lit(None, dtype=pl.Float64).alias(f"humidity_rollmad_{window}h"),
        )
    assert _fitted().score(frame).score.to_list() == [None]


# ---------------------------------------------------------------------------
# the column names, against the library that actually emits them
# ---------------------------------------------------------------------------


def test_it_reads_the_columns_the_feature_library_actually_emits() -> None:
    """Every other test here builds its frame by hand, so all of them would keep
    passing if `features/` renamed a column tomorrow. This one would not.

    It is the only test that runs the real `build_features`, and it exists to
    catch exactly that class of rot -- a channel reading `temperature_mad_24h`
    when the library emits `temperature_rollmad_24h` is invisible to a fixture
    that was written from the channel's own assumptions.
    """
    hours = 400
    times = [START + dt.timedelta(hours=index) for index in range(hours)]
    observations = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * hours,
            "time": times,
            # A daily cycle plus a slow drift, so the rolling statistics have
            # something to describe and the climatology cells fill up.
            "temperature": [
                20.0 + 5.0 * math.sin(2.0 * math.pi * index / 24.0) + index * 0.01
                for index in range(hours)
            ],
            "pressure": [
                1010.0 + 2.0 * math.cos(2.0 * math.pi * index / 24.0) for index in range(hours)
            ],
            "humidity": [
                60.0 - 10.0 * math.sin(2.0 * math.pi * index / 24.0) for index in range(hours)
            ],
        }
    )
    features = build_features(observations)

    channel = StatisticalChannel()
    channel.fit(features)
    output = channel.score(features)

    assert output.score.len() == hours
    scored = [value for value in output.score.to_list() if value is not None]
    assert scored, "a 400-hour record should leave the warm-up windows behind"
    assert all(0.0 <= value <= 1.0 for value in scored)
    for variable in VARIABLES:
        assert f"{variable}_robust_z" in output.evidence
        assert f"{variable}_fence_excess" in output.evidence
        assert f"{variable}_climatology_z" in output.evidence
