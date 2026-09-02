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

import polars as pl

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


# --------------------------------------------------------------------------
# PROP-05's second half. `docs/TEST_PLAN.md` states the row as "Generator and
# FaultLab output byte-identical for a fixed seed"; the tests above cover the
# generator. FaultLab's own unit tests assert determinism per injector, but the
# claim §9.2 actually makes is about a *suite* — "scenario + seed -> byte-
# identical output" — and a suite composes ninety-two injections whose windows
# are drawn from one shared generator. Determinism of each part does not imply
# determinism of the whole: one unseeded placement decision anywhere in the
# walk would leave every injector individually reproducible and the suite not.
# --------------------------------------------------------------------------


def _faultlab_fixture_frame() -> pl.DataFrame:
    import datetime as dt
    import math

    start = dt.datetime(2021, 1, 1, tzinfo=dt.UTC)
    hours = 24 * 365 * 4
    return pl.DataFrame(
        {
            "station_id": ["AWS-001"] * hours,
            "time": [start + dt.timedelta(hours=h) for h in range(hours)],
            "temperature": [
                25.0 + 6.0 * math.sin(2 * math.pi * h / 24.0) + 0.4 * math.sin(h * 1.7)
                for h in range(hours)
            ],
            "pressure": [1010.0 + 2.0 * math.sin(2 * math.pi * h / 12.0) for h in range(hours)],
            "humidity": [60.0 + 8.0 * math.sin(2 * math.pi * h / 24.0 + 3.1) for h in range(hours)],
        }
    )


def test_a_faultlab_suite_is_byte_identical_under_the_same_seed() -> None:
    """PROP-05 at the level §9.2 states it: the whole suite, not one injector."""
    from app.faultlab.labels import labels_to_frame
    from app.faultlab.scenarios import SUITES, build_suite, load_scenarios

    frame = _faultlab_fixture_frame()
    common = {
        "suite": SUITES["dev"],
        "scenarios": load_scenarios(),
        "holdout": (),
        "max_base_rate": 0.05,
    }
    first = build_suite(frame, **common)  # type: ignore[arg-type]
    second = build_suite(frame, **common)  # type: ignore[arg-type]

    assert first.frame.serialize() == second.frame.serialize()
    assert labels_to_frame(first.labels).serialize() == labels_to_frame(second.labels).serialize()


def test_two_faultlab_suites_with_different_seed_ranges_differ() -> None:
    """The other half. dev and val must not be the same faults under different
    names, or a threshold tuned on val was tuned on dev.
    """
    from app.faultlab.scenarios import SUITES, build_suite, load_scenarios

    frame = _faultlab_fixture_frame()
    common = {"scenarios": load_scenarios(), "holdout": (), "max_base_rate": 0.05}
    dev = build_suite(frame, suite=SUITES["dev"], **common)  # type: ignore[arg-type]
    val = build_suite(frame, suite=SUITES["val"], **common)  # type: ignore[arg-type]

    assert dev.frame.serialize() != val.frame.serialize()
