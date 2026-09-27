"""Cut every station's demo year out of the vendored record (ADR-0090).

    python scripts/demo_network.py            # data/raw/ -> data/demo/

The stream simulator replays `data/demo/` — one Parquet per station — so the
Command Centre assesses the whole network rather than one ninth of it. Each file
is exactly the `DEMO_YEAR` rows of that station's `data/raw/` record, the same
cut the original `AWS-001-2024.parquet` was (§6.3): the demo replays nothing
the benchmarks did not see, and nothing is resampled, filled or restamped.

`data/raw/` is not committed; `data/demo/` is. Run `make data` first on a
fresh clone that needs to regenerate it.
"""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import polars as pl

logger = logging.getLogger(__name__)

REPO = Path(__file__).resolve().parents[1]

#: The year the demo replays. The original demo file's year; kept so every
#: station streams the same season at the same moment.
DEMO_YEAR = 2024

#: The engine's columns, in the order the simulator reads them.
COLUMNS = ("station_id", "time", "temperature", "pressure", "humidity")


def cut_demo_year(record: pl.DataFrame) -> pl.DataFrame:
    """The `DEMO_YEAR` rows of one station's record, oldest first, nothing else changed."""
    return record.select(COLUMNS).filter(pl.col("time").dt.year() == DEMO_YEAR).sort("time")


def write_demo_network(raw_dir: Path, demo_dir: Path) -> list[Path]:
    """Write `<station>-<DEMO_YEAR>.parquet` for every station in `raw_dir`, in order.

    A station with no rows in the demo year is refused by name rather than
    written empty: an empty file is a station the simulator would silently skip.
    """
    demo_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for path in sorted(raw_dir.glob("*.parquet")):
        cut = cut_demo_year(pl.read_parquet(path))
        station = path.stem
        if cut.is_empty():
            raise ValueError(f"{station} has no {DEMO_YEAR} rows in {path}")
        target = demo_dir / f"{station}-{DEMO_YEAR}.parquet"
        cut.write_parquet(target)
        written.append(target)
        logger.info("wrote %s (%d rows)", target, cut.height)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, default=REPO / "data" / "raw")
    parser.add_argument("--out", type=Path, default=REPO / "data" / "demo")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    write_demo_network(arguments.raw, arguments.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
