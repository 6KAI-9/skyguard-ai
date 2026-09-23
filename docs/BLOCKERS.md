# BLOCKERS — escalations

Written only when the 3-strike repair loop (CLAUDE.md / ROADMAP.md §1) fails on a task. Human
reads this and replies inline. Each entry: exact failing command, full traceback, the 3
hypotheses tried and why each failed, a minimal repro snippet, and exactly what human input is
needed to unblock. Resolved entries stay in the file with a `RESOLVED` marker and how — this
file is a log, not a todo list to be emptied.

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
