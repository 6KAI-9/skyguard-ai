# SkyGuard AI — every gate command lives here and nowhere else (ROADMAP §8).
#
# CI invokes these targets rather than re-spelling the steps, so the local gate
# and the CI gate cannot drift apart. If you find yourself typing a check by
# hand twice, it belongs in this file.

# Recipes run under a POSIX shell. On Windows this is Git Bash, which ships with
# Git for Windows; without it `make` would hand recipes to cmd.exe and every
# multi-command line would break.
ifeq ($(OS),Windows_NT)
SHELL := bash.exe
else
SHELL := /bin/bash
endif
.SHELLFLAGS := -eu -o pipefail -c

UV := uv

.DEFAULT_GOAL := help
.PHONY: help setup lint fmt fmt-check types test test-fast cov cov-engine cov-physics \
        provenance contract contract-verify frontend-contract-verify ci ci-python frontend-lint frontend-build frontend-smoke \
        docker-build data data-isd data-era5 data-era5-verify bench-era5-decision data-verify data-profile faultlab faultlab-verify bench-baselines \
        bench-ablation bench-guard bench-offsets bench-isd bench-calibration bench-holdout bench-correction bench-root-cause \
        bench-report bench-all train migrate seed hooks clean

## ---------------------------------------------------------------------------
## Setup
## ---------------------------------------------------------------------------

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| sort \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  %-18s %s\n", $$1, $$2}'

setup:  ## Create the venv and install every dependency, locked
	$(UV) sync --group dev
	@echo "setup: run 'make hooks' to install the pre-commit hooks"

hooks:  ## Install the git pre-commit hooks
	$(UV) run pre-commit install

## ---------------------------------------------------------------------------
## The individual gates. Each one is also a task gate in docs/STATE.md.
## ---------------------------------------------------------------------------

lint:  ## ruff lint
	$(UV) run ruff check .

fmt:  ## ruff format, writing changes
	$(UV) run ruff format .

fmt-check:  ## ruff format, failing instead of writing
	$(UV) run ruff format --check .

types:  ## mypy --strict on the engine only (ROADMAP §7)
	$(UV) run mypy

test:  ## the whole Python suite
	$(UV) run pytest -q

test-fast:  ## unit + property only; the loop you run on every save
	$(UV) run pytest -q backend/tests/unit backend/tests/property

provenance:  ## ROADMAP §14.6 — no unsourced metric may reach a document
	$(UV) run python scripts/check_number_provenance.py

## Bringing a database up. Both are safe to re-run, which is what lets them sit
## in a container entrypoint: `migrate` is a no-op at head, and `seed` inserts
## only what is missing and never updates (ADR-0054). Run them in this order —
## seeding an unmigrated database has no table to write to.
migrate:  ## Apply every Alembic revision to the configured database
	$(UV) run alembic -c backend/alembic.ini upgrade head

seed:  ## Insert the vendored network (§6.2) into the stations table
	$(UV) run python scripts/seed_stations.py

## The Day-2 freeze (ROADMAP §15.1). `contract` republishes the schema;
## `contract-verify` is the gate that makes the freeze mean something — it fails
## when the live app and the committed document disagree.
contract:  ## Regenerate contracts/openapi.json from the live app
	$(UV) run python scripts/export_openapi.py --write

contract-verify:  ## Fail if the frozen OpenAPI contract has drifted
	$(UV) run python scripts/export_openapi.py

## The frontend's twin of `contract-verify`: the TypeScript client is generated
## from the frozen document, so a regenerated file that differs from the
## committed one means the two have drifted (ADR-0010).
frontend-contract-verify:  ## Fail if the generated client has drifted from the contract
	@if [ -f frontend/package.json ]; then \
		cd frontend && npm run gen:api >/dev/null 2>&1 && \
		git diff --exit-code --quiet src/lib/api/generated.ts || { \
			echo "frontend-contract-verify: generated.ts differs from contracts/openapi.json." >&2; \
			echo "  Run 'npm run gen:api' in frontend/ and commit the result." >&2; \
			exit 1; }; \
		echo "frontend-contract-verify: generated client matches the contract"; \
	else \
		echo "frontend-contract-verify: frontend/ not scaffolded yet - skipping"; \
	fi

## Coverage floors live in pyproject.toml [tool.skyguard.coverage-floors] and
## nowhere else (ADR-0007). These recipes never restate a number — they read it
## back through scripts/coverage_floor.py, which fails loudly on an unknown
## scope rather than defaulting to something weaker.
cov:  ## coverage against the general floor
	$(UV) run pytest -q --cov --cov-report=term-missing \
		--cov-fail-under=$$($(UV) run python scripts/coverage_floor.py general)

cov-engine:  ## coverage against the stricter engine floor
	$(UV) run pytest -q --cov=backend/app/engine --cov-report=term-missing \
		--cov-fail-under=$$($(UV) run python scripts/coverage_floor.py engine)

## `--cov` takes either a directory, measured as a filesystem tree, or an
## importable module name. It does NOT take a path to a single file: both
## `backend/app/engine/physics` and `backend/app/engine/physics.py` collect
## nothing and report 0%, which under `--cov-fail-under=100` is a target that
## can never go green. This recipe therefore names the module the way Python
## imports it — `app.engine.physics`, resolvable because pytest's
## `pythonpath = ["backend"]` puts `app` on sys.path — unlike `cov-engine`
## above, where the directory form is correct. The discrepancy is deliberate.
cov-physics:  ## physics.py must be fully covered or the build fails
	$(UV) run pytest -q --cov=app.engine.physics --cov-report=term-missing \
		--cov-fail-under=$$($(UV) run python scripts/coverage_floor.py physics)

## ---------------------------------------------------------------------------
## Frontend and container gates
## ---------------------------------------------------------------------------

frontend-install:  ## npm ci from the lockfile - what a fresh checkout needs before lint or build
	cd frontend && npm ci

frontend-lint:  ## npm run lint and unit tests, skipped cleanly until the frontend exists
	@if [ -f frontend/package.json ]; then \
		cd frontend && npm run lint && npm test; \
	else \
		echo "frontend-lint: frontend/ not scaffolded yet - skipping"; \
	fi

frontend-build:  ## npm run build, skipped cleanly until the frontend exists
	@if [ -f frontend/package.json ]; then \
		cd frontend && npm run build; \
	else \
		echo "frontend-build: frontend/ not scaffolded yet - skipping"; \
	fi

## P7's transferred gate (ROADMAP section 17.2). Not a `ci` prerequisite: it needs
## Playwright's Chromium and free ports 3000 and 8000. Playwright starts a fresh,
## seeded, streaming backend (scripts/smoke_stack.py) and the production build.
frontend-smoke: frontend-build  ## Playwright smoke of the Command Centre against a live backend
	cd frontend && npx playwright test

docker-build:  ## docker compose build; loudly skipped when Docker is absent
	@if command -v docker >/dev/null 2>&1; then \
		docker compose build; \
	else \
		echo "docker-build: SKIPPED - docker is not installed on this machine."; \
		echo "  The P0 exit gate is NOT fully satisfied until this step runs."; \
		echo "  See docs/STATE.md for the outstanding toolchain item."; \
	fi

## ---------------------------------------------------------------------------
## The full gate. Ordered cheapest-first so it fails fast (TEST_PLAN §6.3).
## ---------------------------------------------------------------------------

ci-python: lint fmt-check types test provenance contract-verify  ## every Python-side gate

ci: ci-python frontend-contract-verify frontend-lint frontend-build docker-build  ## the full gate
	@echo ""
	@echo "make ci: all gates completed."

## ---------------------------------------------------------------------------
## Phase gates not yet implemented. They fail loudly rather than reporting a
## false green — ROADMAP §1.1 forbids declaring a phase green without a real
## exit code 0, and a no-op target that silently succeeds is exactly that lie.
## ---------------------------------------------------------------------------

## §6.2: >= 3 years hourly, spanning multiple monsoon cycles. 2021-2024 is four
## full calendar years, ending safely before "today" (docs/STATE.md), and skips
## early 2018 while Meteostat's blended hourly pipeline was still stabilising.
DATA_START := 2021-01-01
DATA_END := 2024-12-31

data:  ## P1 — acquire and vendor the station data (idempotent-in-intent; §6.1/§6.3)
	$(UV) run python scripts/data_acquisition.py \
		--out-dir data/raw --manifest data/MANIFEST.json \
		--start $(DATA_START) --end $(DATA_END) --seed 20260831

## §6.1 source 2 — the NOAA ISD real-label validation set (§14.4). Kept in its
## own directory and its own manifest, deliberately: it is the yardstick the
## detector is measured against, and mixing it into data/raw/ is how a
## yardstick quietly becomes part of what it measures. Years, not dates: NCEI
## publishes one bulk file per station-year.
ISD_START_YEAR := 2021
ISD_END_YEAR := 2024

data-isd:  ## P1 — acquire the NOAA ISD validation set (§6.1 source 2, §14.4)
	$(UV) run python scripts/isd_acquisition.py \
		--out-dir data/isd --manifest data/ISD_MANIFEST.json \
		--start-year $(ISD_START_YEAR) --end-year $(ISD_END_YEAR)

## §6.1 source 3 — ERA5 mean-sea-level pressure at each station, the reference
## Channel F reads (ADR-0088). Development time only: the served bundle carries it.
data-era5:  ## ADR-0088 - fetch and vendor ERA5 pressure at each station (development time only)
	$(UV) run python scripts/fetch_era5.py

## For a checkout with no data/raw/ — CI above all. Fetches into data/raw/ but
## writes the manifest elsewhere, then verifies against the COMMITTED manifest:
## `make data` would rewrite data/MANIFEST.json, and verifying the data against a
## manifest regenerated from that same data proves nothing. A synthetic fallback
## or a changed upstream fails the checksum, loudly, rather than being tested on.
data-restore:  ## Fetch data/raw/ and verify it against the committed data/MANIFEST.json
	$(UV) run python scripts/data_acquisition.py \
		--out-dir data/raw --manifest $(or $(RUNNER_TEMP),/tmp)/fetched-MANIFEST.json \
		--start $(DATA_START) --end $(DATA_END) --seed 20260831
	$(UV) run python scripts/verify_data.py --manifest data/MANIFEST.json --data-dir data/raw

## ADR-0090 — the stream simulator replays every station, so data/demo/ holds one
## committed year per station, cut unchanged from data/raw/. Needs `make data` first.
data-demo:  ## ADR-0090 - cut every station's demo year from data/raw/ into data/demo/
	$(UV) run python scripts/demo_network.py

data-verify:  ## P1 gate — checksums against both manifests
	$(UV) run python scripts/verify_data.py --manifest data/MANIFEST.json --data-dir data/raw
	$(UV) run python scripts/verify_data.py --manifest data/ISD_MANIFEST.json --data-dir data/isd

## Not part of data-verify: no enabled channel reads ERA5 (ADR-0089), so a checkout
## without data/era5/ must still verify, benchmark and train.
data-era5-verify:  ## ADR-0088 - checksums of the ERA5 references against their manifest
	$(UV) run python scripts/fetch_era5.py --verify

data-profile:  ## Regenerate both data profiles (§6.3; GENERATED, never hand-edit)
	$(UV) run python scripts/profile_data.py --data-dir data/raw --manifest data/MANIFEST.json --out docs/DATA_PROFILE.md
	$(UV) run python scripts/profile_data.py --data-dir data/isd --manifest data/ISD_MANIFEST.json --out docs/ISD_PROFILE.md

faultlab:  ## P2 — build the dev/val/test scenario suites and seal test/ (section 9.3)
	$(UV) run python scripts/build_faultlab.py --data-dir data/raw --out-dir benchmarks/scenarios

## For a checkout with no suites — CI above all. The suites are gitignored but
## their manifests and test/SEAL.json are committed. Building in place would
## rewrite those (timestamps, and the seal's supersession record), so the build
## goes to a scratch directory, only the Parquet suites are copied in, and
## faultlab-verify then checks every file against the COMMITTED manifests and seal.
FAULTLAB_SCRATCH := $(or $(RUNNER_TEMP),/tmp)/faultlab-build
faultlab-restore:  ## Rebuild the gitignored suites and verify them against the committed seal
	rm -rf $(FAULTLAB_SCRATCH) && mkdir -p $(FAULTLAB_SCRATCH)
	cp benchmarks/scenarios/scenarios.yaml $(FAULTLAB_SCRATCH)/
	$(UV) run python scripts/build_faultlab.py --data-dir data/raw --out-dir $(FAULTLAB_SCRATCH)
	for suite in dev val test; do cp $(FAULTLAB_SCRATCH)/$$suite/*.parquet benchmarks/scenarios/$$suite/; done
	$(MAKE) faultlab-verify

faultlab-verify:  ## P2 gate — determinism, labels, base rate, coverage, holdout, seal (section 9.4)
	$(UV) run python scripts/verify_faultlab.py --out-dir benchmarks/scenarios --data-dir data/raw

bench-baselines:  ## P3 gate — the baseline ladder (section 14.3)
	$(UV) run python scripts/bench_baselines.py 		--scenarios benchmarks/scenarios --out benchmarks/results 		--data-manifest data/MANIFEST.json

bench-channels:  ## P4 gate - each section 10.5 channel benchmarked individually
	$(UV) run python scripts/bench_channels.py 		--scenarios benchmarks/scenarios --raw data/raw 		--out benchmarks/results --data-manifest data/MANIFEST.json

bench-ablation:  ## P5 gate — the section 14.3 ablation table
	$(UV) run python scripts/bench_ablation.py --scenarios benchmarks/scenarios --raw data/raw --out benchmarks/results --data-manifest data/MANIFEST.json

bench-offsets:  ## P9 — ADR-0084: isolated calibration offsets, fixed horizon, chance control
	$(UV) run python scripts/bench_offsets.py --raw data/raw --model-dir models/current --out benchmarks/results --data-manifest data/MANIFEST.json

bench-guard:  ## P5 gate — the section 14.3 "+ Extreme-Event Guard" row
	$(UV) run python scripts/bench_guard.py --scenarios benchmarks/scenarios --raw data/raw --out benchmarks/results --data-manifest data/MANIFEST.json

train:  ## P7 — fit the engine once and write the bundle the service loads (ADR-0049)
	$(UV) run python scripts/train_bundle.py --raw data/raw --scenarios benchmarks/scenarios --out models/current

bench-isd:  ## P5 gate — the section 14.4 real-label evaluation against NOAA ISD flags
	$(UV) run python scripts/bench_isd.py --scenarios benchmarks/scenarios --raw data/raw --isd data/isd --out benchmarks/results --data-manifest data/MANIFEST.json

bench-calibration:  ## P5 gate — the section 11.1 isotonic calibration row
	$(UV) run python scripts/bench_calibration.py --scenarios benchmarks/scenarios --raw data/raw --out benchmarks/results --data-manifest data/MANIFEST.json

bench-holdout:  ## P5 gate — the section 14.1 station-holdout split
	$(UV) run python scripts/bench_holdout.py --scenarios benchmarks/scenarios --raw data/raw --out benchmarks/results --data-manifest data/MANIFEST.json

bench-correction:  ## P6 gate — the section 13.4 correction benchmark against five named baselines
	$(UV) run python scripts/bench_correction.py --scenarios benchmarks/scenarios --raw data/raw --out benchmarks/results --data-manifest data/MANIFEST.json

bench-root-cause:  ## P6 gate — section 12.1 stage 1 against stage 2 on the sealed test set
	$(UV) run python scripts/bench_root_cause.py --scenarios benchmarks/scenarios --raw data/raw --out benchmarks/results --data-manifest data/MANIFEST.json

bench-report:  ## P9 — generate docs/BENCHMARKS.md from results JSON
	$(UV) run python scripts/bench_report.py --results benchmarks/results \
		--out docs/BENCHMARKS.md --figures docs/figures

bench-era5-decision:  ## ADR-0088 section 4 - Channel F's ship decision, as ADR-0089 recorded it
	$(UV) run python scripts/bench_era5_decision.py 		--current benchmarks/results/era5-trial/20260925T232259Z-isolated_offsets.json 		--first benchmarks/results/20260925T175200Z-isolated_offsets.json 		--out-dir benchmarks/results/era5-trial

bench-all:  ## P9 — the single run: every benchmark at one clean commit, then the report
	@test -z "$$(git status --porcelain)" || { echo "bench-all: the tree is dirty; commit first so git_sha names these numbers" >&2; exit 1; }
	$(MAKE) data-verify faultlab-verify train
	$(MAKE) bench-baselines bench-channels bench-ablation bench-guard bench-calibration bench-holdout bench-isd bench-correction bench-root-cause bench-offsets
	$(MAKE) bench-report

## ---------------------------------------------------------------------------

clean:  ## Remove build and test caches, never data or models
	rm -rf .pytest_cache .ruff_cache .mypy_cache .coverage htmlcov
	find . -type d -name __pycache__ -not -path "./.venv/*" -exec rm -rf {} + 2>/dev/null || true
