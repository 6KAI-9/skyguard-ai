"""ADR-0088 §4's decision is written by committed code, from two named results files."""

from __future__ import annotations

import json
from pathlib import Path

import bench_era5_decision


def _offsets(path: Path, *, pressure_detected: int, chance: int, sha: str) -> Path:
    events = [
        {"variable": variable, "band": band, "delay": 1 if i < detected else None,
         "chance_hit": i < chance}
        for variable in ("temperature", "pressure", "humidity")
        for band in ("mild", "moderate", "severe", "gross")
        for detected in [pressure_detected if variable == "pressure" else 5]
        for i in range(27)
    ]  # fmt: skip
    path.write_text(json.dumps({"git_sha": sha, "events": events}), encoding="utf-8")
    return path


def test_the_decision_file_names_both_inputs_and_the_verdict(tmp_path: Path) -> None:
    current = _offsets(tmp_path / "now.json", pressure_detected=15, chance=2, sha="new")
    first = _offsets(tmp_path / "first.json", pressure_detected=2, chance=2, sha="old")

    code = bench_era5_decision.main(
        ["--current", str(current), "--first", str(first), "--out-dir", str(tmp_path)]
    )

    assert code == 0
    [written] = sorted(tmp_path.glob("*-era5_decision.json"))
    decision = json.loads(written.read_text(encoding="utf-8"))
    assert decision["ships"] is True
    assert decision["git_sha"] == "new"
    assert decision["current_file"].endswith("now.json")
    assert decision["first_file"].endswith("first.json")
