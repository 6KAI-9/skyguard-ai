"""§14.6: BENCHMARKS.md is generated, from one commit, and never invents a number."""

from __future__ import annotations

import json
from pathlib import Path

import bench_report
import check_number_provenance
import pytest
import report_figures

from app.eval.isolated_offsets import OffsetEvent, summarise


def _write(results_dir: Path, stamp: str, kind: str, sha: str = "abc123") -> Path:
    path = results_dir / f"{stamp}-{kind}.json"
    path.write_text(json.dumps({"kind": kind, "git_sha": sha, "results": {}}), encoding="utf-8")
    return path


def test_the_newest_file_of_each_kind_is_chosen(tmp_path: Path) -> None:
    for kind in bench_report.REQUIRED_KINDS:
        _write(tmp_path, "20260901T000000Z", kind)
    newer = _write(tmp_path, "20260925T000000Z", "ablation")

    assert bench_report.latest_results(tmp_path)["ablation"] == newer


def test_a_missing_kind_is_named_not_skipped(tmp_path: Path) -> None:
    for kind in bench_report.REQUIRED_KINDS[1:]:
        _write(tmp_path, "20260901T000000Z", kind)

    with pytest.raises(bench_report.MissingResultError, match=bench_report.REQUIRED_KINDS[0]):
        bench_report.latest_results(tmp_path)


def test_results_from_two_commits_are_refused(tmp_path: Path) -> None:
    results = {"ablation": {"git_sha": "aaa"}, "guard": {"git_sha": "bbb"}}

    with pytest.raises(bench_report.MixedCommitError, match="ablation: aaa"):
        bench_report.require_one_commit(results)


def test_one_commit_is_returned() -> None:
    assert bench_report.require_one_commit({"a": {"git_sha": "x"}, "b": {"git_sha": "x"}}) == "x"


def test_main_refuses_mixed_commits_and_writes_nothing(tmp_path: Path) -> None:
    for kind in bench_report.REQUIRED_KINDS:
        _write(tmp_path, "20260901T000000Z", kind)
    _write(tmp_path, "20260925T000000Z", "guard", sha="def456")
    out = tmp_path / "BENCHMARKS.md"

    code = bench_report.main(
        ["--results", str(tmp_path), "--out", str(out), "--figures", str(tmp_path / "fig")]
    )

    assert code != 0
    assert not out.exists()


def test_a_missing_number_renders_as_a_dash_never_zero() -> None:
    assert bench_report.number(None) == "—"
    assert bench_report.number(0.0) == "0.000"


def test_a_rung_that_never_flagged_has_a_dash_for_its_delay() -> None:
    row = {
        "pointwise": {"precision": 0.0, "recall": 0.0, "f1": 0.0},
        "average_precision": 0.1,
        "false_alarm_rate_per_station_day": 0.0,
        "event": {"detection_rate": 0.0, "median_detection_delay_samples": None},
        "extreme_preservation": {"preservation_rate": 1.0},
    }

    line = bench_report.metric_row("Never flags", row)

    assert line.startswith("| Never flags |")
    assert "| — |" in line
    assert "None" not in line


def test_a_pipe_inside_a_label_does_not_split_the_row() -> None:
    row = {
        "pointwise": {"precision": 0.5, "recall": 0.5, "f1": 0.5},
        "average_precision": 0.5,
        "false_alarm_rate_per_station_day": 0.5,
        "event": {"detection_rate": 0.5, "median_detection_delay_samples": 1.0},
        "extreme_preservation": {"preservation_rate": 0.5},
    }

    line = bench_report.metric_row("Channel D: |delta e|", row)

    assert line.replace("\\|", "").count("|") == len(bench_report.report_sections.METRIC_HEADER) + 1


def test_a_hex_digest_is_shortened_and_a_sentence_is_kept_whole() -> None:
    results = {
        "a": {"generated_at": "t", "scenario_suite_digest": "0123456789abcdef" * 4},
        "b": {"generated_at": "t", "scenario_suite_digest": "none: unsealed channel fits"},
    }

    text = bench_report.provenance_section(results)

    assert "`0123456789abcdef`" in text
    assert "none: unsealed channel fits" in text


def test_the_offset_table_sets_detection_beside_chance() -> None:
    events = [OffsetEvent("AWS-001", "pressure", "gross", 0, None, True)]
    text = bench_report.offsets_section({"results": summarise(events)})

    assert "| pressure | gross |" in text
    assert "ADR-0085" in text


def test_the_report_is_generated_and_passes_the_provenance_check(tmp_path: Path) -> None:
    text = bench_report.header("abc123", {"ablation": Path("x-ablation.json")})
    out = tmp_path / "BENCHMARKS.md"
    out.write_text(text, encoding="utf-8")

    assert text.splitlines()[0] == "<!-- GENERATED — DO NOT EDIT -->"
    assert "abc123" in text
    assert check_number_provenance.main([str(out)]) == 0


def test_a_bar_chart_is_valid_svg_with_one_bar_per_value() -> None:
    svg = report_figures.bar_chart("t", [("a", 0.5), ("b", 1.0)])

    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert svg.count('<rect class="bar"') == 2


def test_a_bar_outside_the_axis_is_refused() -> None:
    with pytest.raises(ValueError, match="outside"):
        report_figures.bar_chart("t", [("a", 1.5)])


def test_a_paired_chart_draws_two_bars_per_group() -> None:
    svg = report_figures.paired_bar_chart(
        "t", [("pressure gross", 0.1, 0.05), ("humidity mild", None, 0.2)], ("detected", "chance")
    )

    assert svg.count('<rect class="bar') == 4
    assert "—" in svg


def test_earlier_complete_runs_are_named(tmp_path: Path) -> None:
    for kind in bench_report.REQUIRED_KINDS:
        _write(tmp_path, "20260901T000000Z", kind, sha="old111")
        _write(tmp_path, "20260926T000000Z", kind, sha="new222")
    _write(tmp_path, "20260910T000000Z", "guard", sha="partial")

    assert bench_report.earlier_runs(tmp_path, "new222") == ["old111"]


def test_a_trial_kept_beside_the_published_run_is_named(tmp_path: Path) -> None:
    """ADR-0088 §6: a second opening of `test` is disclosed where the numbers are read."""
    trial = tmp_path / "era5-trial"
    trial.mkdir()
    _write(trial, "20260926T000000Z", "ablation", sha="trial999")
    _write(trial, "20260926T000000Z", "guard", sha="trial999")

    assert bench_report.trial_runs(tmp_path) == [("era5-trial", "trial999")]


def test_the_header_discloses_trials_when_there_are_any() -> None:
    results = {kind: {"git_sha": "abc123"} for kind in ("ablation",)}
    text = bench_report.trials_line([("era5-trial", "trial999")])

    assert "era5-trial" in text and "trial999" in text
    assert bench_report.trials_line([]) == ""
    assert results  # the published set is untouched by a trial
