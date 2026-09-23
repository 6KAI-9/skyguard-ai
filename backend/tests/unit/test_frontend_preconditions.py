"""The two things `frontend/Dockerfile` assumes, asserted where CI can see them.

The Dockerfile has never built anything (its own header says so). These are the
preconditions it states in prose; a test is what makes them true rather than
hoped for, and it runs on every commit without needing a Docker daemon.
"""

from __future__ import annotations

import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
FRONTEND = REPO / "frontend"


def test_next_config_emits_standalone_output() -> None:
    config = (FRONTEND / "next.config.ts").read_text(encoding="utf-8")
    assert 'output: "standalone"' in config, (
        "frontend/Dockerfile's runtime stage copies .next/standalone, which Next "
        "only emits when output is 'standalone'"
    )


def test_public_directory_exists() -> None:
    assert (FRONTEND / "public").is_dir(), (
        "frontend/Dockerfile COPYs public/ and COPY fails on a missing source"
    )


def test_package_json_declares_build_and_lint_scripts() -> None:
    scripts = json.loads((FRONTEND / "package.json").read_text(encoding="utf-8"))["scripts"]
    assert "build" in scripts, "the Makefile's frontend-build target runs npm run build"
    assert "lint" in scripts, "the Makefile's frontend-lint target runs npm run lint"
