"""Tests for the extreme-event guard -- the post-fusion gate (ROADMAP §11.2).

The guard is the answer to the question §4 says the whole project exists to
answer: a fused score cannot tell a sensor failure from the weather it mimics,
because both are statistically extreme. The guard asks a different question --
*is this excursion physically plausible?* -- and reduces the score when the
answer is yes.

**The damping law is a promise, not a formula.** `F* = F · (1 - lambda*G)` with
`G` and `lambda` both in `[0, 1]` can only ever move a score **down**. §10.4's
channel contract already leans on that promise: `base.py` says an out-of-range
channel score "breaks the guard's multiplicative gate (§11.2 promises the guard
only ever *reduces* a score, which requires a bounded multiplicand)". These tests
are where that promise is actually held to.
"""

from __future__ import annotations

import polars as pl
import pytest

from app.engine.guard import (
    ExtremeEventGuard,
    coherence_intact,
    combine_terms,
    corroboration,
    damp,
    rate_plausibility,
    structured_persistence,
)


def test_a_gate_of_zero_leaves_every_score_untouched() -> None:
    """No evidence of real weather means no protection, at any lambda."""
    fused = pl.Series("fused", [0.0, 0.25, 0.5, 0.75, 1.0])
    gate = pl.Series("gate", [0.0] * 5)

    damped = damp(fused, gate, lam=1.0)

    assert damped.to_list() == fused.to_list()


def test_a_full_gate_at_full_lambda_drives_the_score_to_zero() -> None:
    """The strongest possible protection is total: `F* = F * (1 - 1*1)`."""
    fused = pl.Series("fused", [0.2, 0.9, 1.0])
    gate = pl.Series("gate", [1.0, 1.0, 1.0])

    damped = damp(fused, gate, lam=1.0)

    assert damped.to_list() == [0.0, 0.0, 0.0]


def test_the_damped_score_never_exceeds_the_score_it_damps() -> None:
    """§11.2's promise, over a grid of every combination that can occur."""
    scores = [0.0, 0.1, 0.5, 0.9, 1.0]
    gates = [0.0, 0.3, 0.7, 1.0]
    lambdas = [0.0, 0.25, 0.6, 1.0]

    for lam in lambdas:
        fused = pl.Series("fused", [score for score in scores for _ in gates])
        gate = pl.Series("gate", [gate for _ in scores for gate in gates])

        damped = damp(fused, gate, lam=lam)

        for damped_value, fused_value in zip(damped.to_list(), fused.to_list(), strict=True):
            assert damped_value is not None
            assert 0.0 <= damped_value <= fused_value


def test_an_unscored_row_stays_unscored() -> None:
    """A row no channel scored has nothing to damp, and the guard invents nothing."""
    fused = pl.Series("fused", [None, 0.8], dtype=pl.Float64)
    gate = pl.Series("gate", [1.0, 0.0])

    damped = damp(fused, gate, lam=1.0)

    assert damped.to_list() == [None, 0.8]


def test_a_row_the_guard_could_not_judge_is_not_protected() -> None:
    """A null gate means "no opinion", which must not be read as "real weather".

    The conservative direction: an unjudged row keeps its full anomaly score, so
    a guard that goes silent fails towards alarming rather than towards silence.
    """
    fused = pl.Series("fused", [0.8, 0.8])
    gate = pl.Series("gate", [None, 1.0], dtype=pl.Float64)

    damped = damp(fused, gate, lam=1.0)

    assert damped.to_list() == [0.8, 0.0]


# ---------------------------------------------------------------------------
# §11.2 term 2 -- bounded rate of change
# ---------------------------------------------------------------------------
#
# "Real weather moves fast; it does not teleport." The scale is that station's
# own clean 99.9th percentile of each |delta|, which is the scale §10.4 already
# normalises against, so "at the scale" means the same thing in both places.


def _deltas(**columns: list[float | None]) -> pl.DataFrame:
    """A frame carrying only the first differences the rate term reads."""
    return pl.DataFrame(
        {f"{name}_diff_1h": pl.Series(values, dtype=pl.Float64) for name, values in columns.items()}
    )


SCALES = {"temperature": 2.0, "pressure": 1.0, "humidity": 10.0, "vapour_pressure": 1.0}


def test_a_motionless_row_is_entirely_plausible() -> None:
    """Nothing moved, so nothing about the movement is implausible."""
    frame = _deltas(temperature=[0.0], pressure=[0.0], humidity=[0.0], vapour_pressure=[0.0])

    assert rate_plausibility(frame, scales=SCALES).to_list() == [1.0]


def test_a_change_at_the_clean_percentile_reads_one_half() -> None:
    """The anchoring `saturate` gives every scale in this engine (§10.4)."""
    frame = _deltas(temperature=[2.0], pressure=[0.0], humidity=[0.0], vapour_pressure=[0.0])

    plausibility = rate_plausibility(frame, scales=SCALES).to_list()

    assert plausibility[0] == pytest.approx(0.5)


def test_a_teleporting_variable_is_implausible_however_calm_the_others_are() -> None:
    """The term takes the worst variable, not the average.

    One variable moving impossibly is what makes an excursion impossible. Averaging
    would let three calm variables vote a teleport back into plausibility, which is
    exactly the sensor fault the guard must never protect.
    """
    frame = _deltas(temperature=[200.0], pressure=[0.0], humidity=[0.0], vapour_pressure=[0.0])

    plausibility = rate_plausibility(frame, scales=SCALES).to_list()

    assert plausibility[0] is not None
    assert plausibility[0] < 0.05


def test_a_variable_with_no_difference_yet_does_not_vote() -> None:
    """A warm-up row has no first difference; the others still speak."""
    frame = _deltas(temperature=[None], pressure=[0.0], humidity=[0.0], vapour_pressure=[0.0])

    assert rate_plausibility(frame, scales=SCALES).to_list() == [1.0]


def test_a_row_with_no_differences_at_all_is_unjudged() -> None:
    """The guard says `None` rather than guessing, and `damp` then protects nothing."""
    frame = _deltas(temperature=[None], pressure=[None], humidity=[None], vapour_pressure=[None])

    assert rate_plausibility(frame, scales=SCALES).to_list() == [None]


def test_the_sign_of_the_change_does_not_matter() -> None:
    """A fall and a rise of the same size are equally plausible."""
    frame = _deltas(
        temperature=[3.0, -3.0],
        pressure=[0.0, 0.0],
        humidity=[0.0, 0.0],
        vapour_pressure=[0.0, 0.0],
    )

    plausibility = rate_plausibility(frame, scales=SCALES).to_list()

    assert plausibility[0] == pytest.approx(plausibility[1])


# ---------------------------------------------------------------------------
# §11.2 term 3 -- thermodynamic coherence intact (the decisive term)
# ---------------------------------------------------------------------------
#
# §11.2 names three things: "`Delta e` small or smoothly varying, `Td <= T`
# holds, `Td` evolving continuously". The term is built from those quantities
# rather than by inverting Channel D's composite score, so that §11.3's narrative
# can quote the physical fact that earned the protection. Note the **or** in the
# first clause: a front can move `e` a long way every hour and still be perfectly
# coherent, provided it does so smoothly. That is a max, not a min.

COHERENCE_SCALES = {
    "vapour_pressure_change": 1.0,
    "vapour_pressure_curvature": 0.5,
    "dew_point_curvature": 0.5,
}


def _air(
    *,
    humidity: list[float | None],
    vapour_pressure: list[float | None],
    dew_point: list[float | None],
) -> pl.DataFrame:
    """A frame carrying exactly the columns the coherence term reads."""
    return pl.DataFrame(
        {
            "humidity": pl.Series(humidity, dtype=pl.Float64),
            "vapour_pressure": pl.Series(vapour_pressure, dtype=pl.Float64),
            "dew_point": pl.Series(dew_point, dtype=pl.Float64),
        }
    )


def test_supersaturation_withdraws_protection_completely() -> None:
    """`Td <= T` is physics, not a tendency. Above saturation nothing is protected.

    This is the hard violation §10.4 names, and in this engine it is visible only
    in raw `humidity` -- `add_derived` clamps the `dew_point` column to `T`, so a
    term written against the derived column could never fire (see
    `tests/unit/channels/test_coherence.py`).
    """
    frame = _air(
        humidity=[100.5, 100.5, 100.5],
        vapour_pressure=[10.0, 10.0, 10.0],
        dew_point=[9.0, 9.0, 9.0],
    )

    assert coherence_intact(frame, scales=COHERENCE_SCALES).to_list() == [0.0, 0.0, 0.0]


def test_a_steady_coherent_air_mass_is_fully_protected() -> None:
    """Nothing moving incoherently means nothing to withhold protection for."""
    frame = _air(
        humidity=[60.0] * 4,
        vapour_pressure=[10.0] * 4,
        dew_point=[9.0] * 4,
    )

    plausibility = coherence_intact(frame, scales=COHERENCE_SCALES).to_list()

    assert plausibility[-1] == pytest.approx(1.0)


def test_a_large_but_smooth_change_in_vapour_pressure_stays_coherent() -> None:
    """§11.2's "small **or** smoothly varying" -- a front, not a fault.

    `e` climbs by a large step every hour, far beyond the clean change scale, but
    at a constant rate, so its curvature is zero. The clause is a disjunction and
    the smooth half of it carries the row.
    """
    frame = _air(
        humidity=[60.0] * 5,
        vapour_pressure=[10.0, 14.0, 18.0, 22.0, 26.0],
        dew_point=[9.0, 9.5, 10.0, 10.5, 11.0],
    )

    plausibility = coherence_intact(frame, scales=COHERENCE_SCALES).to_list()

    assert plausibility[-1] == pytest.approx(1.0)


def test_a_vapour_pressure_jump_that_is_neither_small_nor_smooth_loses_protection() -> None:
    """A step in `e` -- large change and large curvature at once."""
    frame = _air(
        humidity=[60.0] * 5,
        vapour_pressure=[10.0, 10.0, 10.0, 40.0, 40.0],
        dew_point=[9.0, 9.0, 9.0, 9.0, 9.0],
    )

    plausibility = coherence_intact(frame, scales=COHERENCE_SCALES).to_list()

    assert plausibility[3] is not None
    assert plausibility[3] < 0.1


def test_a_discontinuous_dew_point_loses_protection() -> None:
    """`Td` teleports while `e` and `RH` look ordinary."""
    frame = _air(
        humidity=[60.0] * 5,
        vapour_pressure=[10.0] * 5,
        dew_point=[9.0, 9.0, 9.0, 25.0, 25.0],
    )

    plausibility = coherence_intact(frame, scales=COHERENCE_SCALES).to_list()

    assert plausibility[3] is not None
    assert plausibility[3] < 0.1


def test_the_opening_rows_have_no_curvature_and_are_unjudged() -> None:
    """A second difference needs three rows. Before that the term says nothing."""
    frame = _air(
        humidity=[60.0, 60.0, 60.0],
        vapour_pressure=[10.0, 10.0, 10.0],
        dew_point=[9.0, 9.0, 9.0],
    )

    plausibility = coherence_intact(frame, scales=COHERENCE_SCALES).to_list()

    assert plausibility[0] is None
    assert plausibility[2] is not None


def test_a_missing_humidity_does_not_by_itself_withdraw_protection() -> None:
    """Absent `RH` is not evidence of supersaturation; the other clauses still vote."""
    frame = _air(
        humidity=[None] * 4,
        vapour_pressure=[10.0] * 4,
        dew_point=[9.0] * 4,
    )

    plausibility = coherence_intact(frame, scales=COHERENCE_SCALES).to_list()

    assert plausibility[-1] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# §11.2 term 1 -- persistence with structure
# ---------------------------------------------------------------------------
#
# "The excursion lasts >= N intervals and its trajectory is smooth (bounded
# second difference), rather than a single sample returning to baseline." Both
# halves are required: a long run that jumps around is not a trajectory, and a
# smooth single sample is not an excursion.

CURVATURE_SCALES = {"temperature": 1.0, "pressure": 0.5, "humidity": 5.0, "vapour_pressure": 0.5}
MINIMUM_HOURS = 4


DEVIATION_SCALES = {
    "temperature": 2.0,
    "pressure": 1.0,
    "humidity": 10.0,
    "vapour_pressure": 1.0,
}


def _excursion(
    runs: list[int | None],
    temperature: list[float | None],
    median: float = 20.0,
) -> pl.DataFrame:
    """One variable's run state, the values behind it, and the median they deviate from."""
    rows = len(runs)
    frame = {
        "temperature_same_sign_run_24h": pl.Series(runs, dtype=pl.Int64),
        "temperature": pl.Series(temperature, dtype=pl.Float64),
        "temperature_rollmedian_24h": pl.Series([median] * rows, dtype=pl.Float64),
    }
    for name in ("pressure", "humidity", "vapour_pressure"):
        frame[f"{name}_same_sign_run_24h"] = pl.Series([1] * rows, dtype=pl.Int64)
        frame[name] = pl.Series([0.0] * rows, dtype=pl.Float64)
        frame[f"{name}_rollmedian_24h"] = pl.Series([0.0] * rows, dtype=pl.Float64)
    return pl.DataFrame(frame)


def test_a_sustained_smooth_excursion_is_protected() -> None:
    """A heatwave: the temperature stays above its median for hours, smoothly."""
    frame = _excursion(
        runs=[1, 2, 3, 4, 5, 6, 7, 8],
        temperature=[20.0, 21.0, 22.0, 23.0, 24.0, 25.0, 26.0, 27.0],
    )

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    assert persistence[-1] is not None
    assert persistence[-1] > 0.6


def test_a_single_sample_returning_to_baseline_is_not_an_excursion() -> None:
    """§11.2's named counterexample -- the spike a guard must never protect."""
    frame = _excursion(
        runs=[1, 1, 1, 1, 1, 1],
        temperature=[20.0, 20.0, 20.0, 60.0, 20.0, 20.0],
    )

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    assert persistence[3] is not None
    assert persistence[3] < 0.1


def test_a_run_at_the_required_length_reads_one_half() -> None:
    """`minimum_hours` is the scale, so it anchors the term the way §10.4 anchors its own."""
    frame = _excursion(
        runs=[1, 2, 3, 4],
        temperature=[20.0, 21.0, 22.0, 23.0],
    )

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    assert persistence[-1] == pytest.approx(0.5)


def test_a_long_but_jagged_run_is_not_a_trajectory() -> None:
    """Smoothness gates duration: a sawtooth lasting all day is still not weather."""
    frame = _excursion(
        runs=[1, 2, 3, 4, 5, 6, 7, 8],
        temperature=[20.0, 30.0, 20.0, 30.0, 20.0, 30.0, 20.0, 30.0],
    )

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    assert persistence[-1] is not None
    assert persistence[-1] < 0.1


def test_the_longest_running_variable_carries_the_excursion() -> None:
    """The excursion is in whichever variable is excursing, not in all of them."""
    frame = _excursion(
        runs=[1, 2, 3, 4, 5, 6],
        temperature=[20.0, 20.5, 21.0, 21.5, 22.0, 22.5],
    )

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    # every other variable holds a run of 1 throughout; temperature still carries it
    assert persistence[-1] is not None
    assert persistence[-1] > 0.5


def test_an_opening_row_with_no_curvature_is_unjudged() -> None:
    """A second difference needs three rows, as it does for the coherence term."""
    frame = _excursion(runs=[1, 2, 3], temperature=[20.0, 21.0, 22.0])

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    assert persistence[0] is None


# ---------------------------------------------------------------------------
# §11.2 term 4 -- cross-variable corroboration
# ---------------------------------------------------------------------------
#
# "The co-movement matches a known physical signature." §11.2 names three, and
# they are the three tested here. Partial matches earn partial credit: real
# weather rarely matches a textbook signature on every variable at once, and a
# term that only ever returned 0 or 1 would make the gate a step function.


def _signature(
    *,
    delta_temperature: float,
    delta_pressure: float,
    delta_humidity: float,
    delta_vapour_pressure: float = 0.0,
    temperature_climatology_z: float = 0.0,
    humidity_climatology_z: float = 0.0,
) -> pl.DataFrame:
    """One row carrying exactly the columns the corroboration term reads."""
    return pl.DataFrame(
        {
            "temperature_diff_1h": pl.Series([delta_temperature], dtype=pl.Float64),
            "pressure_diff_1h": pl.Series([delta_pressure], dtype=pl.Float64),
            "humidity_diff_1h": pl.Series([delta_humidity], dtype=pl.Float64),
            "vapour_pressure_diff_1h": pl.Series([delta_vapour_pressure], dtype=pl.Float64),
            "temperature_climatology_z": pl.Series([temperature_climatology_z], dtype=pl.Float64),
            "humidity_climatology_z": pl.Series([humidity_climatology_z], dtype=pl.Float64),
        }
    )


def test_a_convective_downburst_is_fully_corroborated() -> None:
    """§11.2's first signature: T drops, P jumps, RH jumps."""
    frame = _signature(delta_temperature=-6.0, delta_pressure=2.0, delta_humidity=25.0)

    assert corroboration(frame, scales=COHERENCE_SCALES).to_list() == [1.0]


def test_a_cyclone_approach_is_fully_corroborated() -> None:
    """§11.2's third signature: P falls, RH rises, T falls."""
    frame = _signature(delta_temperature=-2.0, delta_pressure=-3.0, delta_humidity=8.0)

    assert corroboration(frame, scales=COHERENCE_SCALES).to_list() == [1.0]


def test_a_heatwave_is_fully_corroborated() -> None:
    """§11.2's second signature: T high, RH low, `e` steady, P steady."""
    frame = _signature(
        delta_temperature=0.2,
        delta_pressure=0.05,
        delta_humidity=-1.0,
        delta_vapour_pressure=0.0,
        temperature_climatology_z=3.0,
        humidity_climatology_z=-2.0,
    )

    assert corroboration(frame, scales=COHERENCE_SCALES).to_list() == [1.0]


def test_a_co_movement_matching_nothing_is_not_corroborated() -> None:
    """T up, P up, RH up at once matches no signature §11.2 names."""
    frame = _signature(delta_temperature=8.0, delta_pressure=4.0, delta_humidity=30.0)

    value = corroboration(frame, scales=COHERENCE_SCALES).to_list()[0]

    assert value is not None
    assert value < 0.7


def test_the_best_matching_signature_decides() -> None:
    """Any one known signature corroborates; they are alternatives, not requirements."""
    downburst = _signature(delta_temperature=-6.0, delta_pressure=2.0, delta_humidity=25.0)

    assert corroboration(downburst, scales=COHERENCE_SCALES).to_list() == [1.0]


def test_a_row_with_no_differences_is_unjudged() -> None:
    """Nothing to corroborate against."""
    frame = pl.DataFrame(
        {
            "temperature_diff_1h": pl.Series([None], dtype=pl.Float64),
            "pressure_diff_1h": pl.Series([None], dtype=pl.Float64),
            "humidity_diff_1h": pl.Series([None], dtype=pl.Float64),
            "vapour_pressure_diff_1h": pl.Series([None], dtype=pl.Float64),
            "temperature_climatology_z": pl.Series([None], dtype=pl.Float64),
            "humidity_climatology_z": pl.Series([None], dtype=pl.Float64),
        }
    )

    assert corroboration(frame, scales=COHERENCE_SCALES).to_list() == [None]


# ---------------------------------------------------------------------------
# The gate itself -- how §11.2's terms combine
# ---------------------------------------------------------------------------
#
# `G = C * M`, where `C` is the coherence term and `M` the mean of the other
# three. §11.2 calls coherence "the decisive term", and multiplying by it is what
# makes decisive structural rather than aspirational: an incoherent excursion
# earns no protection however smooth, however persistent, however textbook its
# co-movement looks. That is exactly the sensor fault this guard must never
# protect, and a weighted sum would let three agreeable terms outvote physics.


def _series(*values: float | None) -> pl.Series:
    return pl.Series(list(values), dtype=pl.Float64)


def test_a_perfectly_plausible_row_is_fully_gated() -> None:
    gate = combine_terms(
        coherence=_series(1.0),
        persistence=_series(1.0),
        rate=_series(1.0),
        corroboration=_series(1.0),
    )

    assert gate.to_list() == [1.0]


def test_incoherence_withdraws_all_protection_whatever_the_other_terms_say() -> None:
    """The decisive term, made structural by multiplication."""
    gate = combine_terms(
        coherence=_series(0.0),
        persistence=_series(1.0),
        rate=_series(1.0),
        corroboration=_series(1.0),
    )

    assert gate.to_list() == [0.0]


def test_the_other_three_terms_average_rather_than_gate() -> None:
    """§11.2 lists them as contributors -- "G rises with" -- not as requirements."""
    gate = combine_terms(
        coherence=_series(1.0),
        persistence=_series(1.0),
        rate=_series(1.0),
        corroboration=_series(0.0),
    )

    assert gate.to_list() == [pytest.approx(2.0 / 3.0)]


def test_a_contributing_term_with_nothing_to_say_abstains() -> None:
    """A null contributor is averaged over the rest, not counted as zero."""
    gate = combine_terms(
        coherence=_series(1.0),
        persistence=_series(1.0),
        rate=_series(1.0),
        corroboration=_series(None),
    )

    assert gate.to_list() == [pytest.approx(1.0)]


def test_an_unknown_coherence_makes_the_whole_gate_unknown() -> None:
    """The decisive term cannot abstain; `damp` then protects nothing."""
    gate = combine_terms(
        coherence=_series(None),
        persistence=_series(1.0),
        rate=_series(1.0),
        corroboration=_series(1.0),
    )

    assert gate.to_list() == [None]


def test_a_row_with_no_contributing_terms_at_all_is_unknown() -> None:
    gate = combine_terms(
        coherence=_series(1.0),
        persistence=_series(None),
        rate=_series(None),
        corroboration=_series(None),
    )

    assert gate.to_list() == [None]


def test_the_gate_stays_inside_the_unit_interval() -> None:
    """The bound `damp` relies on, over every combination of term values."""
    levels = [0.0, 0.25, 0.5, 0.75, 1.0]
    rows = [(c, p, r, x) for c in levels for p in levels for r in levels for x in levels]

    gate = combine_terms(
        coherence=_series(*[row[0] for row in rows]),
        persistence=_series(*[row[1] for row in rows]),
        rate=_series(*[row[2] for row in rows]),
        corroboration=_series(*[row[3] for row in rows]),
    )

    for value in gate.to_list():
        assert value is not None
        assert 0.0 <= value <= 1.0


def test_a_guard_scored_before_it_is_fitted_is_an_error() -> None:
    """Every scale is per-station and must come from clean data (§10.4's rule)."""
    guard = ExtremeEventGuard()

    with pytest.raises(RuntimeError, match="fitted"):
        guard.gate(pl.DataFrame({"temperature": pl.Series([1.0], dtype=pl.Float64)}))


def test_calm_weather_is_not_an_excursion_to_protect() -> None:
    """The defect the first benchmark exposed, as a test.

    §11.2 says "**the excursion** lasts >= N intervals" -- it presupposes that there
    is one. A station sitting on its own trailing median, perfectly smooth and
    perfectly slow, is maximally *plausible* and has nothing whatever to protect.
    Scoring it high made the gate near-constant across every row, and a near-constant
    multiplicative damping followed by a re-chosen threshold is arithmetically a
    no-op: it was why the guard's first measured `lambda` came out at zero.
    """
    frame = _excursion(
        runs=[1, 2, 3, 4, 5, 6, 7, 8],
        temperature=[20.0] * 8,
        median=20.0,
    )

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    assert persistence[-1] is not None
    assert persistence[-1] < 0.05


def test_a_large_smooth_sustained_excursion_is_what_gets_protected() -> None:
    """A heatwave: far from the median, lasting, and smooth. All three, or nothing."""
    frame = _excursion(
        runs=[1, 2, 3, 4, 5, 6, 7, 8],
        temperature=[26.0, 27.0, 28.0, 29.0, 30.0, 31.0, 32.0, 33.0],
        median=20.0,
    )

    persistence = structured_persistence(
        frame,
        minimum_hours=MINIMUM_HOURS,
        curvature_scales=CURVATURE_SCALES,
        deviation_scales=DEVIATION_SCALES,
    ).to_list()

    assert persistence[-1] is not None
    assert persistence[-1] > 0.6


def test_an_excursion_needs_a_median_to_deviate_from() -> None:
    """Raised rather than skipped: a missing median would silently mean "no excursion"."""
    frame = _excursion(runs=[1, 2, 3, 4], temperature=[26.0, 27.0, 28.0, 29.0]).drop(
        "temperature_rollmedian_24h"
    )

    with pytest.raises(ValueError, match="rollmedian"):
        structured_persistence(
            frame,
            minimum_hours=MINIMUM_HOURS,
            curvature_scales=CURVATURE_SCALES,
            deviation_scales=DEVIATION_SCALES,
        )
