"""ADR-0089: with Channel F unenabled, nothing needs ERA5 — not the benchmarks, not training.

The reference is joined, and carried in a bundle, only when an enabled channel reads
it. A checkout with `data/raw` and no `data/era5` must benchmark and train as before.
"""

from __future__ import annotations

from pathlib import Path

import bench_channels
import pytest
import train_bundle

from app.engine.features import REFERENCE_COLUMN
from app.engine.simulator.generator import generate_series


@pytest.fixture
def no_era5(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(bench_channels, "REFERENCE_DIR", tmp_path / "no-era5-here")
    parquet = tmp_path / "AWS-001.parquet"
    generate_series("AWS-001", days=10, seed=3).write_parquet(parquet)
    return parquet


def test_f_is_unenabled_so_no_channel_needs_the_reference() -> None:
    assert bench_channels.reference_needed() is False


def test_features_are_built_without_an_era5_directory(no_era5: Path) -> None:
    features = bench_channels.features_for(no_era5)

    assert features[REFERENCE_COLUMN].null_count() == features.height


def test_a_bundle_carries_no_reference_no_channel_reads(no_era5: Path) -> None:
    assert train_bundle.references_for(["AWS-001"]) == {}
