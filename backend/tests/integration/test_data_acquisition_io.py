"""Integration tests for §6.3's acquisition rules — the file-I/O half of
`scripts/data_acquisition.py`. Real files on a real filesystem (`tmp_path`),
which is why these live under `integration/`, not `unit/`.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import polars as pl
from data_acquisition import (
    ManifestEntry,
    is_up_to_date,
    read_manifest,
    verify_manifest,
    write_manifest,
)


def _sample_frame() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "station_id": ["AWS-001", "AWS-001"],
            "time": [
                dt.datetime(2024, 1, 1, 0, tzinfo=dt.UTC),
                dt.datetime(2024, 1, 1, 1, tzinfo=dt.UTC),
            ],
            "temperature": [25.0, 24.5],
            "pressure": [1013.0, 1013.2],
            "humidity": [60.0, 61.0],
        }
    )


class TestManifestRoundTrip:
    """§6.3: `data/MANIFEST.json` carries paths + SHA-256 + row counts +
    source + retrieval timestamp, and is committed while `data/raw/` is not.
    """

    def test_write_then_read_recovers_the_same_entries(self, tmp_path: Path) -> None:
        entry = ManifestEntry(
            path="AWS-001.parquet",
            sha256="a" * 64,
            row_count=2,
            source="meteostat",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 31, tzinfo=dt.UTC),
        )
        manifest_path = tmp_path / "MANIFEST.json"
        write_manifest([entry], manifest_path)
        recovered = read_manifest(manifest_path)
        assert recovered == [entry]

    def test_the_written_file_is_valid_json(self, tmp_path: Path) -> None:
        entry = ManifestEntry(
            path="AWS-001.parquet",
            sha256="b" * 64,
            row_count=1,
            source="synthetic-fallback",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 31, tzinfo=dt.UTC),
        )
        manifest_path = tmp_path / "MANIFEST.json"
        write_manifest([entry], manifest_path)
        parsed = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert isinstance(parsed, list)
        assert parsed[0]["station_id"] == "AWS-001"

    def test_retrieval_timestamp_round_trips_as_timezone_aware(self, tmp_path: Path) -> None:
        """§6.5: never a naive datetime, including in the manifest itself."""
        entry = ManifestEntry(
            path="x.parquet",
            sha256="c" * 64,
            row_count=1,
            source="meteostat",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 31, 12, 0, tzinfo=dt.UTC),
        )
        manifest_path = tmp_path / "MANIFEST.json"
        write_manifest([entry], manifest_path)
        recovered = read_manifest(manifest_path)
        assert recovered[0].retrieved_at.tzinfo is not None


class TestVerifyManifest:
    """`make data-verify`: recompute SHA-256 against the manifest, exit
    non-zero on any mismatch (§6.3).
    """

    def _write_station_parquet(self, data_dir: Path, name: str) -> Path:
        path = data_dir / name
        _sample_frame().write_parquet(path)
        return path

    def _sha256_of(self, path: Path) -> str:
        import hashlib

        return hashlib.sha256(path.read_bytes()).hexdigest()

    def test_a_clean_manifest_verifies_with_no_mismatches(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "raw"
        data_dir.mkdir()
        path = self._write_station_parquet(data_dir, "AWS-001.parquet")
        entry = ManifestEntry(
            path="AWS-001.parquet",
            sha256=self._sha256_of(path),
            row_count=2,
            source="meteostat",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 31, tzinfo=dt.UTC),
        )
        manifest_path = tmp_path / "MANIFEST.json"
        write_manifest([entry], manifest_path)

        mismatches = verify_manifest(manifest_path, data_dir)
        assert mismatches == []

    def test_a_modified_file_is_reported_as_a_mismatch(self, tmp_path: Path) -> None:
        """The exact scenario §6.3 exists to catch: the on-disk bytes no
        longer match what the manifest recorded.
        """
        data_dir = tmp_path / "raw"
        data_dir.mkdir()
        path = self._write_station_parquet(data_dir, "AWS-001.parquet")
        entry = ManifestEntry(
            path="AWS-001.parquet",
            sha256=self._sha256_of(path),
            row_count=2,
            source="meteostat",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 31, tzinfo=dt.UTC),
        )
        manifest_path = tmp_path / "MANIFEST.json"
        write_manifest([entry], manifest_path)

        # Mutate the file in place after the manifest was written.
        _sample_frame().with_columns(pl.lit(99.0).alias("temperature")).write_parquet(path)

        mismatches = verify_manifest(manifest_path, data_dir)
        assert len(mismatches) == 1
        assert "AWS-001" in mismatches[0]

    def test_a_missing_manifest_file_is_reported_as_a_mismatch(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "raw"
        data_dir.mkdir()
        entry = ManifestEntry(
            path="AWS-002.parquet",
            sha256="d" * 64,
            row_count=1,
            source="meteostat",
            station_id="AWS-002",
            retrieved_at=dt.datetime(2026, 8, 31, tzinfo=dt.UTC),
        )
        manifest_path = tmp_path / "MANIFEST.json"
        write_manifest([entry], manifest_path)

        mismatches = verify_manifest(manifest_path, data_dir)
        assert len(mismatches) == 1
        assert "AWS-002" in mismatches[0]


class TestIsUpToDate:
    """§6.3: `make data` is idempotent — it skips anything already present with
    a matching checksum, so re-running it does not re-hit the network for
    stations that have not changed.
    """

    def test_a_file_matching_its_prior_manifest_entry_is_up_to_date(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "raw"
        data_dir.mkdir()
        path = data_dir / "AWS-001.parquet"
        _sample_frame().write_parquet(path)
        import hashlib

        prior = ManifestEntry(
            path="AWS-001.parquet",
            sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
            row_count=2,
            source="meteostat",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 1, tzinfo=dt.UTC),
        )
        assert is_up_to_date("AWS-001", path, {"AWS-001": prior}) is True

    def test_a_file_with_no_prior_manifest_entry_is_not_up_to_date(self, tmp_path: Path) -> None:
        data_dir = tmp_path / "raw"
        data_dir.mkdir()
        path = data_dir / "AWS-001.parquet"
        _sample_frame().write_parquet(path)
        assert is_up_to_date("AWS-001", path, {}) is False

    def test_a_missing_file_is_not_up_to_date_even_with_a_prior_entry(self, tmp_path: Path) -> None:
        path = tmp_path / "raw" / "AWS-001.parquet"  # never created
        prior = ManifestEntry(
            path="AWS-001.parquet",
            sha256="e" * 64,
            row_count=2,
            source="meteostat",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 1, tzinfo=dt.UTC),
        )
        assert is_up_to_date("AWS-001", path, {"AWS-001": prior}) is False

    def test_a_changed_file_is_not_up_to_date_even_with_a_prior_entry(self, tmp_path: Path) -> None:
        """The exact case that must trigger a re-fetch: something touched the
        file since the last manifest was written.
        """
        data_dir = tmp_path / "raw"
        data_dir.mkdir()
        path = data_dir / "AWS-001.parquet"
        _sample_frame().write_parquet(path)
        prior = ManifestEntry(
            path="AWS-001.parquet",
            sha256="f" * 64,  # deliberately wrong
            row_count=2,
            source="meteostat",
            station_id="AWS-001",
            retrieved_at=dt.datetime(2026, 8, 1, tzinfo=dt.UTC),
        )
        assert is_up_to_date("AWS-001", path, {"AWS-001": prior}) is False
