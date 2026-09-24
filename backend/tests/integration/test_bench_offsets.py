"""ADR-0084's runner, end to end on one station against the shipped bundle.

Slow: it scores a real station's record through `detect`. What it pins is the
shape the pre-registration promised, not any number -- the numbers are the
result, and nothing here may assert one.
"""

from __future__ import annotations

import json
from pathlib import Path

import bench_offsets
import pytest

from app.eval.isolated_offsets import ONSETS_PER_CELL
from app.schemas.common import SeverityBand

_REPO_ROOT = Path(__file__).resolve().parents[3]
MODEL_DIR = _REPO_ROOT / "models" / "current"


@pytest.mark.slow
@pytest.mark.skipif(not MODEL_DIR.exists(), reason="needs a trained bundle (make train)")
def test_the_runner_writes_detection_beside_chance_for_every_cell(tmp_path: Path) -> None:
    exit_code = bench_offsets.main(
        [
            "--raw", str(_REPO_ROOT / "data" / "raw"),
            "--model-dir", str(MODEL_DIR),
            "--out", str(tmp_path),
            "--data-manifest", str(_REPO_ROOT / "data" / "MANIFEST.json"),
            "--stations", "AWS-001",
        ]
    )  # fmt: skip
    assert exit_code == 0

    (written,) = tmp_path.glob("*-isolated_offsets.json")
    result = json.loads(written.read_text(encoding="utf-8"))

    assert result["kind"] == "isolated_offsets"
    assert result["model_version"]
    cells = result["results"]["by_variable_and_band"]
    assert set(cells) == {"temperature", "pressure", "humidity"}
    for bands in cells.values():
        assert set(bands) == {band.value for band in SeverityBand}
        for cell in bands.values():
            assert cell["events"] == ONSETS_PER_CELL
            assert 0.0 <= cell["detection_rate"] <= 1.0
            assert 0.0 <= cell["chance_rate"] <= 1.0
    assert len(result["events"]) == 3 * len(SeverityBand) * ONSETS_PER_CELL
