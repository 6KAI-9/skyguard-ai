"""Regression test for a real, previously-dormant logging defect.

`logging.config.fileConfig` defaults to `disable_existing_loggers=True`. That
default silently disables every logger already registered in the process that
`alembic.ini`'s `[loggers]` section does not explicitly name (only `root`,
`sqlalchemy`, `alembic` are). Under `pytest`, every test module — and every
module-level logger a module creates on import, such as
`scripts/data_acquisition.py`'s — is imported during collection, before a
single test runs. So the first Alembic migration run in the session used to
silently disable every one of those loggers for the rest of the process:
found because `test_data_acquisition.py::test_the_fallback_logs_loudly`
failed only when run after `test_schema_governance.py`, never in isolation.

Fixed in `backend/alembic/env.py` by passing `disable_existing_loggers=False`.
This test runs a real migration — the same way `test_schema_governance.py`
does — and proves an unrelated logger created before it survives with the
ability to actually emit intact.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

BACKEND = Path(__file__).resolve().parents[2]


def _alembic_config(database_url: str) -> Config:
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "alembic"))
    config.set_main_option("sqlalchemy.url", database_url)
    return config


def test_a_logger_created_before_migration_still_emits_after_it(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # Created before the migration runs, exactly like a test module's
    # top-level `logger = logging.getLogger(__name__)` would be by the time
    # pytest collection finishes importing every test file.
    victim = logging.getLogger("skyguard.test.pre_migration_logger")
    assert victim.disabled is False, "test setup assumption violated"

    database_url = f"sqlite:///{(tmp_path / 'skyguard.db').as_posix()}"
    command.upgrade(_alembic_config(database_url), "head")

    assert victim.disabled is False, (
        "a real Alembic migration disabled a logger it does not own — "
        "backend/alembic/env.py's fileConfig() call regressed"
    )

    with caplog.at_level("WARNING"):
        victim.warning("still alive after migration")
    assert any("still alive after migration" in r.message for r in caplog.records)
