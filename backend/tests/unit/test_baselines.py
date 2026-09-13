"""Tests for the §14.3 baseline ladder.

These five detectors are what the hybrid has to beat, so they have to be
implemented *well*. A strawman baseline is worse than no baseline: it produces a
results table where the hybrid wins by a mile, which is exactly the table a
judge who knows the field will distrust, and rightly.

Every expected value below is hand-computed from a fixture small enough to check
by eye, except Isolation Forest, which is stochastic and is therefore pinned by
behaviour — an obvious outlier must rank above ordinary points — rather than by
a number copied out of a run.

Two conventions, both of which the ladder depends on:

* a detector returns **one score per observation**, not per variable, because
  FaultLab labels mark observations and §14.3's table has one row per model. The
  observation score is the maximum over the three variables: an observation is
  as anomalous as its most anomalous channel;
* higher means more anomalous, and `None` means "not scored" — inside a warm-up
  window there is no answer, and `average_precision` excludes such rows rather
  than ranking them last (ADR-0016 §3).
"""

from __future__ import annotations

import datetime as dt
import math
import random

import polars as pl
import pytest

from app.eval.baselines import (
    BASELINE_LADDER,
    fixed_threshold,
    iqr_fence,
    isolation_forest,
    rolling_mad,
    select_threshold,
    temporal_residual,
    zscore,
)

START = dt.datetime(2024, 4, 1, tzinfo=dt.UTC)


def _frame(
    temperature: list[float | None],
    *,
    pressure: list[float | None] | None = None,
    humidity: list[float | None] | None = None,
) -> pl.DataFrame:
    """A frame whose pressure and humidity are dead flat unless given.

    Flat channels score zero, so a test that varies only temperature is
    measuring only temperature — the max-over-variables aggregation cannot
    smuggle in a contribution from somewhere else.
    """
    rows = len(temperature)
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * rows,
            "time": [START + dt.timedelta(hours=index) for index in range(rows)],
            "temperature": temperature,
            "pressure": pressure if pressure is not None else [1010.0] * rows,
            "humidity": humidity if humidity is not None else [60.0] * rows,
        },
        schema_overrides={
            "temperature": pl.Float64,
            "pressure": pl.Float64,
            "humidity": pl.Float64,
        },
    )


class TestFixedThreshold:
    def test_a_value_inside_the_plausible_range_scores_zero(self) -> None:
        """The dumbest rung on the ladder, and a real operational practice: an
        absolute plausible-range check, the same one Layer-0 QC applies.
        """
        scores = fixed_threshold(_frame([25.0, 30.0, 15.0]))

        assert scores.to_list() == [0.0, 0.0, 0.0]

    def test_a_value_outside_the_range_scores_by_how_far_outside_it_is(self) -> None:
        """Graded rather than boolean, so the rung has a PR curve at all. A
        detector that can only say yes or no has one operating point, and
        comparing it against four that have curves would be unfair to it.
        """
        scores = fixed_threshold(_frame([25.0, 200.0]))

        assert scores[0] == pytest.approx(0.0)
        assert scores[1] > 0.0

    def test_the_observation_score_is_the_worst_of_its_variables(self) -> None:
        """Temperature fine, humidity impossible: the observation is flagged on
        humidity's evidence. Averaging would let two good channels hide a dead
        one, which is the failure §10.4 builds a multivariate detector to avoid.
        """
        scores = fixed_threshold(_frame([25.0, 25.0], humidity=[60.0, 250.0]))

        assert scores[0] == pytest.approx(0.0)
        assert scores[1] > 0.0

    def test_a_partly_null_observation_is_scored_on_the_channels_that_remain(self) -> None:
        """Being fair to the baseline matters as much as implementing it.

        A missing temperature does not stop pressure and humidity being read,
        and refusing to score the row would hand the hybrid an advantage the
        rung never actually conceded. The honest consequence — that a MISSING
        fault is invisible to a purely numeric detector, because the numbers it
        can still see are all fine — is a finding to report, not something to
        manufacture by scoring the row `None`.
        """
        scores = fixed_threshold(_frame([25.0, None, 25.0]))

        assert scores[1] == pytest.approx(0.0)

    def test_an_observation_with_nothing_readable_is_not_scored(self) -> None:
        """A COMMUNICATION outage removes every variable at once. There is no
        evidence to score, and `None` says so — `0.0` would claim the detector
        looked and found nothing wrong.
        """
        frame = _frame([25.0, None], pressure=[1010.0, None], humidity=[60.0, None])

        scores = fixed_threshold(frame)

        assert scores[1] is None


class TestZScore:
    def test_the_score_is_the_absolute_z_of_the_series(self) -> None:
        """`[10, 12, 14]`: mean 12, population sd `sqrt(8/3)`. The last point
        sits 2 above the mean, so `|z| = 2 / sqrt(8/3)`. Hand-computed.
        """
        scores = zscore(_frame([10.0, 12.0, 14.0]))

        assert scores[2] == pytest.approx(2.0 / math.sqrt(8.0 / 3.0))
        assert scores[1] == pytest.approx(0.0)

    def test_a_flat_channel_contributes_nothing_rather_than_dividing_by_zero(self) -> None:
        """Pressure and humidity are constant in this fixture. A zero standard
        deviation must yield zero, not an infinity that swamps the max.
        """
        scores = zscore(_frame([10.0, 12.0, 14.0]))

        assert all(value is not None and math.isfinite(value) for value in scores.to_list())


class TestIqrFence:
    def test_a_value_inside_the_fence_scores_zero(self) -> None:
        """`[1..9]` has Q1 = 3, Q3 = 7, IQR = 4, so the fence is
        `[3 - 6, 7 + 6] = [-3, 13]`. Every member is inside it.
        """
        scores = iqr_fence(_frame([float(value) for value in range(1, 10)]))

        assert scores.to_list() == [0.0] * 9

    def test_a_value_outside_the_fence_scores_its_excess_in_iqrs(self) -> None:
        """Same fence, upper edge 13. A value of 17 sits above it, so it must
        score above zero while every ordinary member still scores zero.
        """
        values = [float(value) for value in range(1, 10)] + [17.0]
        scores = iqr_fence(_frame(values))

        assert scores[9] > 0.0
        assert scores.to_list()[:9] == [0.0] * 9

    def test_a_degenerate_channel_scores_zero_rather_than_flagging_everything(self) -> None:
        """A constant channel has IQR zero, so every point is exactly on the
        fence. Dividing by it would make every observation infinitely anomalous
        and the rung would report a false alarm on every row.
        """
        scores = iqr_fence(_frame([5.0] * 8))

        assert scores.to_list() == [0.0] * 8


class TestRollingMad:
    def test_the_warm_up_window_is_not_scored(self) -> None:
        """The rolling statistics are null until their window has elapsed, and
        a detector with no statistic has said nothing. Scoring those rows zero
        would credit it with correct rejections it never made.
        """
        scores = rolling_mad(_frame([20.0] * 40), window_hours=24)

        assert scores[0] is None
        assert scores[22] is None, "the window has not fully elapsed yet"
        assert scores[23] is not None, "24 hours of record is a 24-hour window"

    def test_a_spike_against_a_steady_window_scores_high(self) -> None:
        values = [20.0 + 0.1 * (index % 3) for index in range(60)]
        values[50] = 60.0

        scores = rolling_mad(_frame(values), window_hours=24)

        assert scores[50] is not None
        assert scores[50] > 5.0

    def test_a_steady_series_scores_low_throughout(self) -> None:
        """The false-alarm side of the same rung. A detector that fires on
        ordinary variation is useless however good its recall looks.
        """
        values = [20.0 + 0.1 * (index % 3) for index in range(60)]

        scores = rolling_mad(_frame(values), window_hours=24)

        scored = [value for value in scores.to_list()[23:] if value is not None]
        assert scored, "past the warm-up window there must be scores"
        assert max(scored) < 5.0


class TestIsolationForest:
    def test_an_obvious_outlier_outranks_ordinary_observations(self) -> None:
        """Stochastic, so pinned by behaviour rather than by a number. This is
        the weakest assertion in the file and deliberately so: a hand-computed
        expected value for an ensemble of random trees would be a number copied
        out of a run wearing a disguise.
        """
        values = [20.0 + math.sin(index / 3.0) for index in range(400)]
        values[200] = 95.0

        scores = isolation_forest(_frame(values), seed=20260903)

        ranked = sorted(range(400), key=lambda index: scores[index] or 0.0, reverse=True)
        assert 200 in ranked[:20]

    def test_it_is_deterministic_for_a_fixed_seed(self) -> None:
        """PROP-05 applies to the ladder too: a benchmark whose numbers move
        between runs cannot be compared against anything.
        """
        values = [20.0 + math.sin(index / 3.0) for index in range(300)]
        frame = _frame(values)

        first = isolation_forest(frame, seed=7)
        second = isolation_forest(frame, seed=7)

        assert first.to_list() == second.to_list()


class TestSelectThreshold:
    def test_it_picks_the_threshold_that_separates_the_classes(self) -> None:
        """§9.3 seals `test/` so a threshold cannot be tuned against it. The
        operating point is therefore chosen on `val` and merely *applied* to
        `test`, which is what makes the reported numbers honest.
        """
        scores = pl.Series([0.1, 0.2, 0.9, 0.95])
        truth = pl.Series([False, False, True, True])

        threshold = select_threshold(scores, truth)

        assert [value >= threshold for value in scores] == [False, False, True, True]

    def test_the_always_alarm_operating_point_is_refused(self) -> None:
        """Flagging every observation is not detection, and at a low base rate
        F1 will happily choose it.

        Nine rows scoring zero, one scoring 1.0, four of them faulted. Cutting
        at 1.0 gives precision 1.0 and recall 0.25, so F1 is 0.4. Cutting at 0.0
        flags all ten: precision 0.4, recall 1.0, F1 0.571 — higher, and useless.
        It would report a false alarm on every clean observation, under the
        metric §14.2 calls the single most operationally important number.
        """
        scores = pl.Series([0.0] * 9 + [1.0])
        truth = pl.Series([True, True, True] + [False] * 6 + [True])

        assert select_threshold(scores, truth) == pytest.approx(1.0)

    def test_a_detector_with_no_discrimination_has_no_operating_point(self) -> None:
        """Every score identical: the only available cut is the always-alarm
        one, and refusing it leaves nothing. Infinity is the honest answer —
        the detector never fires — rather than a cut that fires on everything.
        """
        scores = pl.Series([0.5] * 8)
        truth = pl.Series([True, True] + [False] * 6)

        assert select_threshold(scores, truth) == math.inf

    def test_an_unscored_row_never_becomes_the_operating_point(self) -> None:
        scores = pl.Series([0.1, None, 0.9], dtype=pl.Float64)
        truth = pl.Series([False, True, True])

        threshold = select_threshold(scores, truth)

        assert math.isfinite(threshold)


class TestTheLadder:
    def test_the_ladder_is_the_six_rungs_section_14_3_names(self) -> None:
        """§14.3's table is the results slide. If a rung silently disappears,
        the table is missing a row nobody will notice is missing.

        Six since ADR-0035 closed carried follow-up 14. The order is §14.3's own.
        """
        assert [rung.name for rung in BASELINE_LADDER] == [
            "fixed_threshold",
            "zscore",
            "iqr_fence",
            "rolling_mad",
            "isolation_forest",
            "temporal_residual",
        ]


# ---------------------------------------------------------------------------
# Rung 6 — Temporal residual alone (ROADMAP §14.3, ADR-0035)
# ---------------------------------------------------------------------------


def test_the_first_day_is_silent_rather_than_calm() -> None:
    """A row with no value 24 hours behind it cannot be scored at all.

    Scoring it 0.0 would be the rung claiming those rows are *normal* on evidence
    it does not have — and rung 4 already established that a warm-up is silence,
    not a finding.
    """
    scores = temporal_residual(_frame([20.0 + index % 5 for index in range(60)]))
    assert scores[:24].to_list() == [None] * 24
    assert scores[24] is not None


def test_a_spike_scores_far_above_the_quiet_rows() -> None:
    """The fixture carries seeded aperiodic noise for ADR-0017 §4's reason: an
    exactly-periodic series differences to nothing, the spread is zero, and the
    rung correctly scores everything 0.0 -- which would make this test pass or
    fail for reasons having nothing to do with the spike."""
    rng = random.Random(11)
    values = [20.0 + math.sin(index * math.pi / 12) + rng.gauss(0.0, 0.4) for index in range(120)]
    values[80] = 60.0
    scores = temporal_residual(_frame(values))

    quiet = [
        value
        for index, value in enumerate(scores.to_list())
        if value is not None and index not in {80, 104}
    ]
    assert scores[80] is not None
    assert float(scores[80]) > max(quiet)


def test_the_echo_one_day_later_is_inherent_and_pinned() -> None:
    """Differencing at 24 hours means a spike is seen twice: once when it arrives
    and once when it becomes the comparison value. That is a property of the
    baseline, not a defect, and §14.3 compares rungs as they are rather than as
    they would be after tuning. Pinned so nobody "fixes" it into something that is
    no longer a persistence baseline."""
    rng = random.Random(3)
    values = [20.0 + rng.gauss(0.0, 0.4) for index in range(120)]
    values[80] = 60.0
    scores = temporal_residual(_frame(values))
    assert scores[80] is not None
    assert scores[104] is not None
    assert float(scores[104]) > 0.0


def test_a_diurnal_series_without_a_fault_stays_quiet() -> None:
    """The whole reason ADR-0035 differences at 24 hours rather than 1: a clean
    daily cycle must not look anomalous."""
    values = [20.0 + 8.0 * math.sin(index * math.pi / 12) for index in range(240)]
    scores = [value for value in temporal_residual(_frame(values)).to_list() if value is not None]
    assert max(scores) == pytest.approx(0.0, abs=1e-9)


def test_a_missing_value_silences_its_own_variable_not_the_whole_row() -> None:
    """`combine_max` is a max over variables that ignores nulls, which every rung
    shares. A gap in temperature leaves pressure and humidity still entitled to an
    opinion; only a row where *nothing* is comparable is unscored."""
    values: list[float | None] = [20.0 + index % 3 for index in range(60)]
    values[30] = None
    scores = temporal_residual(_frame(values))
    assert scores[30] == 0.0  # the two flat channels still say "nothing unusual"

    blank: list[float | None] = [None] * 60
    silent = temporal_residual(_frame(blank, pressure=list(blank), humidity=list(blank)))
    assert silent.to_list() == [None] * 60


def test_a_flat_series_scores_zero_rather_than_dividing_by_it() -> None:
    scores = temporal_residual(_frame([20.0] * 60))
    measured = [value for value in scores.to_list() if value is not None]
    assert measured
    assert all(value == 0.0 for value in measured)


def test_the_rung_is_in_the_ladder_in_the_order_the_roadmap_lists_it() -> None:
    names = [rung.name for rung in BASELINE_LADDER]
    assert names.index("temporal_residual") == names.index("isolation_forest") + 1
    assert len(names) == len(set(names))
