"""ADR-0084's measure: an isolated calibration offset, a fixed horizon, a chance control.

The protocol was committed before this code existed; these tests pin the parts of
it that are arithmetic rather than scoring -- where onsets may fall, what counts
as detected, and how the summary sets detection beside chance.
"""

from __future__ import annotations

import pytest

from app.eval.isolated_offsets import (
    HORIZON_HOURS,
    MINIMUM_HISTORY_HOURS,
    OffsetEvent,
    choose_onsets,
    first_flag_within,
    summarise,
)


class TestChooseOnsets:
    def test_every_onset_has_a_year_behind_it_and_a_horizon_ahead(self) -> None:
        rows = MINIMUM_HISTORY_HOURS + HORIZON_HOURS + 500
        onsets = choose_onsets(rows, count=200, seed=3)

        assert all(MINIMUM_HISTORY_HOURS <= onset <= rows - HORIZON_HOURS for onset in onsets)

    def test_the_same_seed_gives_the_same_onsets(self) -> None:
        rows = MINIMUM_HISTORY_HOURS + HORIZON_HOURS + 500
        assert choose_onsets(rows, count=5, seed=3) == choose_onsets(rows, count=5, seed=3)
        assert choose_onsets(rows, count=5, seed=3) != choose_onsets(rows, count=5, seed=4)

    def test_a_record_too_short_to_hold_one_onset_is_refused(self) -> None:
        with pytest.raises(ValueError, match="too short"):
            choose_onsets(MINIMUM_HISTORY_HOURS + HORIZON_HOURS - 1, count=1, seed=3)


class TestFirstFlagWithin:
    def test_hours_from_onset_to_the_first_flag(self) -> None:
        flags = [False] * 10 + [False, False, True, True]
        assert first_flag_within(flags, onset=10, horizon=4) == 2

    def test_a_flag_before_the_onset_does_not_count(self) -> None:
        """Credit for a flag the fault did not cause is exactly the tail artefact."""
        flags = [True] * 10 + [False] * 4
        assert first_flag_within(flags, onset=10, horizon=4) is None

    def test_a_flag_at_the_horizon_is_outside_it(self) -> None:
        flags = [False] * 10 + [False] * 4 + [True]
        assert first_flag_within(flags, onset=10, horizon=4) is None


def _event(variable: str, band: str, delay: int | None, chance: bool) -> OffsetEvent:
    return OffsetEvent(
        station="AWS-001", variable=variable, band=band, onset=0, delay=delay, chance_hit=chance
    )


class TestSummarise:
    def test_detection_and_chance_are_reported_side_by_side(self) -> None:
        events = [
            _event("temperature", "gross", 3, False),
            _event("temperature", "gross", None, False),
            _event("temperature", "gross", 9, True),
            _event("temperature", "gross", None, True),
        ]

        cell = summarise(events)["by_variable_and_band"]["temperature"]["gross"]

        assert cell["events"] == 4
        assert cell["detection_rate"] == pytest.approx(2 / 4)
        assert cell["chance_rate"] == pytest.approx(2 / 4)
        assert cell["median_delay_hours"] == pytest.approx(6.0)

    def test_bands_are_also_pooled_across_variables(self) -> None:
        events = [
            _event("temperature", "mild", 1, False),
            _event("pressure", "mild", None, False),
        ]

        pooled = summarise(events)["by_band"]["mild"]

        assert pooled["events"] == 2
        assert pooled["detection_rate"] == pytest.approx(1 / 2)

    def test_no_detection_has_no_delay_rather_than_a_zero(self) -> None:
        cell = summarise([_event("humidity", "severe", None, False)])["by_variable_and_band"]
        assert cell["humidity"]["severe"]["median_delay_hours"] is None
