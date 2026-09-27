"""`make data-demo`: every station's demo year, cut from the vendored record (ADR-0090).

The committed `data/demo/AWS-001-2024.parquet` is byte-for-byte the 2024 rows of
`data/raw/AWS-001.parquet` (§6.3). The network's other eight are cut the same
way, by one function, so the demo never replays a record the benchmarks did not
see. The committed files themselves are checked for a complete hourly year,
because a clean clone has no `data/raw/` to re-derive them from.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest
from demo_network import DEMO_YEAR, cut_demo_year, write_demo_network

DEMO = Path(__file__).resolve().parents[3] / "data" / "demo"


def _hourly(station: str, start: datetime, hours: int) -> pl.DataFrame:
    times = [start + timedelta(hours=h) for h in range(hours)]
    return pl.DataFrame(
        {
            "station_id": [station] * hours,
            "time": times,
            "temperature": [float(h) for h in range(hours)],
            "pressure": [1000.0] * hours,
            "humidity": [50.0] * hours,
        }
    )


def test_the_cut_is_exactly_the_demo_years_rows() -> None:
    record = _hourly("AWS-004", datetime(DEMO_YEAR - 1, 12, 31, 22, tzinfo=UTC), 5)

    cut = cut_demo_year(record)

    assert cut["time"].to_list() == [datetime(DEMO_YEAR, 1, 1, h, tzinfo=UTC) for h in range(3)]
    assert cut["temperature"].to_list() == [2.0, 3.0, 4.0]


def test_the_network_is_written_one_file_per_station(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    for station in ("AWS-002", "AWS-001"):
        _hourly(station, datetime(DEMO_YEAR, 1, 1, tzinfo=UTC), 4).write_parquet(
            raw / f"{station}.parquet"
        )
    out = tmp_path / "demo"

    written = write_demo_network(raw, out)

    assert [path.name for path in written] == ["AWS-001-2024.parquet", "AWS-002-2024.parquet"]
    assert pl.read_parquet(out / "AWS-002-2024.parquet")["station_id"].unique().to_list() == [
        "AWS-002"
    ]


def test_a_station_with_no_demo_year_is_refused(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    _hourly("AWS-009", datetime(DEMO_YEAR - 2, 1, 1, tzinfo=UTC), 4).write_parquet(
        raw / "AWS-009.parquet"
    )

    with pytest.raises(ValueError, match="AWS-009"):
        write_demo_network(raw, tmp_path / "demo")


@pytest.mark.parametrize("path", sorted(DEMO.glob("*.parquet")), ids=lambda p: p.name)
def test_every_committed_demo_file_is_a_complete_hourly_year(path: Path) -> None:
    frame = pl.read_parquet(path).sort("time")
    start = datetime(DEMO_YEAR, 1, 1, tzinfo=UTC)
    hours = int((datetime(DEMO_YEAR + 1, 1, 1, tzinfo=UTC) - start) / timedelta(hours=1))

    assert frame["station_id"].n_unique() == 1
    assert path.name == f"{frame['station_id'][0]}-{DEMO_YEAR}.parquet"
    assert frame["time"].to_list() == [start + timedelta(hours=h) for h in range(hours)]
