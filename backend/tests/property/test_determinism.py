"""Byte-reproducibility (CLAUDE.md's property-test list, and ROADMAP §6.4's
literal example): `generator.py --station AWS-042 --days 365 --seed 42` must
be byte-reproducible.

This is the file-writing half of the generator's determinism guarantee.
`backend/tests/unit/test_generator.py` already proves `generate_series`
returns value-identical `polars.DataFrame`s for identical arguments; what is
left to prove here is that the CLI's *serialised bytes on disk* are identical
too — a Parquet writer is not automatically obliged to produce the same bytes
from the same values (embedded metadata, statistics ordering, and library
versions can all vary run to run), so this is checked directly rather than
assumed from the DataFrame-level proof.
"""

from __future__ import annotations

from pathlib import Path

from app.engine.simulator.generator import main


def _run(out: Path, *, seed: int, days: int = 3) -> bytes:
    exit_code = main(
        [
            "--station",
            "AWS-042",
            "--days",
            str(days),
            "--seed",
            str(seed),
            "--out",
            str(out),
        ]
    )
    assert exit_code == 0
    return out.read_bytes()


def test_two_runs_with_the_same_seed_write_byte_identical_files(tmp_path: Path) -> None:
    first = _run(tmp_path / "a.parquet", seed=42)
    second = _run(tmp_path / "b.parquet", seed=42)
    assert first == second


def test_two_runs_with_different_seeds_do_not_write_identical_files(tmp_path: Path) -> None:
    """The inverse check: a determinism proof that would also pass for a CLI
    that ignores `--seed` entirely is not a useful proof.
    """
    first = _run(tmp_path / "a.parquet", seed=1)
    second = _run(tmp_path / "b.parquet", seed=2)
    assert first != second
