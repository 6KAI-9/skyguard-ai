# P9 · Benchmark + package — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking.

**Goal:** Re-measure the final engine once, from one commit, generate `docs/BENCHMARKS.md` and its
figures from the results JSON, and package the system so `docker compose up --build` serves it on a
clean clone.

**Architecture:** "Opened once" means what ADR-0018 and ADR-0045 already say: the seal makes a
changed suite detectable, and nothing is chosen by looking at `test`. P9's run is therefore every
`bench-*` target re-run at one clean commit, and a report generator that **refuses** results from
mixed commits, so "one run" is enforced by code rather than by memory. The report and its SVG
figures are generated; no metric is typed by hand (§14.6).

**Tech Stack:** Python 3.12, Polars, `uv`, GNU make, Docker Compose. Figures are hand-written SVG:
no plotting dependency is added (CLAUDE.md: a dependency needs a recorded justification, and none
is needed).

**Spec:** `docs/ROADMAP.md` §14.6, §17.2's P9 row; `docs/STATE.md` §P9 ledger; ADR-0018, ADR-0083
to ADR-0085.

## Global Constraints

- **Never hand-write a metric into any document.** `BENCHMARKS.md` carries `<!-- GENERATED — DO NOT EDIT -->` on line 1; `scripts/check_number_provenance.py` must pass on every doc.
- **Never modify `data/raw/` or `benchmarks/scenarios/test/`.** `make faultlab-verify` must pass before and after the run.
- **Nothing is tuned between the run and the report.** If a number is disappointing it is reported (ADR-0085 is the precedent).
- **No single headline number** (§14.2): every table is stratified or side by side.
- Files under 400 lines; conventional commits; each commit message ends with the attribution line.
- Timestamps UTC, ISO 8601, timezone-aware.

## Review Focus

- **Results from two commits in one report** — the generator must refuse, naming each kind and its SHA; a reader would otherwise compare an old ablation against a new ladder. Pinned in Task 2.
- **A kind with no results file** — the generator must fail naming the missing kind, not render a table with a row quietly absent. Pinned in Task 2.
- **A `None` metric** (a rung that never flagged has no median delay) — rendered as `—`, never `0` or `None`. Pinned in Task 2.
- **A dirty working tree during the run** — `make bench-all` must refuse to start, because `git_sha` would name a commit the numbers did not come from. Pinned in Task 3.
- **A gapped station** (one of the nine is short a few dozen hours) — the ladder and the channel runner must score the same rows. Pinned in Task 1.

---

### Task 1: The ladder scores the same hourly grid as the channel runner

STATE open item 10: `bench_baselines._score_suite` reads each suite raw while `bench_channels`
regularises the grid, so §14.3's two tables are not scored over identical rows for the gapped
station. "Align both at the single P9 benchmark run."

**Files:**
- Modify: `scripts/bench_baselines.py` (`_score_suite`, the `pl.read_parquet(... f"{station}.parquet")` line)
- Test: `backend/tests/unit/test_bench_baselines.py` (create)

**Interfaces:**
- Consumes: `app.eval.harness.on_regular_hourly_grid(pl.DataFrame) -> pl.DataFrame`, `app.eval.baselines.Rung`.
- Produces: unchanged `_score_suite` signature.

- [x] **Step 1: Write the failing test**

```python
"""STATE item 10: the ladder and the channel runner score the same hourly grid."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import bench_baselines
import polars as pl

from app.eval.baselines import Rung

UTC = dt.UTC


def test_a_gapped_station_is_scored_on_the_complete_grid(tmp_path: Path) -> None:
    start = dt.datetime(2024, 1, 1, tzinfo=UTC)
    hours = [h for h in range(48) if h not in (10, 11, 12)]  # a three-hour gap
    frame = pl.DataFrame(
        {
            "station_id": ["AWS-001"] * len(hours),
            "time": [start + dt.timedelta(hours=h) for h in hours],
            "temperature": [20.0] * len(hours),
            "pressure": [1010.0] * len(hours),
            "humidity": [60.0] * len(hours),
        }
    )
    frame.write_parquet(tmp_path / "AWS-001.parquet")
    pl.DataFrame(
        schema={
            "station_id": pl.String, "variable": pl.String, "fault_type": pl.String,
            "severity_band": pl.String, "t_start": pl.Datetime("us", "UTC"),
            "t_end": pl.Datetime("us", "UTC"), "injected_magnitude": pl.Float64,
            "scenario_id": pl.String, "seed": pl.Int64,
        }
    ).write_parquet(tmp_path / "AWS-001.labels.parquet")  # fmt: skip
    rows_seen: list[int] = []
    rung = Rung(
        "probe", "Probe", lambda f, seed: rows_seen.append(f.height) or pl.Series([0.0] * f.height)
    )

    bench_baselines._score_suite(tmp_path, ["AWS-001"], rung)

    assert rows_seen == [48]
```

- [x] **Step 2: Run it and watch it fail**

Run: `uv run pytest backend/tests/unit/test_bench_baselines.py -q`
Expected: FAIL, `assert [45] == [48]`.

- [x] **Step 3: Regularise the grid**

In `_score_suite` replace `observations = pl.read_parquet(suite_dir / f"{station}.parquet")` with
`observations = on_regular_hourly_grid(pl.read_parquet(suite_dir / f"{station}.parquet"))` and add
`on_regular_hourly_grid` to the existing `app.eval.harness` import. Add a one-line comment citing
STATE item 10.

- [x] **Step 4: Run it and watch it pass**

Run: `uv run pytest backend/tests/unit/test_bench_baselines.py -q` → PASS.

- [x] **Step 5: Commit** — `fix: the ladder scores the complete hourly grid, as the channel runner does`; tick STATE item 10.

---

### Task 2: `make bench-report` generates `BENCHMARKS.md` and its figures

**Files:**
- Create: `scripts/bench_report.py` (loading, the one-commit rule, the markdown)
- Create: `scripts/report_figures.py` (hand-written SVG bar charts)
- Modify: `Makefile` (`bench-report` stops being a stub)
- Test: `backend/tests/unit/test_bench_report.py`

**Interfaces:**
- Produces:
  - `REQUIRED_KINDS: tuple[str, ...]` = `("baselines", "channels", "ablation", "guard", "calibration", "holdout", "isd", "correction", "root_cause", "isolated_offsets")`
  - `class MixedCommitError(ValueError)`, `class MissingResultError(ValueError)`
  - `latest_results(results_dir: Path) -> dict[str, Path]` — newest file per kind by the `YYYYMMDDTHHMMSSZ-` prefix; raises `MissingResultError` naming absent kinds.
  - `load(paths: dict[str, Path]) -> dict[str, dict[str, Any]]`
  - `require_one_commit(results: dict[str, dict[str, Any]]) -> str` — the shared `git_sha`, else `MixedCommitError` listing `kind: sha`.
  - `render(results, paths) -> str` — the whole markdown, `<!-- GENERATED — DO NOT EDIT -->` on line 1.
  - `report_figures.bar_chart(title: str, bars: list[tuple[str, float]], *, maximum: float = 1.0) -> str` and `report_figures.paired_bar_chart(title: str, groups: list[tuple[str, float, float]], labels: tuple[str, str]) -> str` — SVG strings.
  - `main(argv: list[str] | None = None) -> int` with `--results`, `--out` (default `docs/BENCHMARKS.md`), `--figures` (default `docs/figures`).

- [x] **Step 1: Write the failing tests**

```python
"""§14.6: BENCHMARKS.md is generated, from one commit, and never invents a number."""

from __future__ import annotations

import json
from pathlib import Path

import bench_report
import pytest
import report_figures

from app.eval.isolated_offsets import summarise


def _write(results_dir: Path, stamp: str, kind: str, sha: str = "abc123") -> Path:
    path = results_dir / f"{stamp}-{kind}.json"
    path.write_text(json.dumps({"kind": kind, "git_sha": sha, "results": {}}), encoding="utf-8")
    return path


def test_the_newest_file_of_each_kind_is_chosen(tmp_path: Path) -> None:
    for kind in bench_report.REQUIRED_KINDS:
        _write(tmp_path, "20260901T000000Z", kind)
    newer = _write(tmp_path, "20260925T000000Z", "ablation")

    assert bench_report.latest_results(tmp_path)["ablation"] == newer


def test_a_missing_kind_is_named_not_skipped(tmp_path: Path) -> None:
    for kind in bench_report.REQUIRED_KINDS[1:]:
        _write(tmp_path, "20260901T000000Z", kind)

    with pytest.raises(bench_report.MissingResultError, match=bench_report.REQUIRED_KINDS[0]):
        bench_report.latest_results(tmp_path)


def test_results_from_two_commits_are_refused(tmp_path: Path) -> None:
    results = {"ablation": {"git_sha": "aaa"}, "guard": {"git_sha": "bbb"}}

    with pytest.raises(bench_report.MixedCommitError, match="ablation: aaa"):
        bench_report.require_one_commit(results)


def test_one_commit_is_returned() -> None:
    assert bench_report.require_one_commit({"a": {"git_sha": "x"}, "b": {"git_sha": "x"}}) == "x"


def test_a_missing_number_renders_as_a_dash_never_zero() -> None:
    assert bench_report.number(None) == "—"
    assert bench_report.number(0.0) == "0.000"


def test_the_offset_table_sets_detection_beside_chance() -> None:
    from app.eval.isolated_offsets import OffsetEvent

    events = [OffsetEvent("AWS-001", "pressure", "gross", 0, None, True)]
    text = bench_report.offsets_section({"results": summarise(events)})

    assert "| pressure | gross |" in text
    assert "ADR-0085" in text


def test_the_report_is_generated_and_passes_the_provenance_check(tmp_path: Path) -> None:
    text = bench_report.header("abc123", {"ablation": Path("x-ablation.json")})
    out = tmp_path / "BENCHMARKS.md"
    out.write_text(text, encoding="utf-8")

    assert text.splitlines()[0] == "<!-- GENERATED — DO NOT EDIT -->"
    assert "abc123" in text


def test_a_bar_chart_is_valid_svg_with_one_bar_per_value() -> None:
    svg = report_figures.bar_chart("t", [("a", 0.5), ("b", 1.0)])

    assert svg.startswith("<svg") and svg.rstrip().endswith("</svg>")
    assert svg.count('<rect class="bar"') == 2


def test_a_bar_outside_the_axis_is_refused() -> None:
    with pytest.raises(ValueError, match="outside"):
        report_figures.bar_chart("t", [("a", 1.5)])
```

- [x] **Step 2: Run them and watch them fail** — `uv run pytest backend/tests/unit/test_bench_report.py -q` → ImportError on `bench_report`.

- [x] **Step 3: Implement `scripts/report_figures.py`**

Two pure functions returning SVG strings: a horizontal bar chart (one `<rect class="bar">` per value,
label and value text beside each, `viewBox` sized from the row count, colours via a `<style>` block
using `currentColor` so the figure reads in light and dark), and a paired chart drawing two bars per
group (detection, chance). Both raise `ValueError("... outside [0, maximum]")` for a value below 0 or
above `maximum`, and render `None` as an empty bar with the label `—`.

- [x] **Step 4: Implement `scripts/bench_report.py`**

`latest_results`, `load`, `require_one_commit`, `number`, `header` and one function per section, each
taking the loaded result dict and returning markdown:

| Section | Source keys |
|---|---|
| Provenance | every file: `kind`, filename, `generated_at`, `scenario_suite_digest`; the one `git_sha` |
| §14.3 ladder, channels, ablation, guard | `results.<row>.pointwise.{precision,recall,f1}`, `average_precision`, `false_alarm_rate_per_station_day`, `event.detection_rate`, `extreme_preservation.preservation_rate`; ablation uses `results.learned.*` and `results.fixed.*`, guard `results.learned.{ungated,guarded}` |
| Ablation verdicts | `verdicts.<channel>.redundant` and `.rule` |
| §11.1 calibration | `results.learned.{uncalibrated,crossfit}.calibration.{brier,expected_calibration_error}` |
| §14.1 station holdout | `results.learned.pooled_shipping` (same row renderer) |
| §14.4 real labels | `results.learned.guarded.pooled.{detection_rate,base_rate,enrichment,p_value}` |
| §13.4 correction | `results.table.<variable>.<fault>.<band>.gate.{auto_mae,best_baseline_mae,auto_rate}` |
| §12.1 root cause | `results.suites.test.tree.macro_f1`, `.stage2.macro_f1`, `.comparison.{difference,lower}`, `results.ships` |
| Isolated offsets | `results.by_variable_and_band.<var>.<band>.{detection_rate,chance_rate,events,median_delay_hours}`, followed by a fixed paragraph citing ADR-0083 §6 and ADR-0085 — words only |

`render` joins the header, every section and figure links (`figures/ablation_event_detection.svg`,
`figures/isolated_offsets.svg`). `main` loads, calls `require_one_commit`, writes the markdown with
`newline="\n"` and each SVG with `newline="\n"`, then runs `check_number_provenance.main([out])` and
returns its exit code. Keep the file under 400 lines; if it crosses, move the section renderers to
`scripts/report_sections.py`.

- [x] **Step 5: Wire the target** — `bench-report:` becomes `$(UV) run python scripts/bench_report.py --results benchmarks/results --out docs/BENCHMARKS.md --figures docs/figures`.

- [x] **Step 6: Run the tests** → PASS. Then `make bench-report` against the *current* results: it
must exit non-zero with `MixedCommitError`, because today's results span many commits. That failure
is the feature; record it in the commit message.

- [x] **Step 7: Commit** — `feat: bench-report generates BENCHMARKS.md from one commit's results, or refuses`.

---

### Task 3: The single run

**Files:**
- Modify: `Makefile` (a `bench-all` target and its `.PHONY` entry)
- Produces: one results file per kind in `benchmarks/results/`, `docs/BENCHMARKS.md`, `docs/figures/*.svg`

- [x] **Step 1: Add `bench-all`** — refuses on a dirty tree, verifies the seals, retrains, runs every benchmark, reports:

```make
bench-all:  ## P9 — the single run: every benchmark at one clean commit, then the report
	@test -z "$$(git status --porcelain)" || { echo "bench-all: the tree is dirty; commit first so git_sha names these numbers" >&2; exit 1; }
	$(MAKE) data-verify faultlab-verify train
	$(MAKE) bench-baselines bench-channels bench-ablation bench-guard bench-calibration bench-holdout bench-isd bench-correction bench-root-cause bench-offsets
	$(MAKE) bench-report
```

- [x] **Step 2: Prove the guard** — touch an untracked file, run `make bench-all`, expect exit 1 with the message; delete the file.

- [x] **Step 3: Commit the target**, then run `make bench-all` from the clean tree. Capture exit code.
Expected: 0. If a benchmark fails, stop: that is a defect, diagnose it with superpowers:systematic-debugging before anything is re-run.

- [x] **Step 4: Verify** — `make faultlab-verify` still exits 0 (the seal is unchanged);
`uv run python scripts/check_number_provenance.py` exits 0; open `docs/BENCHMARKS.md` and confirm
line 1 is the generated marker and the provenance table names one SHA.

- [x] **Step 5: Commit** — `docs: P9's single benchmark run - every result from <sha>, BENCHMARKS.md generated`,
with the results, `docs/BENCHMARKS.md` and `docs/figures/`. Tick the STATE item.

---

### Task 4: Packaging — decision first (human), then the clean-clone gate

STATE open item 17 must be settled by ADR before this task's code. Facts the decision rests on:
`data/raw/` and `models/` are gitignored, so a clean clone has neither; serving needs only the
bundle (which now carries station histories), `data/demo/`, the station seed and
`benchmarks/scenarios/` for FaultLab's listing. Fitting inside the image is therefore impossible
without the raw record. And `docker compose up --build` pulls base images and packages, so "no
network" can only mean at **run** time unless images and caches are pre-pulled.

- [ ] **Step 1: Ask the human** (AskUserQuestion): how the bundle ships (Git LFS, committed plainly,
or built by `make train` before `compose up` with `data/raw` vendored), and whether the gate's "no
network" means at run time or at build time too.
- [ ] **Step 2: Record the answer as ADR-0086.**
- [ ] **Step 3: Write the failing test** — extend `backend/tests/integration/test_compose_topology.py`
with an assertion matching the decision (for a shipped bundle: the backend service mounts or copies
`models/current` and sets `SKYGUARD_MODEL_DIR`; the simulator source is `data/demo/AWS-001-2024.parquet`).
- [ ] **Step 4: Implement** the compose/Dockerfile change the ADR names; `make docker-build` exit 0.
- [ ] **Step 5: The gate** — `git clone` the repo into a scratch directory, follow only the README's
steps, `docker compose up --build --wait`, then `curl localhost:8000/health` and
`curl localhost:8000/api/v1/health` (expect `"ready": true`) and the frontend port 200. Capture every
exit code. Requires Docker Desktop running (it was not on 2026-09-25).
- [ ] **Step 6: Commit** and tick STATE.

---

### Task 5: README

**Files:** Modify: `README.md`

- [ ] **Step 1:** Rewrite around what a judge does first: what SkyGuard is (one paragraph from CLAUDE.md
"What this is"), how to run it (Task 4's exact steps), the five pages, FaultLab, and **where the numbers
are** — a link to `docs/BENCHMARKS.md`, never a copied number. A **Limitations** section leads with
ADR-0085 (isolated temperature and pressure offsets) in words, then the India boundary deferral
(ADR-0078). Wording rules: "aligned with WMO-No.8 principles", never "WMO-compliant"; trust score is
"a product-level reliability index".
- [ ] **Step 2:** `uv run python scripts/check_number_provenance.py README.md` → exit 0.
- [ ] **Step 3:** Commit; tick STATE; run `make ci` (Docker up) → exit 0; then the phase gate from
Task 4 Step 5 → exit 0; tag `phase-9-green` with the gate command in the message.
