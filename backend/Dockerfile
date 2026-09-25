# syntax=docker/dockerfile:1.7
#
# Build context is the REPOSITORY ROOT, not backend/ — `pyproject.toml` and
# `uv.lock` live there, and installing from anything but the lockfile would mean
# the image and the gate ran against different versions.
#
#     docker build -f backend/Dockerfile .

# ---------------------------------------------------------------------------
# Builder — resolve the locked environment, and nothing else.
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS builder

# uv is pinned rather than floating: an unpinned installer is a second, silent
# source of version drift sitting in front of the lockfile that exists to
# prevent exactly that. 0.12.7 is the version the toolchain was wired with.
RUN pip install --no-cache-dir uv==0.12.7

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv

WORKDIR /src

# Only the two files that determine the environment, so editing application code
# does not re-resolve every dependency.
COPY pyproject.toml uv.lock ./

# `--frozen`: fail if the lockfile disagrees with pyproject rather than quietly
# re-resolving. `--no-install-project`: the application is put on PYTHONPATH in
# the runtime stage instead of being installed, which keeps the import path
# identical to the one pytest uses (`pythonpath = ["backend"]`). One import
# layout, tested and shipped.
RUN uv sync --frozen --no-dev --no-install-project

# ---------------------------------------------------------------------------
# Runtime — the interpreter, the venv, the application. No build tools.
# ---------------------------------------------------------------------------
FROM python:3.12-slim-bookworm AS runtime

# libgomp1 is LightGBM's OpenMP runtime. Its wheel links against it and fails at
# *import* time without it, so the container would build clean and then die on
# the first inference. It is not present in the slim base image.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONPATH=/app/backend \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY --from=builder /opt/venv /opt/venv

RUN useradd --create-home --uid 10001 skyguard

WORKDIR /app

# ADR-0086: everything serving reads, baked in so a clean clone needs nothing at
# run time. The measured bundle; the committed demo year the simulator replays;
# the one FaultLab file the service reads (scenarios.py resolves it from the
# repository root, which in this image is /app); and the seed script with the
# station table it imports. Before the application code, and largest first, so
# editing code does not invalidate the bundle's layer.
COPY --chown=skyguard:skyguard models/current/ /app/models/current/
COPY --chown=skyguard:skyguard data/demo/ /app/data/demo/
COPY --chown=skyguard:skyguard benchmarks/scenarios/scenarios.yaml /app/benchmarks/scenarios/scenarios.yaml
COPY --chown=skyguard:skyguard scripts/seed_stations.py scripts/data_acquisition.py /app/scripts/

COPY --chown=skyguard:skyguard backend/ ./backend/

USER skyguard
WORKDIR /app/backend

EXPOSE 8000

# urllib rather than curl: the slim image ships no curl, and adding one for a
# healthcheck means carrying a network tool in the runtime image for no other
# reason.
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
    CMD python -c "import urllib.request as u, sys; sys.exit(0 if u.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
