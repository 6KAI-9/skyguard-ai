"""Unit tests for the evaluation metrics (ROADMAP §14.2).

Every expected value here is hand-computed from a fixture small enough to check
by eye, because these functions are what every number in §14.3's table and every
claim in the deck will be made of. A metric module that is subtly wrong is worse
than no metric module: it is wrong consistently, in the same direction, across
every row of the ablation.

Three conventions are asserted rather than assumed, because each one changes
what a number means:

* an undefined metric is `None`, never `0.0` -- zero reads as "perfectly bad"
  and `None` reads as "not measurable", and the difference matters in a table a
  judge will read;
* the median detection delay is taken over **detected** events only, and the
  detected count is reported beside it, so a detector that finds one event
  quickly cannot look better than one that finds forty slightly slower;
* fault windows are inclusive of `t_end`, which is what FaultLab emits.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.eval.metrics import (
    average_precision,
    event_metrics,
    extreme_preservation,
    false_alarm_rate_per_station_day,
    faulted_row_mask,
    pointwise_metrics,
    pool_event_metrics,
    pool_extreme_preservation,
)

UTC = dt.UTC
START = dt.datetime(2024, 4, 1, tzinfo=UTC)


def _times(count: int) -> pl.Series:
    return pl.Series("time", [START + dt.timedelta(hours=index) for index in range(count)])


def _labels(rows: list[dict[str, object]]) -> pl.DataFrame:
    schema = {
        "station_id": pl.String,
        "variable": pl.String,
        "fault_type": pl.String,
        "severity_band": pl.String,
        "t_start": pl.Datetime("us", "UTC"),
        "t_end": pl.Datetime("us", "UTC"),
        "injected_magnitude": pl.Float64,
        "scenario_id": pl.String,
        "seed": pl.Int64,
    }
    if not rows:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame(rows, schema=schema)


def _label(
    *,
    start_hour: int,
    end_hour: int,
    band: str = "mild",
    fault_type: str = "SPIKE",
    variable: str | None = "temperature",
) -> dict[str, object]:
    return {
        "station_id": "AWS-001",
        "variable": variable,
        "fault_type": fault_type,
        "severity_band": band,
        "t_start": START + dt.timedelta(hours=start_hour),
        "t_end": START + dt.timedelta(hours=end_hour),
        "injected_magnitude": 1.0,
        "scenario_id": "test",
        "seed": 1,
    }


def _flags(pattern: str) -> pl.Series:
    """`"..X.X"` reads as five observations, flagged at index 2 and 4."""
    return pl.Series("flagged", [character == "X" for character in pattern])


class TestFaultedRowMask:
    def test_a_window_covers_both_of_its_endpoints(self) -> None:
        """FaultLab's label windows are inclusive: `t_end` is the last row the
        injection actually touched, not the row after it.
        """
        mask = faulted_row_mask(_times(6), _labels([_label(start_hour=2, end_hour=4)]))

        assert mask.to_list() == [False, False, True, True, True, False]

    def test_a_single_sample_window_covers_exactly_one_row(self) -> None:
        mask = faulted_row_mask(_times(4), _labels([_label(start_hour=1, end_hour=1)]))

        assert mask.to_list() == [False, True, False, False]

    def test_overlapping_windows_are_a_union_not_a_sum(self) -> None:
        mask = faulted_row_mask(
            _times(6),
            _labels([_label(start_hour=1, end_hour=3), _label(start_hour=2, end_hour=4)]),
        )

        assert mask.to_list() == [False, True, True, True, True, False]

    def test_no_labels_means_no_faulted_rows(self) -> None:
        mask = faulted_row_mask(_times(3), _labels([]))

        assert mask.to_list() == [False, False, False]


class TestPointwiseMetrics:
    def test_precision_recall_and_f1_are_hand_computable(self) -> None:
        # truth  .XX.X   -> 3 faulted rows
        # flags  .X.XX   -> 3 flags; 2 of them correct
        got = pointwise_metrics(_flags(".X.XX"), _flags(".XX.X"))

        assert got.true_positives == 2
        assert got.false_positives == 1
        assert got.false_negatives == 1
        assert got.precision == pytest.approx(2 / 3)
        assert got.recall == pytest.approx(2 / 3)
        assert got.f1 == pytest.approx(2 / 3)

    def test_f1_is_the_harmonic_mean_not_the_arithmetic_one(self) -> None:
        # truth  XXXX.
        # flags  X....   -> precision 1.0, recall 0.25
        got = pointwise_metrics(_flags("X...."), _flags("XXXX."))

        assert got.precision == pytest.approx(1.0)
        assert got.recall == pytest.approx(0.25)
        assert got.f1 == pytest.approx(0.4)

    def test_precision_is_undefined_rather_than_zero_when_nothing_is_flagged(self) -> None:
        got = pointwise_metrics(_flags("....."), _flags(".XX.."))

        assert got.precision is None
        assert got.recall == pytest.approx(0.0)
        assert got.f1 is None

    def test_recall_is_undefined_rather_than_zero_when_there_is_nothing_to_find(self) -> None:
        got = pointwise_metrics(_flags(".X..."), _flags("....."))

        assert got.recall is None
        assert got.precision == pytest.approx(0.0)

    def test_f1_is_zero_when_both_parts_are_defined_and_disjoint(self) -> None:
        got = pointwise_metrics(_flags("X...."), _flags(".X..."))

        assert got.precision == pytest.approx(0.0)
        assert got.recall == pytest.approx(0.0)
        assert got.f1 == pytest.approx(0.0)

    def test_mismatched_lengths_are_a_hard_error_not_a_silent_truncation(self) -> None:
        """Scoring a flag column against a truth column of a different length
        compares row `i` of one against row `i` of the other and reports a
        confident number for a comparison that never happened.
        """
        with pytest.raises(ValueError, match="length"):
            pointwise_metrics(_flags("XX"), _flags("XXX"))

    def test_a_null_flag_is_rejected_rather_than_read_as_not_flagged(self) -> None:
        """A null flag is neither a detection nor a rejection. Coercing it to
        False would silently credit the detector with a correct rejection on
        every row it was unable to score.
        """
        flagged = pl.Series("flagged", [True, None, False], dtype=pl.Boolean)

        with pytest.raises(ValueError, match="null"):
            pointwise_metrics(flagged, _flags("X.."))


class TestAveragePrecision:
    def test_average_precision_matches_a_hand_computation(self) -> None:
        """Scores 0.9, 0.8, 0.7, 0.6 over truth 1, 0, 1, 0.

        Ranked by score, the positives sit at ranks 1 and 3, where precision is
        1/1 and 2/3. Average precision is their mean: (1 + 2/3) / 2.
        """
        scores = pl.Series([0.9, 0.8, 0.7, 0.6])

        assert average_precision(scores, _flags("X.X.")) == pytest.approx((1.0 + 2 / 3) / 2)

    def test_a_perfect_ranking_scores_one(self) -> None:
        scores = pl.Series([0.9, 0.8, 0.2, 0.1])

        assert average_precision(scores, _flags("XX..")) == pytest.approx(1.0)

    def test_average_precision_is_undefined_without_a_positive(self) -> None:
        assert average_precision(pl.Series([0.5, 0.4]), _flags("..")) is None

    def test_a_row_with_no_score_is_excluded_rather_than_ranked_last(self) -> None:
        """A detector that cannot score a row -- because its features are still
        null in the warm-up window -- has said nothing about it, and a row it
        was never shown must not enter the ranking at all.

        The unscored row here is *faulted*, which is the only placement that
        separates the two policies: an unscored clean row ranked last never
        touches the precision at any positive rank, so it would answer the same
        either way. Excluding it leaves three scored rows with positives at
        ranks 1 and 3 -- the hand computation above. Ranking it last instead
        puts a third positive at rank 4 and gives (1 + 2/3 + 3/4) / 3, marking
        the detector down for a row it could not see.
        """
        scores = pl.Series([0.9, 0.8, 0.7, None], dtype=pl.Float64)

        assert average_precision(scores, _flags("X.XX")) == pytest.approx((1.0 + 2 / 3) / 2)


class TestEventMetrics:
    def test_an_event_is_detected_when_any_row_inside_it_is_flagged(self) -> None:
        """§14.2: point-wise F1 rewards long drifts unfairly; event level is
        what an operator actually experiences.
        """
        labels = _labels([_label(start_hour=2, end_hour=6)])

        got = event_metrics(_times(10), _flags("....X....."), labels)

        assert got.events == 1
        assert got.detected == 1
        assert got.detection_rate == pytest.approx(1.0)

    def test_a_flag_just_outside_the_window_does_not_detect_the_event(self) -> None:
        labels = _labels([_label(start_hour=2, end_hour=4)])

        got = event_metrics(_times(10), _flags(".X........"), labels)

        assert got.detected == 0
        assert got.detection_rate == pytest.approx(0.0)

    def test_the_delay_is_counted_from_the_start_of_the_window(self) -> None:
        labels = _labels([_label(start_hour=2, end_hour=8)])

        got = event_metrics(_times(10), _flags(".....X...."), labels)

        assert got.median_detection_delay_samples == pytest.approx(3.0)

    def test_a_detection_on_the_first_faulted_row_has_zero_delay(self) -> None:
        labels = _labels([_label(start_hour=2, end_hour=8)])

        got = event_metrics(_times(10), _flags("..X......."), labels)

        assert got.median_detection_delay_samples == pytest.approx(0.0)

    def test_the_median_delay_ignores_events_that_were_never_detected(self) -> None:
        """An undetected event has no delay. Scoring it as a very large one
        would blend "slow" and "missed" into a single number that means neither,
        and the missed events are already reported by the detection rate.
        """
        labels = _labels(
            [
                _label(start_hour=0, end_hour=3),
                _label(start_hour=5, end_hour=8),
                _label(start_hour=10, end_hour=13),
            ]
        )

        got = event_metrics(_times(16), _flags("X.....X........."), labels)

        assert got.events == 3
        assert got.detected == 2
        assert got.median_detection_delay_samples == pytest.approx(0.5)

    def test_the_delay_is_undefined_when_nothing_was_detected(self) -> None:
        labels = _labels([_label(start_hour=2, end_hour=4)])

        got = event_metrics(_times(8), _flags("........"), labels)

        assert got.median_detection_delay_samples is None
        assert got.detection_rate == pytest.approx(0.0)

    def test_metrics_are_stratified_by_severity_band(self) -> None:
        """§14.3: "a gross-fault F1 of 0.98 and a mild-fault F1 of 0.41 is a
        real and interesting result; a single averaged number that hides both is
        not."
        """
        labels = _labels(
            [
                _label(start_hour=0, end_hour=1, band="mild"),
                _label(start_hour=4, end_hour=5, band="mild"),
                _label(start_hour=8, end_hour=9, band="gross"),
            ]
        )

        got = event_metrics(_times(10), _flags("........X."), labels)

        assert got.by_severity_band["mild"].detection_rate == pytest.approx(0.0)
        assert got.by_severity_band["gross"].detection_rate == pytest.approx(1.0)
        assert got.by_severity_band["mild"].events == 2
        assert got.by_severity_band["gross"].events == 1

    def test_metrics_are_stratified_by_fault_type(self) -> None:
        labels = _labels(
            [
                _label(start_hour=0, end_hour=1, fault_type="SPIKE"),
                _label(start_hour=4, end_hour=5, fault_type="DRIFT"),
            ]
        )

        got = event_metrics(_times(8), _flags("X......."), labels)

        assert got.by_fault_type["SPIKE"].detection_rate == pytest.approx(1.0)
        assert got.by_fault_type["DRIFT"].detection_rate == pytest.approx(0.0)

    def test_a_run_with_no_labelled_events_reports_undefined_not_zero(self) -> None:
        got = event_metrics(_times(4), _flags("...."), _labels([]))

        assert got.events == 0
        assert got.detected == 0
        assert got.detection_rate is None
        assert got.median_detection_delay_samples is None

    def test_a_label_window_covering_no_observation_is_a_hard_error(self) -> None:
        """A window that lands outside the frame means the labels and the
        observations do not correspond. Silently counting it as an undetected
        event would depress the detection rate of a detector that was never
        given the rows to detect it in.
        """
        labels = _labels([_label(start_hour=20, end_hour=22)])

        with pytest.raises(ValueError, match="no observation"):
            event_metrics(_times(10), _flags(".........."), labels)


class TestFalseAlarmRate:
    def test_the_rate_counts_flags_on_clean_rows_per_clean_station_day(self) -> None:
        """§14.2 calls this "the single most operationally important number".
        Forty-eight clean rows is two station-days; three false alarms is 1.5
        per day.
        """
        times = _times(50)
        truth = faulted_row_mask(times, _labels([_label(start_hour=0, end_hour=1)]))
        flagged = pl.Series([index in (10, 20, 30) for index in range(50)])

        assert false_alarm_rate_per_station_day(flagged, truth) == pytest.approx(1.5)

    def test_a_flag_on_a_genuinely_faulted_row_is_not_a_false_alarm(self) -> None:
        times = _times(48)
        truth = faulted_row_mask(times, _labels([_label(start_hour=0, end_hour=23)]))
        flagged = pl.Series([index < 24 for index in range(48)])

        assert false_alarm_rate_per_station_day(flagged, truth) == pytest.approx(0.0)

    def test_a_silent_detector_has_no_false_alarms(self) -> None:
        truth = pl.Series([False] * 24)

        assert false_alarm_rate_per_station_day(pl.Series([False] * 24), truth) == pytest.approx(
            0.0
        )

    def test_the_rate_is_undefined_when_there_are_no_clean_rows(self) -> None:
        truth = pl.Series([True] * 4)

        assert false_alarm_rate_per_station_day(pl.Series([True] * 4), truth) is None

    def test_a_non_positive_sampling_interval_is_rejected(self) -> None:
        """Zero would divide by zero and a negative would return a negative
        rate, and either is a silently wrong denominator under a metric §14.2
        calls the single most operationally important number.
        """
        truth = pl.Series([False] * 4)

        with pytest.raises(ValueError, match="positive"):
            false_alarm_rate_per_station_day(pl.Series([True] * 4), truth, samples_per_day=0)

    def test_the_sampling_interval_is_explicit_rather_than_assumed(self) -> None:
        """Twenty-four rows is one station-day at hourly sampling and four
        hours at ten-minute sampling. A rate that assumed the wrong one would
        be out by a factor of six, in whichever direction flattered it.
        """
        truth = pl.Series([False] * 24)
        flagged = pl.Series([index == 0 for index in range(24)])

        assert false_alarm_rate_per_station_day(flagged, truth, samples_per_day=6) == pytest.approx(
            0.25
        )


class TestExtremePreservation:
    def test_an_untouched_extreme_event_is_preserved(self) -> None:
        """EEPR, §14.2's signature metric: the share of real extreme events the
        detector did *not* call a fault.
        """
        windows = [(START + dt.timedelta(hours=2), START + dt.timedelta(hours=5))]

        got = extreme_preservation(_times(10), _flags("X........."), windows)

        assert got.events == 1
        assert got.preserved == 1
        assert got.preservation_rate == pytest.approx(1.0)

    def test_a_single_flag_inside_the_window_loses_the_event(self) -> None:
        """Strict by construction, and deliberately so: §14.2 defines EEPR as
        the events "not flagged as faults", with no allowance for a stray point.
        The graded companion below is what separates a detector that grazed one
        hour of a cyclone from one that condemned the whole event.
        """
        windows = [(START + dt.timedelta(hours=2), START + dt.timedelta(hours=5))]

        got = extreme_preservation(_times(10), _flags("...X......"), windows)

        assert got.preserved == 0
        assert got.preservation_rate == pytest.approx(0.0)

    def test_the_observation_flag_rate_grades_what_the_strict_rate_collapses(self) -> None:
        windows = [(START, START + dt.timedelta(hours=4))]

        grazed = extreme_preservation(_times(8), _flags("X......."), windows)
        condemned = extreme_preservation(_times(8), _flags("XXXX...."), windows)

        assert grazed.preservation_rate == pytest.approx(0.0)
        assert condemned.preservation_rate == pytest.approx(0.0)
        assert grazed.observation_flag_rate == pytest.approx(0.25)
        assert condemned.observation_flag_rate == pytest.approx(1.0)

    def test_preservation_is_undefined_when_the_station_has_no_extreme_events(self) -> None:
        got = extreme_preservation(_times(5), _flags("....."), [])

        assert got.events == 0
        assert got.preservation_rate is None
        assert got.observation_flag_rate is None

    def test_the_window_is_half_open_at_its_end(self) -> None:
        """The holdout windows in `HOLDOUT.json` are written as day boundaries --
        `2021-04-15T00:00` to `2021-04-18T00:00` -- so an inclusive end would
        pull in the first observation of the following day and make consecutive
        windows overlap by one row.
        """
        windows = [(START, START + dt.timedelta(hours=3))]

        got = extreme_preservation(_times(8), _flags("...X...."), windows)

        assert got.preserved == 1

    def test_a_window_covering_no_observation_is_a_hard_error(self) -> None:
        """EEPR is §14.2's signature metric, and an empty window flatters it in
        the one direction nobody would check: no row inside means no flag
        inside means "preserved". A holdout window that does not line up with
        the record has to fail loudly.
        """
        windows = [(START + dt.timedelta(hours=40), START + dt.timedelta(hours=44))]

        with pytest.raises(ValueError, match="no observation"):
            extreme_preservation(_times(10), _flags(".........."), windows)


class TestPoolEventMetrics:
    """Event metrics across many stations, pooled from the events themselves.

    Nine stations cannot be scored by concatenating their frames: they share a
    time range, so a label window from one station would match rows in another.
    Nor can a pooled median delay be recovered from nine per-station medians --
    the median of medians is a different statistic, and a station with one event
    would weigh as heavily as one with forty.
    """

    def test_events_and_detections_add_up_across_stations(self) -> None:
        first = (_times(6), _flags("..X..."), _labels([_label(start_hour=2, end_hour=3)]))
        second = (_times(6), _flags("......"), _labels([_label(start_hour=1, end_hour=2)]))

        got = pool_event_metrics([first, second])

        assert got.events == 2
        assert got.detected == 1
        assert got.detection_rate == pytest.approx(0.5)

    def test_the_median_delay_is_taken_over_every_detected_event(self) -> None:
        """Delays 0 and 2 pooled give 1.0. Each station alone would report its
        own delay as the median, and averaging those would give the same answer
        here only by coincidence -- the third station makes them differ.
        """
        first = (_times(8), _flags("X......."), _labels([_label(start_hour=0, end_hour=4)]))
        second = (_times(8), _flags("..X....."), _labels([_label(start_hour=0, end_hour=4)]))
        third = (_times(8), _flags("....X..."), _labels([_label(start_hour=0, end_hour=4)]))

        got = pool_event_metrics([first, second, third])

        assert got.detected == 3
        assert got.median_detection_delay_samples == pytest.approx(2.0)

    def test_stratification_pools_across_stations_too(self) -> None:
        first = (
            _times(8),
            _flags("X......."),
            _labels([_label(start_hour=0, end_hour=2, band="gross")]),
        )
        second = (
            _times(8),
            _flags("........"),
            _labels([_label(start_hour=0, end_hour=2, band="mild")]),
        )

        got = pool_event_metrics([first, second])

        assert got.by_severity_band["gross"].detection_rate == pytest.approx(1.0)
        assert got.by_severity_band["mild"].detection_rate == pytest.approx(0.0)

    def test_no_stations_is_undefined_rather_than_zero(self) -> None:
        got = pool_event_metrics([])

        assert got.events == 0
        assert got.detection_rate is None


class TestPoolExtremePreservation:
    def test_preserved_and_events_add_up_across_stations(self) -> None:
        window = (START, START + dt.timedelta(hours=4))
        clean = (_times(8), _flags("....X..."), [window])
        grazed = (_times(8), _flags("X......."), [window])

        got = pool_extreme_preservation([clean, grazed])

        assert got.events == 2
        assert got.preserved == 1
        assert got.preservation_rate == pytest.approx(0.5)

    def test_the_flag_rate_is_row_weighted_not_a_mean_of_station_rates(self) -> None:
        """Eight window rows in the first station and four in the second, with
        one flag each. Row-weighted that is 2/12; a mean of the two station
        rates would be (1/8 + 1/4)/2 = 3/16, which is a different number and a
        wrong one.
        """
        long_station = (_times(10), _flags("X........."), [(START, START + dt.timedelta(hours=8))])
        short_station = (_times(10), _flags("X........."), [(START, START + dt.timedelta(hours=4))])

        got = pool_extreme_preservation([long_station, short_station])

        assert got.observation_flag_rate == pytest.approx(2 / 12)

    def test_no_stations_is_undefined_rather_than_zero(self) -> None:
        got = pool_extreme_preservation([])

        assert got.events == 0
        assert got.preservation_rate is None
        assert got.observation_flag_rate is None
