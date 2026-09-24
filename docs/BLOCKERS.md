# BLOCKERS — escalations

Written only when the 3-strike repair loop (CLAUDE.md / ROADMAP.md §1) fails on a task. Human
reads this and replies inline. Each entry: exact failing command, full traceback, the 3
hypotheses tried and why each failed, a minimal repro snippet, and exactly what human input is
needed to unblock. Resolved entries stay in the file with a `RESOLVED` marker and how — this
file is a log, not a todo list to be emptied.

---

## RESOLVED 2026-09-25 — 2026-09-24 — live detection misses faults the benchmark catches, and three smaller defects

**Resolved 2026-09-25, at P9.0 (ADR-0083).** The human chose to investigate before the sealed run.
All four findings had a root cause and each is fixed with a test that failed first: (1, 2) the
live window's climatology z was null because the expanding reference had no history behind a
169-hour window, so serving was a calmer detector than the benchmarked one — the bundle now
carries each station's history and a live window scores identically to whole-record scoring;
(3) the flag now floors severity at WATCH through a new `Anomaly.flagged` contract field, and a
FROZEN or MISSING fault is attributed by its run rather than by what moved beside it; (4) the
stream claims its cursor before awaiting ingest. Two defects were found on the way and fixed: a
humidity above saturation was refused at the API and killed the stream. **One question is not
resolved and moves to P9 as a decision:** the benchmark's offset event metric credits stacked
tail offsets, so it cannot say whether an isolated offset is detected — and on the demo station
most are not. Hypotheses (a) and (c) below were right in kind; (b) was not the cause.

**Found at P8.3 task 7**, driving FaultLab against a live stack for P8's gate
(`scripts/smoke_stack.py`: fresh SQLite, seeded, simulator replaying AWS-001 at 0.3 s, the trained
bundle in `models/current`). Not a frontend defect; recorded here because it needs a human
decision about P5/P7 work, and CLAUDE.md forbids blocking the build on one stuck task.

**Exact commands.**

```bash
uv run python scripts/smoke_stack.py &
curl -X POST localhost:8000/api/v1/faultlab/inject -H 'Content-Type: application/json' \
  -d '{"station_id":"AWS-001","fault_type":"CALIBRATION_OFFSET","severity_band":"gross","variable":"temperature"}'
# then poll GET /api/v1/alerts and GET /api/v1/stations/AWS-001/history?hours=120
```

**What was observed** (live verdicts read off `/api/v1/ws/live`):

1. **A gross calibration offset raised no alert in ~100 faulted readings.** Temperature shifted
   +4.7 °C from 03:00 onward; every fused score stayed between 0.007 and 0.066 against an operating
   point of 0.252; per-channel evidence on the offset readings was statistical ≤ 0.26, temporal
   ≤ 0.25, coherence ≤ 0.19, persistence 0. **The P5 ablation run detected every CALIBRATION_OFFSET event** under the learned fusion,
   full system (`results.learned.full.event.by_fault_type.CALIBRATION_OFFSET` in `benchmarks/results/20260914T145104Z-ablation.json`). That gap is the finding.
2. **A gross temperature spike (+14.8 °C with RH pinned at saturation) scored 0.081.** Temporal evidence
   0.71, coherence 0.61, and the guard named `incoherent_with_companions`, `isolated_sample` and
   `implausible_rate_of_change` — yet the fused score stayed under the operating point. This one is
   **consistent with the benchmark**, which detected only a minority of SPIKE events under the
   learned fusion (`results.learned.full.event.by_fault_type.SPIKE` in `benchmarks/results/20260914T145104Z-ablation.json`), and fewer than under the fixed weights. §15.1's worked example is a spike, so the demo
   narrative and the measured model disagree.
3. **An injected frozen humidity fault raised an alert whose severity is `NORMAL` and whose
   faulty variable is `temperature`.** An alert labelled NORMAL contradicts itself, and the
   attribution names the wrong variable.
4. **The injection ack's `starts_at` is one reading early.** A gross offset acknowledged as
   starting at 02:00 first appears in the 03:00 reading.

**Hypotheses, none yet tested to a conclusion.**

- *(a) Batch versus online scoring.* The benchmark scores whole series offline; ingest rebuilds
  a 168-hour window around each new reading (ADR-0055). Channels that accumulate over an event —
  persistence's CUSUM above all — may see a different series live than in the benchmark, and
  persistence reads 0 on the offset readings.
- *(b) Reference or scale mismatch.* The live window's normalising references may differ from the
  fitted station references the benchmark used, compressing evidence.
- *(c) Severity and alerting are decided by different rules.* Finding 3 suggests the severity
  band and the alert operating point are computed separately and can disagree.

**What was done instead.** Nothing in the model, fusion or thresholds was touched — tuning the
operating point to make a demo fire is exactly the move §1.1 exists to forbid. The frontend now
measures FaultLab latency to the alert itself rather than to a severity label (finding 3), and
P8's gate test injects the fault the live path does catch (a gross frozen value) rather than a
spike. Separately, `/models/status` was found reporting no temporal model while one was serving;
that was a reporting bug, fixed (ADR-0080).

**Human input needed.** Whether to open a backend task to reconcile live detection with the
benchmark (hypotheses a–c), and whether the §19 demo should lead with a spike given finding 2.

---

## RESOLVED 2026-09-24 — 2026-08-30 — `make docker-build` cannot run: WSL is not installed

**Resolved 2026-09-24, at P8.1 task 8.** The Docker engine is now running on this machine (server
29.8.0, Compose v5.5.1). `make docker-build` exited 0 for the first time in the project's history,
building both the backend and the frontend image, after the frontend's compose profile and the
Makefile guard that enforced its removal were taken out (ADR-0075). `docker compose up --wait`
brought `db`, `backend` and `frontend` up healthy; the backend ran Alembic's three migrations
against PostgreSQL, the first time that branch has executed. The entry is kept below as the log
of how the blocker was diagnosed.

**2026-08-31 update — the human has explicitly deferred this**, not asked for it to be chased:
WSL/Docker install is deliberately postponed until it becomes a hard necessity, i.e. the P9 exit
gate (`docker compose up --build` on a clean clone). Nothing before P9 needs it — data acquisition,
FaultLab, features, channels, fusion, the backend service, and the frontend all run against
`make ci-python` and `pytest` directly. **Do not re-raise this as urgent in the meantime**; it stays
open and P0 stays untagged (§1.1: no phase green without its gate's exit code 0), but that is now
accepted and expected, not a blocker being worked around. Re-surface it only at the P9 boundary or
if the human asks.

**Task:** §0.5 task 7 (Docker skeleton) and the **P0 exit gate**. The skeleton itself is written;
this blocks *verifying* it and blocks tagging P0 green.

**Exact failing command:** `make ci` → `make docker-build` → `docker compose build`

```
 Image skyguard-backend Building
Error response from daemon: Docker Desktop is unable to start

make: *** [Makefile:102: docker-build] Error 1
EXIT=2
```

**Not a traceback — this fails outside Python.** Supporting evidence, in full:

```
$ docker version
Client: Version 29.7.2, API 1.55, OS/Arch windows/amd64, Context: desktop-linux
Error response from daemon: Docker Desktop is unable to start

$ docker context ls
default          npipe:////./pipe/docker_engine
desktop-linux *  npipe:////./pipe/dockerDesktopLinuxEngine   (Docker Desktop)

$ wsl -l -v
The Windows Subsystem for Linux is not installed. You can install by running 'wsl.exe --install'.
```

**Diagnosis.** Docker Desktop is installed and its processes are running (`com.docker.backend`,
several `Docker Desktop`), but this is Windows 11 **Home**, which has no Hyper-V backend. Docker
Desktop there can only run its Linux engine on **WSL 2**, and WSL is absent. The engine therefore
never comes up, and every `docker` command that needs the daemon returns "unable to start".

**Hypotheses ruled out, with what ruled them out:**

1. *Docker is not installed* — the state `docs/STATE.md` recorded until now. Ruled out: the CLI
   answers with a version, and eleven Docker Desktop processes are running. Somebody installed it
   after the toolchain commit.
2. *The daemon is merely stopped and needs starting* — ruled out: Docker Desktop is already running
   and still reports "unable to start", so this is a failure to initialise, not a service that was
   never launched. Starting it again changes nothing.
3. *The CLI is talking to the wrong endpoint* — ruled out: `desktop-linux` is the active context and
   is the correct Docker Desktop named pipe. The alternative `default` endpoint is for a native
   engine that does not exist on this machine.

**What is needed from a human — three steps, one restart:**

1. In an **elevated** PowerShell: `wsl --install` (installs WSL 2 and a default distro).
2. **Restart the machine.** WSL's kernel components need it.
3. Start Docker Desktop, wait for it to report "Engine running", then from `skyguard-ai/`:
   `make docker-build`.

An agent cannot do step 1 — it needs a UAC elevation prompt — and cannot do step 2 at all.

**Why this is filed before the 3-strike loop ran its course.** ROADMAP §1 files a blocker after
three failed repair attempts. There is nothing to attempt here: the missing component is installed
by an elevated installer and activated by a reboot, so a second and third cycle would only re-prove
the first. The three hypotheses above were ruled out by evidence rather than by attempts.

**What is NOT blocked.** Everything else. `make ci-python` is green (ruff, format, mypy, 50 tests,
provenance), and the frontend targets skip cleanly. Only the container step and the P0 phase tag
wait on this. Day-2 API contract work can proceed in parallel.

---

*No other open blockers.*
