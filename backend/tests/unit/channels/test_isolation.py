"""Tests for Channel B -- Isolation Forest (ROADMAP §10.5).

§10.5 asks for three things, and one of them turns out to be inert. These tests
pin all three, including the inert one, because "we did what the spec said and
here is why it cannot matter" is a stronger position than quietly not doing it:

1. **Fitted on the clean-training feature matrix**, not on the frame it scores.
   This is the difference between Channel B and the baseline ladder's Isolation
   Forest rung, which fits on the very frame it is scoring and so widens its own
   notion of normal to accommodate the contamination it is meant to find.
2. **`contamination` set from the measured clean-data outlier rate**, never left
   at `'auto'`.
3. **`score_samples` converted to `[0, 1]` by rank against the training-score
   distribution**, because raw Isolation Forest scores are not comparable across
   fits.

Requirements 2 and 3 do not interact, and `test_contamination_cannot_change_the_score`
proves it rather than asserting it: sklearn uses `contamination` only to place
`offset_`, which enters `decision_function` as a constant subtraction, and
ranking is invariant under any monotone transformation. So `s_B` is provably
independent of `contamination`. It is still measured and still recorded, because
that is what makes `predict` and `decision_function` meaningful for anything
downstream that uses them -- but it cannot move this channel's output, and a
reader who assumes it can would mis-tune the whole channel.

**The hazard this file guards hardest against.** `feature_columns` returns
whatever columns the frame happens to carry. Hand a raw observation frame to
Channel B and it would fit an Isolation Forest on temperature, pressure and
humidity alone -- which is *exactly* the baseline rung it is supposed to
outperform -- and it would do so silently, scoring plausibly the whole time.
`test_fitting_on_raw_observations_raises` is the guard.
"""

from __future__ import annotations

import datetime as dt

import numpy as np
import polars as pl
import pytest

from app.engine.channels.isolation import ISOLATION_TREES, IsolationChannel
from app.engine.features import build_features
from app.schemas.common import EvidenceChannel

UTC = dt.UTC
START = dt.datetime(2024, 5, 1, tzinfo=UTC)

#: The columns `add_derived` produces. A frame without them is not a feature
#: frame, and Channel B must refuse it rather than silently degrade.
DERIVED = (
    "saturation_vapour_pressure",
    "vapour_pressure",
    "dew_point",
    "dew_point_depression",
)


def _frame(
    *,
    temperature: list[float | None],
    pressure: list[float | None] | None = None,
    humidity: list[float | None] | None = None,
) -> pl.DataFrame:
    """A minimal but *valid* feature frame: the measured three plus the derived four.

    Deliberately not the full 187-column library matrix. The channel is generic
    over whatever `feature_columns` reports, so a small frame exercises exactly
    the same code path while keeping each test readable and fast; one test at the
    bottom runs the real library to pin that genericity against reality.
    """
    rows = len(temperature)
    pressures = pressure if pressure is not None else [1000.0] * rows
    humidities = humidity if humidity is not None else [55.0] * rows

    frame: dict[str, object] = {
        "station_id": ["AWS-001"] * rows,
        "time": [START + dt.timedelta(hours=index) for index in range(rows)],
        "temperature": temperature,
        "pressure": pressures,
        "humidity": humidities,
        # Derived columns as plain functions of the measured ones -- their exact
        # values do not matter here, only that they are present and vary.
        "saturation_vapour_pressure": [
            None if t is None else 6.112 * (1.0 + t / 100.0) for t in temperature
        ],
        "vapour_pressure": [
            None if t is None or h is None else 6.112 * (1.0 + t / 100.0) * (h / 100.0)
            for t, h in zip(temperature, humidities, strict=True)
        ],
        "dew_point": [None if t is None else t - 5.0 for t in temperature],
        "dew_point_depression": [None if t is None else 5.0 for t in temperature],
    }

    overrides = dict.fromkeys(("temperature", "pressure", "humidity", *DERIVED), pl.Float64)
    return pl.DataFrame(frame, schema_overrides=overrides)


def _clean(rows: int = 600) -> pl.DataFrame:
    """A clean record with structure an Isolation Forest can learn.

    Seeded, because PROP-05 requires a fixed input to give byte-identical output.
    """
    rng = np.random.default_rng(20260911)
    temperature = 22.0 + 4.0 * np.sin(np.arange(rows) * 2.0 * np.pi / 24.0)
    temperature = temperature + rng.normal(0.0, 0.3, rows)
    pressure = 1000.0 + rng.normal(0.0, 1.5, rows)
    humidity = 55.0 + rng.normal(0.0, 4.0, rows)
    return _frame(
        temperature=list(temperature),
        pressure=list(pressure),
        humidity=list(humidity),
    )


def _fitted() -> IsolationChannel:
    channel = IsolationChannel()
    channel.fit(_clean())
    return channel


# ---------------------------------------------------------------------------
# the contract
# ---------------------------------------------------------------------------


def test_it_identifies_itself_in_the_frozen_contracts_vocabulary() -> None:
    assert IsolationChannel().channel is EvidenceChannel.ISOLATION


def test_scoring_before_fitting_raises() -> None:
    with pytest.raises(RuntimeError, match="has not been fitted"):
        IsolationChannel().score(_frame(temperature=[20.0]))


def test_fitting_on_raw_observations_raises() -> None:
    """The silent-degradation guard, and the most important test in this file.

    `feature_columns` returns whatever the frame carries. A raw observation frame
    would therefore fit a forest on temperature, pressure and humidity alone --
    which is precisely the baseline ladder's Isolation Forest rung, the thing
    Channel B exists to improve on -- and would score plausibly while doing it.
    Nothing downstream could tell.
    """
    raw = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * 3,
            "time": [START + dt.timedelta(hours=index) for index in range(3)],
            "temperature": [20.0, 21.0, 22.0],
            "pressure": [1000.0, 1001.0, 1002.0],
            "humidity": [55.0, 56.0, 57.0],
        }
    )

    with pytest.raises(ValueError, match="build_features"):
        IsolationChannel().fit(raw)


def test_the_score_is_bounded_and_the_output_is_the_contract_type() -> None:
    channel = _fitted()

    output = channel.score(_frame(temperature=[22.0, 400.0, None]))

    assert output.channel is EvidenceChannel.ISOLATION
    scored = output.score.drop_nulls()
    assert scored.min() >= 0.0
    assert scored.max() <= 1.0


# ---------------------------------------------------------------------------
# what makes B different from the ladder's rung
# ---------------------------------------------------------------------------


def test_it_is_fitted_on_clean_data_and_not_on_the_frame_it_scores() -> None:
    """The structural difference from the baseline rung.

    The rung takes its notion of normal from the frame in front of it, so a frame
    that is mostly anomalous defines the anomaly as normal and the rung goes
    quiet. Channel B's forest was fitted elsewhere, so a frame of nothing but
    extremes still scores as extreme.
    """
    channel = _fitted()

    output = channel.score(_frame(temperature=[400.0] * 20))

    assert output.score.drop_nulls().min() > 0.9


def test_an_extreme_observation_ranks_above_an_ordinary_one() -> None:
    channel = _fitted()

    output = channel.score(_frame(temperature=[22.0, 400.0]))

    assert output.score[1] > output.score[0]


def test_the_score_saturates_because_an_isolation_forests_own_score_does() -> None:
    """§10.5's rank normalisation, and the ceiling it inherits.

    A rank is comparable across fits by construction, which raw Isolation Forest
    scores are not -- the problem the ladder's rung already had to work around.

    But an Isolation Forest's anomaly score is **bounded above**: a point that
    can be isolated in a single split has the shortest path there is, and no
    larger value scores higher. Some clean training rows already sit at that
    ceiling, so `s_B` **cannot reach 1.0 by extremity alone**.

    That is worth pinning rather than treating as a rounding detail. It means
    Channel B can never dominate the fusion the way Channel D's hard
    supersaturation term deliberately does, and it means a "more extreme" input
    is not a way to raise `s_B` -- a real property of the estimator, not a defect.
    An earlier version of this test asserted the extreme row scored exactly 1.0,
    which is a property Isolation Forests do not have.
    """
    channel = _fitted()

    far = channel.score(_frame(temperature=[1.0e6])).score[0]
    much_further = channel.score(_frame(temperature=[1.0e12])).score[0]

    assert far is not None
    assert far >= 0.99
    # A million times further away is not more anomalous. That is the ceiling.
    assert much_further == far


def test_an_incomplete_observation_is_unscored() -> None:
    """A forest cannot place a row with a hole in it, and must not pretend to.

    `None`, never `0.0` -- ADR-0016 §3's rule. Scoring a partly-missing row as
    clean would credit the channel with a correct rejection it never made.
    """
    channel = _fitted()

    output = channel.score(_frame(temperature=[None]))

    assert output.score[0] is None


# ---------------------------------------------------------------------------
# contamination: measured, recorded, and provably inert
# ---------------------------------------------------------------------------


def test_contamination_is_measured_rather_than_left_at_auto() -> None:
    """§10.5 is explicit: not `'auto'`.

    The measurement is Tukey's fence on the clean record -- the classical,
    published definition of an outlier, and one that owes nothing to the
    Isolation Forest whose contamination it is setting. Measuring the rate with
    the estimator being configured would be circular.
    """
    channel = _fitted()

    rate = channel.reference.contamination
    assert rate != "auto"
    assert isinstance(rate, float)
    # sklearn's admissible interval.
    assert 0.0 < rate <= 0.5


def test_contamination_cannot_change_the_score() -> None:
    """Proved, not assumed -- and the reason is worth knowing before tuning it.

    sklearn uses `contamination` for exactly one thing: placing `offset_`, which
    shifts `decision_function` by a constant. `score_samples` does not consult it
    at all, and even if it did, **ranking is invariant under any monotone
    transformation**, so a constant shift cancels. `s_B` is therefore provably
    independent of `contamination`.

    This test exists because the opposite belief is the natural one, and someone
    trying to make Channel B more or less sensitive would otherwise turn this
    dial for a while and conclude the channel was broken.
    """
    clean = _clean()
    probe = _frame(temperature=[22.0, 30.0, 400.0])

    timid = IsolationChannel(random_state=7)
    timid.fit(clean, contamination_override=0.001)
    eager = IsolationChannel(random_state=7)
    eager.fit(clean, contamination_override=0.4)

    assert timid.reference.contamination != eager.reference.contamination
    assert timid.score(probe).score.to_list() == eager.score(probe).score.to_list()


# ---------------------------------------------------------------------------
# the fitted matrix, and the edges
# ---------------------------------------------------------------------------


def test_scoring_a_frame_missing_a_fitted_column_raises() -> None:
    """A forest fitted on `n` columns cannot score `n - 1` of them.

    sklearn would raise its own error here, from deep inside the estimator and
    naming nothing useful. Raising at the boundary names the column instead.
    """
    channel = _fitted()
    without = _clean().drop("dew_point_depression")

    with pytest.raises(ValueError, match="dew_point_depression"):
        channel.score(without)


def test_the_fitted_column_order_is_used_rather_than_the_frames() -> None:
    """Column *order* must come from the fit, not from whatever arrives.

    A frame carrying the same columns in a different order is the same data. If
    the channel read positionally it would silently score humidity against the
    forest's temperature dimension and return confident nonsense.
    """
    channel = _fitted()
    probe = _frame(temperature=[22.0, 400.0])
    shuffled = probe.select(sorted(probe.columns))

    assert channel.score(shuffled).score.to_list() == channel.score(probe).score.to_list()


def test_the_same_frame_scores_identically_twice() -> None:
    """PROP-05: a fitted channel is deterministic, the forest's seed included."""
    clean = _clean()
    probe = _frame(temperature=[22.0, 400.0])

    first = IsolationChannel()
    first.fit(clean)
    second = IsolationChannel()
    second.fit(clean)

    assert first.score(probe).score.to_list() == second.score(probe).score.to_list()


def test_a_second_fit_replaces_the_first_rather_than_accumulating() -> None:
    """Refitting is how one channel object moves between stations."""
    channel = _fitted()
    first_columns = list(channel.reference.columns)

    channel.fit(_clean().with_columns(pl.lit(1.0).alias("extra_feature")))

    assert list(channel.reference.columns) != first_columns
    assert "extra_feature" in channel.reference.columns


def test_the_forest_is_the_size_the_module_declares() -> None:
    channel = _fitted()

    assert channel.reference.forest.n_estimators == ISOLATION_TREES


def test_it_reads_the_columns_the_feature_library_actually_emits() -> None:
    """The one test standing between this file and the real feature matrix.

    Every other test here builds a seven-column frame by hand. This one fits on
    what `build_features` really produces, which is where the null structure
    lives: the climatology columns warm up slowly, so a real frame has rows the
    forest cannot place. Those must come back unscored rather than crash, and
    enough of them must be scorable for the channel to be worth having.

    **The frame carries aperiodic noise, and must.** An exactly-periodic series
    gives every hour-of-day/month climatology cell zero variance, so
    `{variable}_climatology_z` is null on *every* row, no row is complete across
    the matrix, and `fit` correctly refuses a frame with nothing to fit. This is
    the third time an exactly-periodic fixture has produced a degenerate
    statistic in this project -- ADR-0017 §4 recorded the first two -- and the
    trap is the same each time: perfectly regular synthetic data annihilates any
    estimator that measures variation within a repeating cell.
    """
    rows = 4000
    rng = np.random.default_rng(20260911)
    hours = np.arange(rows)
    observations = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": [START + dt.timedelta(hours=int(index)) for index in hours],
            "temperature": list(
                20.0 + 5.0 * np.sin(hours * 2.0 * np.pi / 24.0) + rng.normal(0.0, 1.0, rows)
            ),
            "pressure": list(1000.0 + rng.normal(0.0, 2.0, rows)),
            "humidity": list(55.0 + rng.normal(0.0, 5.0, rows)),
        }
    )
    built = build_features(observations)

    channel = IsolationChannel()
    channel.fit(built)
    output = channel.score(built)

    assert output.score.len() == rows
    # The warm-up rows are unscored, and the channel says so rather than crashing.
    assert output.score.null_count() > 0
