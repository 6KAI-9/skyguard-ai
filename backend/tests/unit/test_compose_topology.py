"""What can be checked about the compose topology without Docker installed.

Docker is not on every machine (see docs/STATE.md), so `docker compose build`
cannot be the only thing standing between a typo and Day 17. These assertions
need nothing but a YAML parser, and they cover the failures that are cheap to
make and expensive to find: a build context that does not contain the files the
Dockerfile copies, an unpinned database image, and — the one that actually
happened — a connection URL naming a driver the application cannot translate.

This is deliberately not a substitute for building the images. It is the subset
of the question that can be answered honestly today.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import yaml

# Private on purpose: the mapping is an implementation detail of the settings
# object. The test reaches for it anyway because the whole point is to check that
# compose and that mapping agree, and asserting against a copy of the mapping
# would be asserting that a copy equals itself.
from app.core.config import _SYNC_DRIVERS

REPO_ROOT = Path(__file__).resolve().parents[3]
COMPOSE_FILE = REPO_ROOT / "docker-compose.yml"


def _compose() -> dict[str, Any]:
    return yaml.safe_load(COMPOSE_FILE.read_text(encoding="utf-8"))


def test_compose_file_parses() -> None:
    assert _compose()["services"].keys() >= {"db", "backend", "frontend"}


def test_backend_build_context_contains_what_its_dockerfile_copies() -> None:
    """The Dockerfile copies pyproject.toml and uv.lock, which are not in backend/."""
    build = _compose()["services"]["backend"]["build"]
    context = (REPO_ROOT / build["context"]).resolve()

    assert (REPO_ROOT / build["dockerfile"]).is_file()
    assert (context / "pyproject.toml").is_file()
    assert (context / "uv.lock").is_file()


def test_database_image_is_pinned() -> None:
    """`latest-pg16` would let a Timescale release land mid-build-week."""
    image = _compose()["services"]["db"]["image"]
    tag = image.rsplit(":", 1)[-1]

    assert "latest" not in tag, f"database image {image!r} is not pinned to a version"


def test_backend_database_url_names_a_driver_the_application_can_translate() -> None:
    """The regression test for the defect ADR-0009 records.

    Alembic needs the synchronous spelling of this URL. If compose hands the
    backend an async driver that `_SYNC_DRIVERS` has no entry for, the container
    builds, starts, and dies at `alembic upgrade head` — the slowest possible
    place to find a one-word mistake.
    """
    url = _compose()["services"]["backend"]["environment"]["SKYGUARD_DATABASE_URL"]
    scheme = url.split("://", 1)[0]
    _backend, _plus, async_driver = scheme.partition("+")

    assert async_driver in _SYNC_DRIVERS, (
        f"compose points the backend at {scheme!r}, which app.core.config cannot give "
        f"Alembic a synchronous URL for. Known: {sorted(_SYNC_DRIVERS)}"
    )


def test_frontend_is_profile_gated_exactly_while_it_has_no_application() -> None:
    """Mirrors the guard in `make docker-build`, from the other side.

    While frontend/ holds only a Dockerfile the service must be gated, or
    `docker compose build` fails for everyone. Once the app is scaffolded the
    gate must come off, or ROADMAP §17.2 P9's `docker compose up --build` quietly
    starts a system with no user interface.
    """
    frontend = _compose()["services"]["frontend"]
    scaffolded = (REPO_ROOT / "frontend" / "package.json").is_file()

    assert bool(frontend.get("profiles")) is not scaffolded


def test_the_browser_api_url_is_baked_in_at_build_time() -> None:
    """Next inlines `NEXT_PUBLIC_*` into the client bundle at `npm run build`.

    Set only in the container's runtime environment it does nothing, and the
    bundle falls back to `localhost:8000` whatever `BACKEND_PORT` says — the
    code-review finding this pins. It must be a build argument, declared in the
    Dockerfile's builder stage.
    """
    frontend = _compose()["services"]["frontend"]
    args = frontend["build"].get("args", {})
    assert "BACKEND_PORT" in str(args.get("NEXT_PUBLIC_API_BASE_URL", ""))
    assert "NEXT_PUBLIC_API_BASE_URL" not in (frontend.get("environment") or {})

    dockerfile = (REPO_ROOT / "frontend" / "Dockerfile").read_text(encoding="utf-8")
    builder = dockerfile.split("AS builder", 1)[1].split("FROM ", 1)[0]
    assert "ARG NEXT_PUBLIC_API_BASE_URL" in builder


def test_the_backend_admits_the_console_on_whatever_port_it_is_published() -> None:
    """ADR-0076's default admits :3000; compose must follow `FRONTEND_PORT`."""
    backend = _compose()["services"]["backend"]
    origins = str(backend["environment"].get("SKYGUARD_CORS_ORIGINS", ""))
    assert "FRONTEND_PORT" in origins


# ---------------------------------------------------------------------------
# ADR-0086: a clean clone serves the measured bundle, the demo year, FaultLab's
# listing and a seeded network, with nothing fetched at run time.
# ---------------------------------------------------------------------------

#: The backend image's repository root. `faultlab/scenarios.py` resolves its
#: file from `parents[3]` of itself, which inside the image is this directory.
IMAGE_ROOT = "/app"


def _backend_copies() -> dict[str, str]:
    """`source -> destination` for every COPY from the build context."""
    copies: dict[str, str] = {}
    dockerfile = (REPO_ROOT / "backend" / "Dockerfile").read_text(encoding="utf-8")
    for line in dockerfile.splitlines():
        words = line.split()
        if not words or words[0] != "COPY" or any(w.startswith("--from") for w in words):
            continue
        *sources, destination = [w for w in words[1:] if not w.startswith("--")]
        copies.update(dict.fromkeys(sources, destination))
    return copies


def _backend_environment() -> dict[str, str]:
    return {k: str(v) for k, v in _compose()["services"]["backend"]["environment"].items()}


def test_the_image_carries_the_measured_bundle_and_serves_it() -> None:
    assert (REPO_ROOT / "models" / "current" / "manifest.json").is_file()
    assert _backend_copies().get("models/current/") == f"{IMAGE_ROOT}/models/current/"
    assert _backend_environment()["SKYGUARD_MODEL_DIR"] == f"{IMAGE_ROOT}/models/current"


def test_the_stream_replays_the_whole_committed_demo_network() -> None:
    """ADR-0090: the directory, one year per station — not one station's file."""
    demo = "data/demo"
    assert (REPO_ROOT / demo).is_dir()
    assert _backend_copies().get("data/demo/") == f"{IMAGE_ROOT}/data/demo/"
    environment = _backend_environment()
    assert environment["SKYGUARD_SIMULATOR_ENABLED"] == "true"
    assert environment["SKYGUARD_SIMULATOR_SOURCE"] == f"{IMAGE_ROOT}/{demo}"


def test_faultlab_finds_its_scenarios_where_it_looks_for_them() -> None:
    from app.faultlab.scenarios import SCENARIOS_PATH

    relative = SCENARIOS_PATH.relative_to(REPO_ROOT).as_posix()
    assert _backend_copies().get(relative) == f"{IMAGE_ROOT}/{relative}"


def test_the_network_is_seeded_before_the_service_starts() -> None:
    """Ingest refuses an unknown station, so an unseeded clean clone has no stream."""
    command = str(_compose()["services"]["backend"]["command"])
    assert "seed_stations.py" in command
    assert command.index("seed_stations.py") < command.index("uvicorn")
    copies = _backend_copies()
    assert copies.get("scripts/seed_stations.py") == f"{IMAGE_ROOT}/scripts/"
    assert copies.get("scripts/data_acquisition.py") == f"{IMAGE_ROOT}/scripts/"


def test_the_offline_override_cuts_every_service_off_from_the_internet() -> None:
    """ADR-0086 §6: run-time offline is proven on an internal-only network."""
    offline = yaml.safe_load((REPO_ROOT / "docker-compose.offline.yml").read_text(encoding="utf-8"))
    assert offline["networks"]["default"]["internal"] is True
    # A service on its own network would escape the override.
    for name, service in _compose()["services"].items():
        assert "networks" not in service, f"{name} names its own network"


def test_the_bundle_is_tracked_through_a_narrow_exception() -> None:
    """ADR-0086 §2: two files admitted, the large-file hook excludes one path only."""
    for name in ("bundle.pickle", "manifest.json"):
        ignored = subprocess.run(
            ["git", "check-ignore", "-q", f"models/current/{name}"], cwd=REPO_ROOT, check=False
        )
        assert ignored.returncode == 1, f"models/current/{name} is still gitignored"
    assert (
        subprocess.run(
            ["git", "check-ignore", "-q", "models/other/bundle.pickle"], cwd=REPO_ROOT, check=False
        ).returncode
        == 0
    )

    hooks = yaml.safe_load((REPO_ROOT / ".pre-commit-config.yaml").read_text(encoding="utf-8"))
    large = next(
        hook
        for repo in hooks["repos"]
        for hook in repo["hooks"]
        if hook["id"] == "check-added-large-files"
    )
    assert large["args"] == ["--maxkb=2048"]
    assert large["exclude"] == r"^models/current/bundle\.pickle$"
