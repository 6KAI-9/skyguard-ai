"""The training runner writes the model that was measured — or it is worthless.

P7 splits `fit` from `score` across a process boundary for the first time. The
benchmarks fit in-process and score immediately, so what they measure and what
they report are necessarily the same object. A service loads a bundle that was
fitted somewhere else, at some other time, and nothing about the API's shape
would reveal that the two had diverged.

So this file asserts the one property that makes every number in
`benchmarks/results/` still true of the running system: **the bundle's channels
score exactly as `bench_channels`' own fit does.** Not approximately — exactly.
A tolerance here is a tolerance on whether the published metrics describe the
deployed detector.

The way this goes wrong is not exotic, which is why it is pinned before the
runner exists rather than after it drifts. `bench_channels` fits on
`data/raw/` — the un-injected record — deliberately and for a reason its own
docstring spells out: the clean rows of an injected suite still have rolling
windows spanning their injected neighbours, so a reference fitted there is
quietly shifted by the very faults it exists to reveal. A runner written from
the roadmap rather than from that file would reach for the suite's clean rows,
produce a plausible bundle, pass every type check, and serve a detector nobody
has ever measured. This test fails in exactly that case.

Marked `slow` because it fits five channels over a four-year hourly record. One
station is enough: the property is about *how* the fit is sourced, and a second
station tests the loop, not the rule.
"""

from __future__ import annotations

import json
from pathlib import Path

import bench_calibration
import bench_channels
import bench_guard
import numpy as np
import polars as pl
import pytest
import train_bundle

from app.engine.calibration import IsotonicCalibrator, time_blocks
from app.engine.fusion import LearnedFusion
from app.engine.simulator.generator import generate_series
from app.eval.baselines import select_threshold
from app.eval.guard_tuning import tune_lambda
from app.eval.harness import load_holdout, on_regular_hourly_grid
from app.schemas.common import EvidenceChannel
from app.services.registry import load_bundle

#: The station every other integration test in this repo reaches for first. Its
#: record is complete, which keeps this test about the fit rather than about the
#: gap-reindexing path `features_for` handles.
STATION = "AWS-001"

#: Fixes the synthetic record the seal-mismatch test builds; that test needs a
#: station whose scales it may tamper with, which rules out the real ones.
SEED = 7

_REPO_ROOT = Path(__file__).resolve().parents[3]
RAW_DIR = _REPO_ROOT / "data" / "raw"
SCENARIOS_DIR = _REPO_ROOT / "benchmarks" / "scenarios"

#: Two stations, because the supervised layer is fitted on **pooled** `val` rows
#: (ADR-0030) and a single station cannot tell pooling apart from per-station
#: fitting. Two is the smallest number that can.
FUSION_STATIONS = ["AWS-001", "AWS-002"]


@pytest.mark.slow
def test_the_bundle_scores_exactly_as_the_benchmarks_own_fit_does(tmp_path: Path) -> None:
    """Fit twice — once the benchmark's way, once through the runner — and compare.

    Fails if the runner fits on anything other than the un-injected record, uses
    a different channel set, seeds a stochastic channel differently, or loses
    fitted state on the way through the bundle. Each of those produces a working
    system that is not the measured one.
    """
    scored_frame = bench_channels.features_for(RAW_DIR / f"{STATION}.parquet")

    reference = bench_channels.fit_channels(RAW_DIR, [STATION])
    expected = {
        spec.name: reference[spec.name][STATION].score(scored_frame).score.to_list()
        for spec in bench_channels.CHANNELS
    }

    exit_code = train_bundle.main(
        ["--raw", str(RAW_DIR), "--stations", STATION, "--out", str(tmp_path)]
    )
    assert exit_code == 0

    bundle = load_bundle(tmp_path)
    served = {
        channel.channel.value: channel.score(scored_frame).score.to_list()
        for channel in bundle.stations[STATION]
    }

    assert set(served) == {EvidenceChannel(spec.name).value for spec in bench_channels.CHANNELS}
    for spec in bench_channels.CHANNELS:
        key = EvidenceChannel(spec.name).value
        assert served[key] == expected[spec.name], f"{spec.name} does not match the benchmark's fit"


def test_the_bundle_carries_each_stations_clean_record_as_history(tmp_path: Path) -> None:
    """A live window seeds its climatology reference from this record.

    The benchmark scored each station's whole record, so its climatology
    reference rests on years of earlier readings. The history must be that same
    record on the same complete grid -- anything shorter, or reindexed
    differently, is a reference the benchmark never had.
    """
    exit_code = train_bundle.main(
        ["--raw", str(RAW_DIR), "--stations", STATION, "--out", str(tmp_path)]
    )
    assert exit_code == 0

    bundle = load_bundle(tmp_path)
    expected = on_regular_hourly_grid(pl.read_parquet(RAW_DIR / f"{STATION}.parquet")).select(
        "time", "temperature", "pressure", "humidity"
    )
    assert bundle.histories[STATION].equals(expected)


@pytest.mark.slow
def test_the_supervised_layer_is_fitted_on_pooled_val_labels(tmp_path: Path) -> None:
    """The fusion, the calibrator and the threshold come from `val` — and only `val`.

    Three separate rules meet at this one call, and each has been paid for
    elsewhere in this project:

    * the channels' normalising references come from the **clean record**, but
      the supervised layer cannot — it needs labels, and the clean record has
      none. It fits on `val` (ADR-0030);
    * it fits on `val` **pooled across stations**, which is why this test uses
      two. A per-station fusion would be a different model with the same name;
    * the operating threshold is chosen on `val` and never on `test`, because
      §9.3 seals `test` precisely so a threshold cannot be tuned against it
      (ADR-0018 §1). A runner that picked its threshold on the suite it scores
      would report a number that cannot be reproduced by anyone who did not
      also peek.

    The assertion is equality against the same construction done here by hand —
    the same reason the previous test compares against `bench_channels` rather
    than against a remembered value.
    """
    exit_code = train_bundle.main(
        [
            "--raw",
            str(RAW_DIR),
            "--scenarios",
            str(SCENARIOS_DIR),
            "--stations",
            *FUSION_STATIONS,
            "--out",
            str(tmp_path),
        ]
    )
    assert exit_code == 0

    bundle = load_bundle(tmp_path)
    assert bundle.fusion is not None, "a bundle without a fusion cannot produce a verdict"
    assert bundle.calibrator is not None, "§11.1 forbids calling a raw score a probability"

    fitted = bench_channels.fit_channels(RAW_DIR, FUSION_STATIONS)
    scores, truths, _labels, _times = bench_channels.score_suite(
        SCENARIOS_DIR / "val", FUSION_STATIONS, fitted
    )
    # Built in `bench_guard.ALL_CHANNELS` order, which is the enum's declaration
    # order and therefore the column order the shipping fusion is fitted in. A
    # different order would fit the same model on the same data and still be
    # entitled to differ in the last bits, which is not something an exact
    # comparison should have to survive.
    per_channel = {
        channel: pl.concat(scores[channel.value]) for channel in bench_guard.ALL_CHANNELS
    }
    truth = pl.concat(truths)

    reference = LearnedFusion(channels=bench_guard.ALL_CHANNELS)
    reference.fit(per_channel, truth)

    assert bundle.fusion.coefficients == reference.coefficients
    assert bundle.fusion.intercept == reference.intercept

    expected_threshold = select_threshold(reference.score(per_channel), truth)
    assert bundle.threshold == expected_threshold


@pytest.mark.slow
def test_the_guard_ships_at_the_ungated_operating_point(tmp_path: Path) -> None:
    """`lambda` is tuned on `val` at the threshold chosen *before* damping (ADR-0032).

    The ordering is the whole point and it is easy to get backwards. The guard is
    a correction applied **at** an operating point, not a different detector, so
    re-choosing the threshold after damping would let the detector simply undo
    the guard — `bench_guard` proved that: re-optimising F1 after damping lowers
    the bar until everything the guard unflagged is flagged again, and `lambda`
    comes out at zero.

    A bundle that stored a post-damping threshold would therefore ship a guard
    that does nothing, while every log line still said it was on.
    """
    exit_code = train_bundle.main(
        [
            "--raw",
            str(RAW_DIR),
            "--scenarios",
            str(SCENARIOS_DIR),
            "--stations",
            *FUSION_STATIONS,
            "--out",
            str(tmp_path),
        ]
    )
    assert exit_code == 0

    bundle = load_bundle(tmp_path)
    assert bundle.guards.keys() == set(FUSION_STATIONS), "the guard is fitted per station"

    fitted = bench_channels.fit_channels(RAW_DIR, FUSION_STATIONS)
    guards = bench_guard.fit_guards(RAW_DIR, FUSION_STATIONS)
    val = bench_guard.score_suite(SCENARIOS_DIR / "val", FUSION_STATIONS, fitted, guards)
    val_fused, _ = bench_guard.fuse("learned", val, val)

    holdout = load_holdout(SCENARIOS_DIR / "val")
    choice = tune_lambda(
        val_fused,
        val.gates,
        val.truths,
        val.times,
        [holdout.get(station, []) for station in FUSION_STATIONS],
    )

    assert bundle.guard_lambda == choice.lam
    assert bundle.threshold == choice.threshold, (
        "the shipped threshold must be the ungated one the lambda search held fixed"
    )


@pytest.mark.slow
def test_the_bundle_carries_four_commensurable_scales_that_match_the_seal(tmp_path: Path) -> None:
    """`sigma_r` per variable, plus vapour pressure, all from the sealed estimator.

    §12.1's tree and §12.2's attribution both take `scales` as an *input* — a
    per-variable change scale they divide by and compare against shared cut
    points (`3.0` for "large", `1.0` for "~0"). Shared cut points only mean
    anything if the four scales are commensurable, so all four must come from
    the same estimator.

    Three of them already exist and are **frozen**: the sealed suites are
    parameterised by them, `--reseal` must never be passed again, and a benchmark
    has been measured against them repeatedly. So the runner recomputes them with
    `seasonal_persistence_scale` — ADR-0017's estimator, the one the suites were
    built with — and **asserts they reproduce the seal**, rather than taking them
    on trust or inventing a fourth by a different route.

    The fourth, for vapour pressure, has no frozen value because FaultLab never
    injects into a derived variable. It is derived here by the same estimator on
    the same clean record, which is what makes it comparable to the other three.
    Attribution has had no caller until now, so this is the first time anything
    has had to answer where that scale comes from.
    """
    exit_code = train_bundle.main(
        [
            "--raw",
            str(RAW_DIR),
            "--scenarios",
            str(SCENARIOS_DIR),
            "--stations",
            *FUSION_STATIONS,
            "--out",
            str(tmp_path),
        ]
    )
    assert exit_code == 0

    bundle = load_bundle(tmp_path)
    frozen = {
        entry["station_id"]: entry["sigma_r"]
        for entry in json.loads(
            (SCENARIOS_DIR / "val" / "MANIFEST.json").read_text(encoding="utf-8")
        )["stations"]
    }

    for station in FUSION_STATIONS:
        scales = bundle.scales[station]
        assert set(scales) == {"temperature", "pressure", "humidity", "vapour_pressure"}
        assert all(value > 0.0 for value in scales.values())
        for variable, sealed in frozen[station].items():
            assert scales[variable] == sealed, (
                f"{station}/{variable} does not reproduce the sealed sigma_r"
            )


@pytest.mark.slow
def test_the_bundle_carries_everything_the_corrector_needs(tmp_path: Path) -> None:
    """§13's corrector is fitted state too, and the service refuses without it.

    Three things have to travel in the bundle or `infer` cannot run: the
    regression per station per variable, fitted on the clean record; the
    ensemble's inverse-MSE weights and residual interval; and §13.2's
    per-variable gate thresholds. None of the three is fitted by `correct`
    itself — ADR-0042 decision 3 and ADR-0043 decision 7 put them all upstream,
    derived on `val` by the masked-probe protocol.

    Asserted here rather than left to the service's own tests because a bundle
    that silently lacked them would make every row a refusal, and a refusal is a
    legitimate answer — so nothing downstream would look broken.
    """
    exit_code = train_bundle.main(
        [
            "--raw",
            str(RAW_DIR),
            "--scenarios",
            str(SCENARIOS_DIR),
            "--stations",
            *FUSION_STATIONS,
            "--out",
            str(tmp_path),
        ]
    )
    assert exit_code == 0

    bundle = load_bundle(tmp_path)
    variables = ("temperature", "pressure", "humidity")

    assert bundle.multivariate.keys() == set(FUSION_STATIONS)
    for station in FUSION_STATIONS:
        assert set(bundle.multivariate[station]) == set(variables)

    # Network-wide, not per station: `bench_correction` pools the probes across
    # stations, so deriving these per station would be a different protocol.
    assert set(bundle.correction) == set(variables)
    for variable in variables:
        entry = bundle.correction[variable]
        assert set(entry["weights"]) == {"temporal", "local", "multivariate"}
        assert len(entry["residual_quantiles"]) == 2
        assert entry["residual_quantiles"][0] <= entry["residual_quantiles"][1]
        assert "tau_spread" in entry
        assert "tau_width" in entry


def test_a_physically_inadmissible_humidity_does_not_stop_the_build(tmp_path: Path) -> None:
    """One impossible reading in a four-year record must not fail the whole fit.

    Two of the nine vendored stations carry a single relative humidity of exactly
    zero. `physics.vapour_pressure` refuses it — correctly, because §10.1 says an
    RH of exactly zero does not occur at the surface and classes it as *suspect*
    rather than valid — and that refusal took down `make train` at network scale
    while every test passed, because neither test station contains one.

    The reading is skipped rather than clamped or substituted. A value Layer-0
    would flag is not a value a clean-record scale should be fitted on, and
    inventing a plausible number in its place would quietly move `sigma_r`.
    """
    station = "AWS-001"
    frame = generate_series(station, days=90, seed=SEED)
    humidity = frame["humidity"].to_list()
    humidity[100] = 0.0
    frame.with_columns(pl.Series("humidity", humidity, dtype=pl.Float64)).write_parquet(
        tmp_path / f"{station}.parquet"
    )

    scales = train_bundle.scales_for(tmp_path, [station], frozen=None)

    assert scales[station]["vapour_pressure"] > 0.0


def test_it_refuses_to_build_when_a_scale_contradicts_the_seal(tmp_path: Path) -> None:
    """A recomputed scale that disagrees with the seal stops the build.

    The three frozen scales are the parameters every injected magnitude in every
    sealed suite was multiplied by. If recomputing them from the clean record no
    longer reproduces the manifest, then either the record or the estimator has
    moved, and a bundle built anyway would be a detector calibrated against
    magnitudes that no longer describe the suites it is measured on.

    Cheap to check and catastrophic to miss, so it refuses rather than warns —
    the same reasoning as ADR-0049's staleness guard.
    """
    station = "AWS-001"
    frame = generate_series(station, days=90, seed=SEED)
    frame.write_parquet(tmp_path / f"{station}.parquet")

    honest = train_bundle.scales_for(tmp_path, [station], frozen=None)
    tampered = {station: {**honest[station], "temperature": honest[station]["temperature"] * 2}}

    with pytest.raises(train_bundle.SealMismatchError, match="temperature"):
        train_bundle.scales_for(tmp_path, [station], frozen=tampered)


@pytest.mark.slow
def test_the_shipped_calibrator_is_the_cross_fitted_one(tmp_path: Path) -> None:
    """The calibrator that ships never saw the row it is calibrating (ADR-0034).

    `bench_calibration` fits two: a cross-fitted calibrator on out-of-fold `val`
    scores, and a naive in-sample one. The second exists **only** to measure how
    optimistic the first would have been, and it is the control, not the
    product. A runner that fitted the calibrator in-sample would be shipping the
    control — and would report probabilities that are confidently wrong in
    exactly the direction that flatters the demo.

    Asserted by inequality as well as equality: the two calibrators must differ
    here, or this test would pass for a bundle that shipped either one.
    """
    exit_code = train_bundle.main(
        [
            "--raw",
            str(RAW_DIR),
            "--scenarios",
            str(SCENARIOS_DIR),
            "--stations",
            *FUSION_STATIONS,
            "--out",
            str(tmp_path),
        ]
    )
    assert exit_code == 0
    bundle = load_bundle(tmp_path)
    assert bundle.calibrator is not None

    fitted = bench_channels.fit_channels(RAW_DIR, FUSION_STATIONS)
    guards = bench_guard.fit_guards(RAW_DIR, FUSION_STATIONS)
    val = bench_guard.score_suite(SCENARIOS_DIR / "val", FUSION_STATIONS, fitted, guards)
    pooled = {
        channel: pl.concat([station_scores[channel] for station_scores in val.scores])
        for channel in bench_guard.ALL_CHANNELS
    }
    truth = pl.concat(val.truths)
    blocks = np.concatenate([time_blocks(times, bench_calibration.FOLDS) for times in val.times])

    out_of_fold = bench_calibration.out_of_fold_scores("learned", pooled, truth, blocks)
    crossfit = IsotonicCalibrator()
    crossfit.fit(out_of_fold, truth)

    shipping = LearnedFusion(channels=bench_guard.ALL_CHANNELS)
    shipping.fit(pooled, truth)
    in_sample = IsotonicCalibrator()
    in_sample.fit(shipping.score(pooled), truth)

    probe = pl.Series("probe", [i / 100 for i in range(101)], dtype=pl.Float64)
    crossfit_curve = crossfit.transform(probe).to_list()
    in_sample_curve = in_sample.transform(probe).to_list()

    assert crossfit_curve != in_sample_curve, (
        "the two calibrators agree here, so this test cannot tell them apart"
    )
    assert bundle.calibrator.transform(probe).to_list() == crossfit_curve


def test_the_bundle_carries_each_stations_era5_reference(tmp_path: Path) -> None:
    """ADR-0088: serving joins the reference the benchmark scored against, unaltered."""
    exit_code = train_bundle.main(
        ["--raw", str(RAW_DIR), "--stations", STATION, "--out", str(tmp_path)]
    )
    assert exit_code == 0

    bundle = load_bundle(tmp_path)
    assert bundle.references[STATION].equals(bench_channels.reference_for(STATION))
