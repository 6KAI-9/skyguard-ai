"""Tests for §14.4's real-label agreement layer (ROADMAP §14.4 item 2, ADR-0033).

The rules pinned here were fixed in ADR-0033 **before the first number existed**,
which is the only thing that makes this evaluation evidence rather than a story.
Three of them carry the weight:

* A row is ISD-positive if **any** of its three quality verdicts is flagged. The
  per-variable split is reported beside the pooled rate, because dew point carries
  most of this network's flags and dew point is a *derived* variable here.
* The headline is **enrichment**, not precision. ISD flags a tiny fraction of rows,
  so precision is near zero by arithmetic whatever the detector does; the question
  that carries information is whether SkyGuard's flags are concentrated among the
  rows NOAA called suspect.
* Significance is a one-sided **Fisher exact** test, computed in exact integers by
  the same hypergeometric method `mcnemar_drop` uses for its binomial. Every
  p-value asserted below is hand-computed from the hypergeometric distribution and
  written as the exact fraction it comes from, so a reader can check the arithmetic
  without trusting the implementation.
"""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest

from app.eval.real_labels import (
    EnrichmentResult,
    SourceAgreement,
    any_positive,
    fisher_enrichment,
    sample_disagreements,
    source_agreement,
)

UTC = dt.UTC
START = dt.datetime(2021, 1, 1, tzinfo=UTC)


def _bools(name: str, values: list[bool]) -> pl.Series:
    return pl.Series(name, values, dtype=pl.Boolean)


# ---------------------------------------------------------------------------
# The row rule (ADR-0033 decision 2)
# ---------------------------------------------------------------------------


def test_any_variable_flagged_makes_the_row_positive() -> None:
    masks = {
        "temperature": _bools("temperature", [True, False, False, False]),
        "dew_point": _bools("dew_point", [False, True, False, False]),
        "pressure": _bools("pressure", [False, False, True, False]),
    }
    assert any_positive(masks).to_list() == [True, True, True, False]


def test_a_row_flagged_on_two_variables_counts_once() -> None:
    """The row rule is a disjunction, not a sum -- double counting would inflate
    the positive base and deflate every rate computed against it."""
    masks = {
        "temperature": _bools("temperature", [True, True]),
        "dew_point": _bools("dew_point", [True, False]),
    }
    assert any_positive(masks).to_list() == [True, True]
    assert int(any_positive(masks).sum()) == 2


def test_nulls_in_a_quality_column_are_not_positive() -> None:
    """A missing quality code is an absent verdict, not a clean one and not a
    flagged one. It must not silently become `True` -- that would manufacture
    positives out of gaps, which is the direction that flatters the result."""
    masks = {
        "temperature": pl.Series("temperature", [None, True, False], dtype=pl.Boolean),
        "dew_point": pl.Series("dew_point", [False, False, None], dtype=pl.Boolean),
    }
    assert any_positive(masks).to_list() == [False, True, False]


def test_any_positive_rejects_an_empty_mapping() -> None:
    with pytest.raises(ValueError, match="at least one"):
        any_positive({})


def test_any_positive_rejects_ragged_masks() -> None:
    masks = {
        "temperature": _bools("temperature", [True, False]),
        "dew_point": _bools("dew_point", [True]),
    }
    with pytest.raises(ValueError, match="same length"):
        any_positive(masks)


# ---------------------------------------------------------------------------
# Enrichment and its exact test (ADR-0033 decision 5)
# ---------------------------------------------------------------------------


def test_perfect_concentration_is_significant_and_the_p_value_is_exact() -> None:
    """Ten rows, four ISD-positive, five flagged, and every positive flagged.

    p = P(X >= 4) for X ~ Hypergeometric(N=10, K=4, n=5)
      = C(4,4)*C(6,1) / C(10,5) = 6/252
    """
    flagged = _bools("flagged", [True] * 4 + [True] + [False] * 5)
    positive = _bools("positive", [True] * 4 + [False] * 6)
    result = fisher_enrichment(flagged, positive)

    assert isinstance(result, EnrichmentResult)
    assert result.rows == 10
    assert result.positives == 4
    assert result.flagged == 5
    assert result.flagged_positives == 4
    assert result.detection_rate == pytest.approx(1.0)
    assert result.base_rate == pytest.approx(0.5)
    assert result.enrichment == pytest.approx(2.0)
    assert result.p_value == pytest.approx(6 / 252)
    assert result.significant is True


def test_enrichment_of_exactly_one_is_not_significant() -> None:
    """Same margins, but the flags fall on the positives at exactly the base rate.

    p = P(X >= 2) = (C(4,2)C(6,3) + C(4,3)C(6,2) + C(4,4)C(6,1)) / C(10,5)
      = (120 + 60 + 6) / 252 = 186/252
    """
    flagged = _bools("flagged", [True, True, False, False, True, True, True, False, False, False])
    positive = _bools("positive", [True] * 4 + [False] * 6)
    result = fisher_enrichment(flagged, positive)

    assert result.flagged_positives == 2
    assert result.enrichment == pytest.approx(1.0)
    assert result.p_value == pytest.approx(186 / 252)
    assert result.significant is False


def test_flags_avoiding_the_positives_give_enrichment_below_one() -> None:
    """The registered negative outcome. It must be reportable, not an error."""
    flagged = _bools("flagged", [False] * 4 + [True] * 5 + [False])
    positive = _bools("positive", [True] * 4 + [False] * 6)
    result = fisher_enrichment(flagged, positive)

    assert result.flagged_positives == 0
    assert result.enrichment == pytest.approx(0.0)
    assert result.p_value == pytest.approx(1.0)
    assert result.significant is False


def test_no_positives_leaves_enrichment_undefined_rather_than_zero() -> None:
    """A station with no ISD flags contributes no rate. Returning 0.0 here would
    drag a pooled average down with a number that was never measured."""
    flagged = _bools("flagged", [True, False, True])
    positive = _bools("positive", [False, False, False])
    result = fisher_enrichment(flagged, positive)

    assert result.positives == 0
    assert result.detection_rate is None
    assert result.enrichment is None
    assert result.p_value == pytest.approx(1.0)
    assert result.significant is False


def test_a_detector_that_flags_nothing_is_undefined_not_enriched() -> None:
    flagged = _bools("flagged", [False, False, False, False])
    positive = _bools("positive", [True, False, True, False])
    result = fisher_enrichment(flagged, positive)

    assert result.flagged == 0
    assert result.base_rate == pytest.approx(0.0)
    assert result.enrichment is None
    assert result.p_value == pytest.approx(1.0)


def test_a_detector_that_flags_everything_is_enrichment_one() -> None:
    """Flagging every row agrees with NOAA trivially. Enrichment must expose that
    as 1.0 -- a headline recall of 100% here would be worthless and misleading."""
    flagged = _bools("flagged", [True] * 6)
    positive = _bools("positive", [True, True, False, False, False, False])
    result = fisher_enrichment(flagged, positive)

    assert result.detection_rate == pytest.approx(1.0)
    assert result.base_rate == pytest.approx(1.0)
    assert result.enrichment == pytest.approx(1.0)
    assert result.p_value == pytest.approx(1.0)
    assert result.significant is False


def test_enrichment_rejects_mismatched_lengths() -> None:
    with pytest.raises(ValueError, match="same length"):
        fisher_enrichment(_bools("flagged", [True, False]), _bools("positive", [True]))


def test_enrichment_rejects_an_empty_record() -> None:
    with pytest.raises(ValueError, match="empty"):
        fisher_enrichment(_bools("flagged", []), _bools("positive", []))


def test_nulls_in_the_flag_mask_count_as_unflagged() -> None:
    """An unscored row is not a flag -- the same rule the other runners use."""
    flagged = pl.Series("flagged", [None, True, False, None], dtype=pl.Boolean)
    positive = _bools("positive", [True, True, False, False])
    result = fisher_enrichment(flagged, positive)

    assert result.flagged == 1
    assert result.flagged_positives == 1


# ---------------------------------------------------------------------------
# Source agreement -- the evidence for the join (ADR-0033 decision 1)
# ---------------------------------------------------------------------------


def test_source_agreement_measures_the_join_rather_than_assuming_it() -> None:
    left = pl.Series("temperature", [20.0, 21.0, 22.0, None])
    right = pl.Series("temperature", [20.0, 21.0, 22.5, 23.0])
    agreement = source_agreement(left, right, variable="temperature", tolerance=0.1)

    assert isinstance(agreement, SourceAgreement)
    assert agreement.variable == "temperature"
    assert agreement.compared == 3
    assert agreement.identical == 2
    assert agreement.within_tolerance == 2
    assert agreement.max_abs_difference == pytest.approx(0.5)


def test_source_agreement_ignores_rows_either_side_is_missing() -> None:
    """A null on either side is not agreement and not disagreement. Counting it
    as either would let sparse coverage masquerade as a validated join."""
    left = pl.Series("pressure", [1000.0, None, None])
    right = pl.Series("pressure", [1000.0, 1001.0, None])
    agreement = source_agreement(left, right, variable="pressure", tolerance=0.1)

    assert agreement.compared == 1
    assert agreement.identical == 1


def test_source_agreement_with_nothing_comparable_is_undefined() -> None:
    left = pl.Series("humidity", [None, None], dtype=pl.Float64)
    right = pl.Series("humidity", [50.0, 60.0])
    agreement = source_agreement(left, right, variable="humidity", tolerance=0.1)

    assert agreement.compared == 0
    assert agreement.max_abs_difference is None
    assert agreement.mean_abs_difference is None


# ---------------------------------------------------------------------------
# The hand-audit sample (ADR-0033 decision 7)
# ---------------------------------------------------------------------------


def _audit_frame() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * 8,
            "time": [START + dt.timedelta(hours=h) for h in range(8)],
            "flagged": [True, False, True, False, True, False, True, False],
            "positive": [True, True, False, False, True, True, False, False],
        }
    )


def test_the_sample_splits_both_directions_of_disagreement() -> None:
    sample = sample_disagreements(_audit_frame(), per_cell=10, seed=20260903)

    # NOAA suspect, SkyGuard silent -> rows 1 and 5.
    assert sample["missed"]["time"].to_list() == [
        START + dt.timedelta(hours=1),
        START + dt.timedelta(hours=5),
    ]
    # SkyGuard flagged, NOAA clean -> rows 2 and 6.
    assert sample["extra"]["time"].to_list() == [
        START + dt.timedelta(hours=2),
        START + dt.timedelta(hours=6),
    ]


def test_the_sample_is_capped_per_cell_and_is_reproducible() -> None:
    frame = _audit_frame()
    first = sample_disagreements(frame, per_cell=1, seed=20260903)
    second = sample_disagreements(frame, per_cell=1, seed=20260903)

    assert first["missed"].height == 1
    assert first["extra"].height == 1
    assert first["missed"].equals(second["missed"])
    assert first["extra"].equals(second["extra"])


def test_a_different_seed_may_choose_differently_but_stays_in_the_cell() -> None:
    """Whatever the seed picks, it must be a genuine disagreement of that kind.
    A sample that leaked an agreeing row would waste the one item in §14 that
    costs human time."""
    frame = _audit_frame()
    for seed in (1, 2, 3, 20260903):
        sample = sample_disagreements(frame, per_cell=1, seed=seed)
        missed = sample["missed"]
        extra = sample["extra"]
        assert missed["positive"].to_list() == [True]
        assert missed["flagged"].to_list() == [False]
        assert extra["positive"].to_list() == [False]
        assert extra["flagged"].to_list() == [True]


def test_the_sample_is_ordered_so_two_runs_produce_identical_bytes() -> None:
    """The results file is byte-compared across runs (§14.6). An unordered sample
    would make the reproduction fail for a reason that is not a defect."""
    frame = _audit_frame()
    sample = sample_disagreements(frame, per_cell=10, seed=20260903)
    for cell in ("missed", "extra"):
        times = sample[cell]["time"].to_list()
        assert times == sorted(times)


def test_an_empty_cell_yields_an_empty_frame_not_an_error() -> None:
    """Perfect agreement in one direction is a real outcome, not a crash."""
    frame = pl.DataFrame(
        {
            "station_id": ["AWS-001", "AWS-001"],
            "time": [START, START + dt.timedelta(hours=1)],
            "flagged": [True, False],
            "positive": [True, False],
        }
    )
    sample = sample_disagreements(frame, per_cell=5, seed=20260903)
    assert sample["missed"].height == 0
    assert sample["extra"].height == 0
    assert sample["missed"].columns == frame.columns
