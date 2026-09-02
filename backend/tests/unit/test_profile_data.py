"""Tests for the generated data profile (`scripts/profile_data.py`).

The profile is the only sanctioned route for a measured number about the
dataset to reach a document (§14.6): `docs/DATASET_CARD.md` is hand-authored
prose and points here rather than restating figures, so the two cannot drift.
That makes the generator's correctness a documentation-integrity question, not
a cosmetic one.

These tests were written when the generator was extended to cover the NOAA ISD
validation set, which carries per-observation quality codes the Meteostat set
does not. The count of NOAA-flagged observations is the size of the real-label
validation set §14.4 spends; hand-writing it into a document is exactly what
§1.1 forbids.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
import pytest
from profile_data import build_profile_markdown


def _write_dataset(
    tmp_path: Path,
    *,
    station_id: str = "AWS-001",
    source: str = "meteostat",
    quality: bool = False,
) -> tuple[Path, Path]:
    """Write one station's Parquet plus a matching manifest, returning both."""
    columns: dict[str, object] = {
        "station_id": [station_id, station_id],
        "time": [
            dt.datetime(2022, 1, 1, tzinfo=dt.UTC),
            dt.datetime(2022, 1, 1, 3, tzinfo=dt.UTC),
        ],
        "temperature": [5.6, 7.8],
        "pressure": [1023.1, None],
        "humidity": [90.0, 85.0],
    }
    if quality:
        columns |= {
            "dew_point": [4.2, 6.9],
            # One SUSPECT ("2") on temperature, one ERRONEOUS ("3") on dew
            # point, in the same row — so a naive per-column sum would answer
            # two where the number of flagged *observations* is one.
            "temperature_quality": ["2", "1"],
            "dew_point_quality": ["3", "1"],
            "pressure_quality": ["1", "9"],
        }

    data_dir = tmp_path / "data"
    data_dir.mkdir()
    pl.DataFrame(columns).write_parquet(data_dir / f"{station_id}.parquet")

    manifest = tmp_path / "MANIFEST.json"
    manifest.write_text(
        json.dumps(
            [
                {
                    "path": f"{station_id}.parquet",
                    "sha256": "0" * 64,
                    "row_count": 2,
                    "source": source,
                    "station_id": station_id,
                    "retrieved_at": "2026-09-02T00:00:00+00:00",
                }
            ]
        ),
        encoding="utf-8",
    )
    return data_dir, manifest


class TestGeneratedMarker:
    def test_carries_the_generated_marker_near_the_top(self, tmp_path: Path) -> None:
        """`check_number_provenance.py` only scans the first few lines for it.
        Without the marker in that window, every measured number in this
        document is a §14.6 violation.
        """
        data_dir, manifest = _write_dataset(tmp_path)
        markdown = build_profile_markdown(data_dir, manifest)
        assert "GENERATED" in "\n".join(markdown.splitlines()[:5])

    def test_names_the_directory_it_profiled(self, tmp_path: Path) -> None:
        """Two datasets are profiled by this one script — the Meteostat
        training set and the ISD validation set. A profile that does not say
        which one it describes is a document waiting to be misread.
        """
        data_dir, manifest = _write_dataset(tmp_path)
        markdown = build_profile_markdown(data_dir, manifest)
        assert data_dir.as_posix() in markdown


class TestVariableProfile:
    def test_reports_the_null_rate_it_measured(self, tmp_path: Path) -> None:
        """One of two pressures is null, so 50 per cent — not imputed, not
        rounded away.
        """
        data_dir, manifest = _write_dataset(tmp_path)
        markdown = build_profile_markdown(data_dir, manifest)
        assert "50.0%" in markdown

    def test_reports_the_row_count(self, tmp_path: Path) -> None:
        data_dir, manifest = _write_dataset(tmp_path)
        assert "Total rows: 2" in build_profile_markdown(data_dir, manifest)


class TestQualityFlagProfile:
    def test_counts_observations_flagged_by_noaa(self, tmp_path: Path) -> None:
        """One row carries both a SUSPECT temperature and an ERRONEOUS dew
        point; the other carries neither. That is **one** flagged observation,
        not two — §14.4 evaluates SkyGuard per observation, so counting per
        column would overstate the validation set.
        """
        data_dir, manifest = _write_dataset(tmp_path, source="noaa-isd", quality=True)
        markdown = build_profile_markdown(data_dir, manifest)
        assert "NOAA-flagged observations: 1" in markdown

    def test_breaks_the_count_down_by_variable(self, tmp_path: Path) -> None:
        """Which variable NOAA doubted matters: the sampled files flag dew
        point far more often than temperature or pressure, and a validation
        set that is mostly humidity labels tests a different thing than a
        balanced one.
        """
        data_dir, manifest = _write_dataset(tmp_path, source="noaa-isd", quality=True)
        markdown = build_profile_markdown(data_dir, manifest)
        assert "suspect" in markdown.lower()
        assert "erroneous" in markdown.lower()

    def test_omits_the_flag_section_for_a_dataset_without_quality_columns(
        self, tmp_path: Path
    ) -> None:
        """Meteostat ships no per-observation flags. Printing a zero would
        read as "NOAA found nothing wrong" rather than "this source has no
        flags at all."
        """
        data_dir, manifest = _write_dataset(tmp_path)
        markdown = build_profile_markdown(data_dir, manifest)
        assert "NOAA-flagged" not in markdown


class TestMissingInputs:
    def test_a_manifest_naming_an_absent_file_fails_loudly(self, tmp_path: Path) -> None:
        """Silently skipping it would produce a profile that under-reports the
        dataset while looking complete.
        """
        data_dir, manifest = _write_dataset(tmp_path)
        (data_dir / "AWS-001.parquet").unlink()
        with pytest.raises(FileNotFoundError):
            build_profile_markdown(data_dir, manifest)
