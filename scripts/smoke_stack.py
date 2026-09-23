"""A throwaway, streaming backend for the Playwright smoke (ROADMAP §17.2, P7's gate).

    uv run python scripts/smoke_stack.py            # serves on :8000 until killed

Migrates a fresh SQLite file in a temporary directory, seeds the vendored
network, and serves the real application with the stream simulator on, so the
smoke drives what a judge would see: nine seeded stations, one of them streaming
and being scored live, and the rest honestly "never assessed". It never touches
the developer's own `skyguard.db`, and it uses the trained bundle in
`models/current` when one exists — without it the stream still runs and the
page still renders, which is itself a state worth smoking.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

#: Seconds between replayed readings — fast enough that the smoke sees verdicts
#: within its window, slow enough to be watched. A pace, not a measurement.
SMOKE_INTERVAL_SECONDS = "0.3"


def main() -> int:
    """Prepare the database, then serve in the foreground until terminated."""
    database = Path(tempfile.mkdtemp(prefix="skyguard-smoke-")) / "smoke.db"
    env = {
        **os.environ,
        "SKYGUARD_DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}",
        "SKYGUARD_SIMULATOR_ENABLED": "true",
        "SKYGUARD_SIMULATOR_INTERVAL_SECONDS": SMOKE_INTERVAL_SECONDS,
        "SKYGUARD_SIMULATOR_SOURCE": str(REPO / "data" / "demo" / "AWS-001-2024.parquet"),
        "SKYGUARD_MODEL_DIR": str(REPO / "models" / "current"),
    }

    steps = [
        [
            sys.executable,
            "-m",
            "alembic",
            "-c",
            str(REPO / "backend" / "alembic.ini"),
            "upgrade",
            "head",
        ],
        [sys.executable, str(REPO / "scripts" / "seed_stations.py")],
    ]
    for step in steps:
        subprocess.run(step, cwd=REPO, env=env, check=True)

    serve = [
        sys.executable, "-m", "uvicorn", "main:app",
        "--app-dir", str(REPO / "backend"),
        "--host", "127.0.0.1", "--port", "8000",
    ]  # fmt: skip
    return subprocess.run(serve, cwd=REPO, env=env, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())
