# P8.1 · Frontend Foundation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Stand up the SkyGuard console's foundation — a vendored official India boundary, a Next.js app that satisfies the never-exercised Dockerfile, a generated API client, design tokens, the null-rendering primitive, and the live data spine — so that P8.2 can build the Command Centre on top without inventing any of it.

**Architecture:** Next.js App Router as shell only; all data client-owned (TanStack Query for reads, one Zustand store fed by one WebSocket, WS frames patching the query cache). No server-side data fetching. Types generated from the frozen contract, never hand-written.

**Tech Stack:** Next.js (App Router, `output: "standalone"`), TypeScript, Tailwind, TanStack Query, Zustand, Framer Motion, Vitest, `openapi-typescript`.

**Spec:** `docs/P8_FRONTEND_SPEC.md`

## Global Constraints

Copied from the spec and from `CLAUDE.md`. Every task's requirements implicitly include these.

- **No network in the demo path** (ROADMAP §3). Fonts, map geometry and every asset are bundled and self-hosted. A `fonts.googleapis.com` reference is the same defect class as a map tile CDN.
- **API types are generated from `contracts/openapi.json`**, never hand-written (§8, ADR-0010).
- **Null means "never assessed" and must never render as a default** (ADR-0060).
- **No dependency without a one-line justification in `docs/DECISIONS.md`** (§1.1).
- **Never weaken, skip, `xfail` or narrow a failing test to make a suite pass** (§1.1).
- **Never hand-write a metric into any document** (§14.6).
- **Conventional commits**, one per green task. Never `git commit --no-verify`.
- **Files under 400 lines** (§8); split by responsibility when crossed.
- **Palette:** dark muted instrument panel. Green→amber→orange→red is **only** ever station state. Blue is the single accent. No gradient chrome, no glass, no bloom, no drop shadows on cards.
- **Run Makefile gates from Git Bash** on this machine, never the PowerShell tool (`docs/STATE.md` records why).

---

## File Structure

| Path | Responsibility |
|---|---|
| `data/geo/india.topo.json` | Vendored official boundary geometry |
| `data/GEO_MANIFEST.json` | Checksum + provenance for the above |
| `backend/tests/integration/test_geo_manifest.py` | Proves the vendored file matches its checksum and parses |
| `frontend/next.config.ts` | `output: "standalone"` — Dockerfile precondition 1 |
| `frontend/public/.gitkeep` | Dockerfile precondition 2 |
| `frontend/src/lib/api/generated.ts` | Generated from the contract. Never edited by hand |
| `frontend/src/lib/api/client.ts` | Base URL, fetch wrapper, typed helpers |
| `frontend/src/styles/tokens.css` | Design tokens — the only place a colour literal appears |
| `frontend/src/components/state/Figure.tsx` | The null rule, enforced once |
| `frontend/src/lib/live/buffer.ts` | Capped ring buffer |
| `frontend/src/lib/live/store.ts` | Zustand store: verdicts, alerts, gaps, connection state |
| `frontend/src/lib/live/socket.ts` | One WebSocket, one reconnect policy |
| `frontend/src/lib/live/patch.ts` | WS frame → TanStack Query cache |
| `Makefile` | `frontend-contract-verify` target |

**Task order is dependency order.** Task 2 is the commit that makes Docker critical (spec §12) — it is called out in its own step.

---

### Task 1: Vendor an officially-approved India boundary

**Files:**
- Create: `data/geo/india.topo.json`, `data/GEO_MANIFEST.json`, `backend/tests/integration/test_geo_manifest.py`
- Modify: `docs/DECISIONS.md` (append ADR-0069)

**Interfaces:**
- Consumes: nothing.
- Produces: `data/geo/india.topo.json` (TopoJSON, WGS84 lon/lat), and `data/GEO_MANIFEST.json` with keys `source_url`, `source_authority`, `licence`, `retrieved_at`, `sha256`, `bounds`.

**Why first:** the spec names it the single remaining blocker, and it is the only task here depending on something outside the repository.

- [ ] **Step 1: Identify a candidate and record it before downloading**

Search order, most authoritative first. **Do not download before recording which one you chose and why.**
1. Survey of India (`surveyofindia.gov.in`) — the national mapping authority; its depiction is definitionally approved.
2. `data.gov.in` — Government of India open data portal; check the publishing ministry.
3. Any other source is **not** acceptable for the national outline. Community datasets (OSM extracts, `datameet/maps`, Natural Earth) are widely used and are **not** officially approved.

Record the chosen URL, publishing authority and licence text in a scratch note. If no source with a redistributable licence is found, **stop and escalate to the human** — do not substitute a community file.

- [ ] **Step 2: Write the failing test**

Create `backend/tests/integration/test_geo_manifest.py`:

```python
"""The vendored boundary is the one we checked, and it is where we say it is.

A map is the one artefact in this project that can be politically wrong rather
than merely inaccurate, so the file's identity is asserted the same way
`data/MANIFEST.json` asserts the observation Parquets: by checksum, not trust.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
MANIFEST = REPO / "data" / "GEO_MANIFEST.json"
GEOMETRY = REPO / "data" / "geo" / "india.topo.json"

#: India's extent, generous on every side. A file whose bounds fall outside this
#: is not India, whatever its filename says.
#: <!-- threshold: a sanity envelope, an input, not a measurement -->
LON_MIN, LON_MAX = 67.0, 98.5
LAT_MIN, LAT_MAX = 6.0, 38.0


def test_the_manifest_records_provenance_a_human_can_audit() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    for key in ("source_url", "source_authority", "licence", "retrieved_at", "sha256", "bounds"):
        assert manifest.get(key), f"GEO_MANIFEST.json is missing {key!r}"


def test_the_vendored_geometry_matches_its_checksum() -> None:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    digest = hashlib.sha256(GEOMETRY.read_bytes()).hexdigest()
    assert digest == manifest["sha256"], (
        "the vendored boundary does not match GEO_MANIFEST.json; it was replaced "
        "or corrupted, and a boundary file is not something to accept on trust"
    )


def test_the_geometry_parses_and_covers_india() -> None:
    topology = json.loads(GEOMETRY.read_text(encoding="utf-8"))
    assert topology.get("type") == "Topology", "expected TopoJSON, not GeoJSON"
    assert topology.get("objects"), "TopoJSON carries no objects"

    lon_min, lat_min, lon_max, lat_max = topology["bbox"]
    assert LON_MIN <= lon_min < lon_max <= LON_MAX, f"longitude span {lon_min}..{lon_max}"
    assert LAT_MIN <= lat_min < lat_max <= LAT_MAX, f"latitude span {lat_min}..{lat_max}"


@pytest.mark.parametrize("forbidden", ["openstreetmap", "datameet", "naturalearth"])
def test_the_source_is_not_a_community_dataset(forbidden: str) -> None:
    """Spec section 3: the national outline must be an approved depiction."""
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    haystack = f"{manifest['source_url']} {manifest['source_authority']}".lower()
    assert forbidden not in haystack, (
        f"{forbidden} is a community dataset; the national outline must come from an "
        f"officially-approved depiction"
    )
```

- [ ] **Step 3: Run it and watch every test fail**

```bash
cd /c/SIH/skyguard-ai && uv run pytest backend/tests/integration/test_geo_manifest.py -q
```

Expected: FAIL — `FileNotFoundError` on `GEO_MANIFEST.json`.

- [ ] **Step 4: Download, convert to TopoJSON if needed, write the manifest**

Place the file at `data/geo/india.topo.json`. If the source ships GeoJSON, convert with `npx -y topojson-server@3 geo2topo` and record the conversion in the manifest's `notes` key. Then write `data/GEO_MANIFEST.json`:

```json
{
  "source_url": "<the exact URL downloaded>",
  "source_authority": "<publishing authority, e.g. Survey of India>",
  "licence": "<licence name and URL>",
  "retrieved_at": "2026-09-23T00:00:00Z",
  "sha256": "<sha256 of data/geo/india.topo.json>",
  "bounds": [0, 0, 0, 0],
  "notes": "<conversion performed, if any>"
}
```

Replace `bounds` with the file's real bbox. Compute the checksum with:

```bash
cd /c/SIH/skyguard-ai && python -c "import hashlib,pathlib;print(hashlib.sha256(pathlib.Path('data/geo/india.topo.json').read_bytes()).hexdigest())"
```

- [ ] **Step 5: Run the tests and watch them pass**

```bash
cd /c/SIH/skyguard-ai && uv run pytest backend/tests/integration/test_geo_manifest.py -q
```

Expected: PASS, 6 passed.

- [ ] **Step 6: Verify the checksum test actually fails when it should**

A gate only observed passing has not been observed working (`docs/STATE.md`'s standing rule).

```bash
cd /c/SIH/skyguard-ai && printf '\n' >> data/geo/india.topo.json && uv run pytest backend/tests/integration/test_geo_manifest.py -q
```

Expected: FAIL on `test_the_vendored_geometry_matches_its_checksum`. Then restore:

```bash
cd /c/SIH/skyguard-ai && git checkout -- data/geo/india.topo.json && uv run pytest backend/tests/integration/test_geo_manifest.py -q
```

Expected: PASS again.

- [ ] **Step 7: Append ADR-0069**

Append to `docs/DECISIONS.md` a section `## ADR-0069 — the vendored India boundary and why this source`, covering: the source and its authority; the licence and what it permits; why community datasets were rejected (SIH is a Government of India programme and the depiction must be approved); the conversion performed, if any; and the checksum gate that now guards it.

- [ ] **Step 8: Commit**

```bash
cd /c/SIH/skyguard-ai && git add data/geo data/GEO_MANIFEST.json backend/tests/integration/test_geo_manifest.py docs/DECISIONS.md && git commit -m "feat: the India boundary is vendored from an approved source, and checksummed"
```

---

### Task 2: Scaffold Next.js against the Dockerfile's two preconditions

> **THIS IS THE COMMIT WHERE DOCKER BECOMES CRITICAL.** Per spec §12, `frontend/Dockerfile` has never built anything. Tell the human explicitly when this task starts.

**Files:**
- Create: `frontend/package.json`, `frontend/package-lock.json`, `frontend/next.config.ts`, `frontend/tsconfig.json`, `frontend/src/app/layout.tsx`, `frontend/src/app/page.tsx`, `frontend/public/.gitkeep`, `frontend/.gitignore`, `backend/tests/unit/test_frontend_preconditions.py`
- Modify: `docs/DECISIONS.md` (append ADR-0070)

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: a buildable Next.js app rooted at `frontend/`, with `output: "standalone"` and an existing `public/`.

- [ ] **Step 1: Confirm the two gates currently skip**

```bash
cd /c/SIH/skyguard-ai && make frontend-lint && make frontend-build
```

Expected: both print `... frontend/ not scaffolded yet - skipping` and exit 0.

- [ ] **Step 2: Scaffold**

```bash
cd /c/SIH/skyguard-ai && npx -y create-next-app@latest frontend --typescript --tailwind --eslint --app --src-dir --import-alias "@/*" --use-npm --yes
```

If the directory is refused because `Dockerfile` is present, scaffold into a temp directory and move the generated files in — **never delete `frontend/Dockerfile`**.

- [ ] **Step 3: Satisfy Dockerfile precondition 1**

Edit `frontend/next.config.ts` so it reads exactly:

```ts
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Dockerfile precondition 1. Without this `.next/standalone` is never
  // emitted and the runtime stage copies a path that does not exist.
  output: "standalone",
  // Section 3: nothing resolves over the network at demo time. No remote
  // image domains are configured, deliberately.
  images: { remotePatterns: [] },
};

export default nextConfig;
```

- [ ] **Step 4: Satisfy Dockerfile precondition 2**

```bash
cd /c/SIH/skyguard-ai && mkdir -p frontend/public && touch frontend/public/.gitkeep
```

- [ ] **Step 5: Write the precondition test**

Create `backend/tests/unit/test_frontend_preconditions.py`:

```python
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
```

- [ ] **Step 6: Run it**

```bash
cd /c/SIH/skyguard-ai && uv run pytest backend/tests/unit/test_frontend_preconditions.py -q
```

Expected: PASS, 3 passed. (Written after scaffolding, so it verifies rather than drives — correct for asserting properties of generated output.)

- [ ] **Step 7: Confirm the gates now do real work**

```bash
cd /c/SIH/skyguard-ai && make frontend-lint && make frontend-build
```

Expected: both run npm and exit 0. `.next/standalone/` now exists.

- [ ] **Step 8: Confirm the Docker guard fires, and understand why**

```bash
cd /c/SIH/skyguard-ai && make docker-build; echo "EXIT=$?"
```

Expected: **EXIT=1**, with the message about `profiles:` still gating the frontend service. **This is correct behaviour** — the self-removing gate from P0 §0.5 task 7. Do **not** remove `profiles:` here; that is Task 8, which needs a working Docker engine.

- [ ] **Step 9: Append ADR-0070**

Append to `docs/DECISIONS.md` a `## ADR-0070 — the frontend dependency floor` section, one line per dependency the scaffold introduced (`next`, `react`, `react-dom`, `typescript`, `tailwindcss`, `eslint`, `eslint-config-next`, `@types/*`), each with its justification, per §1.1.

- [ ] **Step 10: Commit**

```bash
cd /c/SIH/skyguard-ai && git add frontend docs/DECISIONS.md backend/tests/unit/test_frontend_preconditions.py && git commit -m "feat: the frontend is scaffolded, and the Dockerfile's two preconditions are now tested"
```

- [ ] **Step 11: Tell the human**

Say, verbatim: *"This is the commit spec §12 names. `frontend/package.json` now exists, so `frontend/Dockerfile` can be exercised for the first time. Docker is on the critical path from here — `wsl --install` in an elevated PowerShell, reboot, then `make docker-build`."*

---

### Task 3: Generate the typed API client from the frozen contract

**Files:**
- Create: `frontend/src/lib/api/generated.ts` (generated), `frontend/src/lib/api/client.ts`
- Modify: `frontend/package.json`, `Makefile`, `docs/DECISIONS.md`

**Interfaces:**
- Consumes: Task 2's scaffold.
- Produces: `import type { components } from "@/lib/api/generated"` giving `components["schemas"]["StationSummary"]`; and from `client.ts`: `apiBaseUrl: string`, `getJson<T>(path: string, signal?: AbortSignal): Promise<T>`, `ApiError`, and the aliases `StationSummary`, `AlertSummary`, `InferenceVerdict`.

- [ ] **Step 1: Add the generator**

```bash
cd /c/SIH/skyguard-ai/frontend && npm install --save-dev openapi-typescript
```

Add to `frontend/package.json` scripts:

```json
"gen:api": "openapi-typescript ../contracts/openapi.json -o src/lib/api/generated.ts"
```

- [ ] **Step 2: Generate**

```bash
cd /c/SIH/skyguard-ai/frontend && npm run gen:api
```

- [ ] **Step 3: Add the drift gate**

Add to `Makefile`, immediately after the `contract-verify` target:

```make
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
```

Add `frontend-contract-verify` to the `.PHONY` list on line 21, and to the `ci` target's prerequisites on line 150.

- [ ] **Step 4: Prove the gate fails on drift**

```bash
cd /c/SIH/skyguard-ai && printf '\n// drift\n' >> frontend/src/lib/api/generated.ts && make frontend-contract-verify; echo "EXIT=$?"
```

Expected: **EXIT=1** naming the file. Then restore:

```bash
cd /c/SIH/skyguard-ai/frontend && npm run gen:api && cd .. && make frontend-contract-verify; echo "EXIT=$?"
```

Expected: EXIT=0.

- [ ] **Step 5: Write the client wrapper**

Create `frontend/src/lib/api/client.ts`:

```ts
/**
 * The single place a URL is built. Everything else takes typed data.
 *
 * `NEXT_PUBLIC_API_BASE_URL` names the published host port rather than the
 * compose service, because the browser resolves it — `http://backend:8000`
 * resolves inside the compose network and nowhere else (docker-compose.yml).
 */
import type { components } from "@/lib/api/generated";

export type Schemas = components["schemas"];
export type StationSummary = Schemas["StationSummary"];
export type AlertSummary = Schemas["AlertSummary"];
export type InferenceVerdict = Schemas["InferenceVerdict"];

export const apiBaseUrl =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly path: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, { signal });
  if (!response.ok) {
    // The body is surfaced rather than swallowed: the backend's refusals carry
    // the reason a reading was rejected, and hiding it here would turn a
    // considered refusal into a blank failure.
    const detail = await response.text().catch(() => "");
    throw new ApiError(response.status, path, detail || response.statusText);
  }
  return (await response.json()) as T;
}
```

- [ ] **Step 6: Verify it type-checks**

```bash
cd /c/SIH/skyguard-ai/frontend && npx tsc --noEmit
```

Expected: exit 0, no errors.

- [ ] **Step 7: Append the dependency line and commit**

Add `openapi-typescript` to ADR-0070's list: *"generates the typed client from the frozen contract; §8 and ADR-0010 forbid hand-written API types."*

```bash
cd /c/SIH/skyguard-ai && git add frontend Makefile docs/DECISIONS.md && git commit -m "feat: the API client is generated from the contract, and drift fails the build"
```

---

### Task 4: Design tokens and self-hosted type

**Files:**
- Create: `frontend/src/styles/tokens.css`, `frontend/src/app/fonts.ts`, `backend/tests/unit/test_frontend_offline.py`
- Modify: `frontend/src/app/layout.tsx`, `frontend/package.json`, `docs/DECISIONS.md`

**Interfaces:**
- Consumes: Task 2's scaffold.
- Produces: CSS custom properties `--sg-canvas`, `--sg-surface`, `--sg-rule`, `--sg-text`, `--sg-muted`, `--sg-accent`, `--sg-state-normal`, `--sg-state-watch`, `--sg-state-suspicious`, `--sg-state-critical`, `--sg-state-unknown`; and `fontStack: string` from `fonts.ts`.

- [ ] **Step 1: Write the failing offline test**

Create `backend/tests/unit/test_frontend_offline.py`:

```python
"""Section 3: nothing in the demo path resolves over the network.

A Google Fonts reference is invisible in development and blank on venue wifi -
the same defect class as a map tile CDN, which ROADMAP section 15.3 names as a
demo killer. This asserts it at the source level, before a build.
"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[3]
SRC = REPO / "frontend" / "src"

FORBIDDEN_HOSTS = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "cdn.jsdelivr.net",
    "unpkg.com",
    "cdnjs.cloudflare.com",
    "tile.openstreetmap.org",
    "api.mapbox.com",
)


@pytest.mark.parametrize("host", FORBIDDEN_HOSTS)
def test_no_source_file_references_a_remote_host(host: str) -> None:
    offenders = [
        path.relative_to(REPO).as_posix()
        for path in SRC.rglob("*")
        if path.suffix in {".ts", ".tsx", ".css", ".js", ".jsx"}
        and host in path.read_text(encoding="utf-8", errors="ignore")
    ]
    assert not offenders, (
        f"{host} referenced in {offenders}; section 3 forbids network at demo time"
    )


def test_state_colours_are_declared_once() -> None:
    """Colour literals live in tokens.css and nowhere else, so 'colour means
    state' is enforceable rather than remembered (section 15.4)."""
    tokens = (SRC / "styles" / "tokens.css").read_text(encoding="utf-8")
    for name in (
        "--sg-state-normal",
        "--sg-state-watch",
        "--sg-state-suspicious",
        "--sg-state-critical",
    ):
        assert name in tokens, f"{name} is not declared in tokens.css"
```

- [ ] **Step 2: Run it and watch it fail**

```bash
cd /c/SIH/skyguard-ai && uv run pytest backend/tests/unit/test_frontend_offline.py -q
```

Expected: FAIL — `tokens.css` does not exist.

- [ ] **Step 3: Write the tokens**

Create `frontend/src/styles/tokens.css`:

```css
/*
 * The only file in this application where a colour literal appears.
 *
 * ROADMAP section 15.4: an operations console for meteorologists, dense and calm,
 * legible at three metres, with colour reserved almost entirely for state.
 * The Apple "midnight endurance instrument" system supplies the surface ladder
 * and the elevation rule; four carve-outs are recorded in the spec, section 2.
 *
 * The rule this file exists to make enforceable: the state ramp is the ONLY
 * saturated ink on screen. Chrome is achromatic plus one blue accent, and blue
 * can never be mistaken for a station state.
 */
:root {
  /* Surfaces — a ladder, not a gradient. Elevation is value, never light. */
  --sg-canvas: #111111;
  --sg-stage: #000000;
  --sg-surface: #1a1a1c;
  --sg-control: #333336;

  /* Rules do the work shadows would. No box-shadow on cards, ever. */
  --sg-rule: #2a2a2e;
  --sg-rule-strong: #6e6e73;

  /* Type */
  --sg-text: #f5f5f7;
  --sg-muted: #86868b;
  --sg-on-light: #1d1d1f;

  /* The single accent: focus, links, active state, the INJECT control.
     Blue sits nowhere near the state ramp, so it is never read as status. */
  --sg-accent: #0066cc;
  --sg-accent-hover: #0071e3;

  /* THE STATE RAMP — the only saturated ink in the application. */
  --sg-state-normal: #34d399;
  --sg-state-watch: #fbbf24;
  --sg-state-suspicious: #fb923c;
  --sg-state-critical: #f87171;

  /* "Never assessed" is a value, not an absence. It must not read as healthy. */
  --sg-state-unknown: #4a4a4f;

  /* Radius — cards and media tiles share one value; controls are pills. */
  --sg-radius-card: 28px;
  --sg-radius-control: 980px;
  --sg-radius-badge: 5px;
}
```

- [ ] **Step 4: Self-host the typeface**

```bash
cd /c/SIH/skyguard-ai/frontend && npm install @fontsource-variable/inter
```

Create `frontend/src/app/fonts.ts`:

```ts
/**
 * Inter, bundled — never fetched.
 *
 * Inter is the spec's named substitute for SF Pro. `@fontsource-variable/inter`
 * ships the font files inside node_modules and Next bundles them, so nothing
 * resolves at runtime. `next/font/google` would download at build time and, on a
 * cold cache, at request time — section 3 forbids both in the demo path.
 */
import "@fontsource-variable/inter";

export const fontStack =
  '"Inter Variable", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif';
```

- [ ] **Step 5: Wire tokens and font into the layout**

Replace `frontend/src/app/layout.tsx` with:

```tsx
import type { Metadata } from "next";
import "@/styles/tokens.css";
import "./globals.css";
import { fontStack } from "./fonts";

export const metadata: Metadata = {
  title: "SkyGuard",
  description: "Automatic Weather Station trust layer",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body style={{ fontFamily: fontStack, background: "var(--sg-canvas)", color: "var(--sg-text)" }}>
        {children}
      </body>
    </html>
  );
}
```

- [ ] **Step 6: Run the tests and the build**

```bash
cd /c/SIH/skyguard-ai && uv run pytest backend/tests/unit/test_frontend_offline.py -q && make frontend-build
```

Expected: tests PASS (8 passed), build exits 0.

- [ ] **Step 7: Prove the offline gate fails when it should**

```bash
cd /c/SIH/skyguard-ai && printf '/* https://fonts.googleapis.com/x */\n' >> frontend/src/styles/tokens.css && uv run pytest backend/tests/unit/test_frontend_offline.py -q; echo "EXIT=$?"
```

Expected: FAIL naming `tokens.css`. Then restore and re-run:

```bash
cd /c/SIH/skyguard-ai && git checkout -- frontend/src/styles/tokens.css 2>/dev/null || sed -i '/fonts.googleapis.com/d' frontend/src/styles/tokens.css; uv run pytest backend/tests/unit/test_frontend_offline.py -q
```

Expected: PASS.

- [ ] **Step 8: Commit**

```bash
cd /c/SIH/skyguard-ai && git add frontend backend/tests/unit/test_frontend_offline.py docs/DECISIONS.md && git commit -m "feat: design tokens land, type is bundled, and a remote host fails the build"
```

---

### Task 5: The `<Figure>` primitive — the null rule as code

**Files:**
- Create: `frontend/src/components/state/Figure.tsx`, `frontend/src/components/state/Figure.test.tsx`, `frontend/vitest.config.ts`, `frontend/vitest.setup.ts`
- Modify: `frontend/package.json`, `Makefile`, `docs/DECISIONS.md`

**Interfaces:**
- Consumes: Task 4's tokens.
- Produces: `<Figure value={number | null} unit?={string} />`, `<StateDot state={StationState | null} />`, and `type StationState = "normal" | "watch" | "suspicious" | "critical"`.

- [ ] **Step 1: Add the test runner**

```bash
cd /c/SIH/skyguard-ai/frontend && npm install --save-dev vitest @vitejs/plugin-react jsdom @testing-library/react @testing-library/jest-dom
```

Create `frontend/vitest.config.ts`:

```ts
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import path from "node:path";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": path.resolve(__dirname, "./src") } },
  test: { environment: "jsdom", globals: true, setupFiles: ["./vitest.setup.ts"] },
});
```

Create `frontend/vitest.setup.ts` containing exactly:

```ts
import "@testing-library/jest-dom/vitest";
```

Add to `frontend/package.json` scripts: `"test": "vitest run"`.

- [ ] **Step 2: Write the failing test**

Create `frontend/src/components/state/Figure.test.tsx`:

```tsx
/**
 * ADR-0060's rule, as a test rather than a convention.
 *
 * P7 spent most of itself stopping the API inventing answers: a station nothing
 * has assessed reports null status, health and trust. The last place that
 * discipline can be lost is the renderer, so it is asserted here.
 */
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Figure, StateDot } from "./Figure";

describe("Figure", () => {
  it("renders a number with its unit", () => {
    render(<Figure value={41} unit="trust" />);
    expect(screen.getByText("41")).toBeInTheDocument();
  });

  it("renders null as 'never assessed', not as zero", () => {
    render(<Figure value={null} unit="trust" />);
    expect(screen.getByText(/never assessed/i)).toBeInTheDocument();
    expect(screen.queryByText("0")).not.toBeInTheDocument();
  });

  it("marks a null figure up as unavailable for assistive technology", () => {
    render(<Figure value={null} />);
    expect(screen.getByRole("status")).toHaveAttribute("data-assessed", "false");
  });

  it("renders zero as zero, because zero is a measurement", () => {
    render(<Figure value={0} unit="trust" />);
    expect(screen.getByText("0")).toBeInTheDocument();
    expect(screen.queryByText(/never assessed/i)).not.toBeInTheDocument();
  });
});

describe("StateDot", () => {
  it("carries a text label beside colour, so colour is not the only channel", () => {
    render(<StateDot state="critical" />);
    expect(screen.getByText(/critical/i)).toBeInTheDocument();
  });

  it("renders an unassessed station distinctly from a healthy one", () => {
    const { container: unknown } = render(<StateDot state={null} />);
    const { container: healthy } = render(<StateDot state="normal" />);
    expect(unknown.innerHTML).not.toEqual(healthy.innerHTML);
  });
});
```

- [ ] **Step 3: Run it and watch it fail**

```bash
cd /c/SIH/skyguard-ai/frontend && npm test
```

Expected: FAIL — cannot resolve `./Figure`.

- [ ] **Step 4: Implement**

Create `frontend/src/components/state/Figure.tsx`:

```tsx
/**
 * The null rule, enforced in one place.
 *
 * ADR-0060: a station nothing has assessed has null status, health and trust,
 * and must not be answered with a default. Nothing else in this application
 * formats a figure, so "null renders as never assessed" is structural rather
 * than a convention every page has to remember.
 */
export type StationState = "normal" | "watch" | "suspicious" | "critical";

const STATE_TOKEN: Record<StationState, string> = {
  normal: "var(--sg-state-normal)",
  watch: "var(--sg-state-watch)",
  suspicious: "var(--sg-state-suspicious)",
  critical: "var(--sg-state-critical)",
};

export function Figure({ value, unit }: { value: number | null; unit?: string }) {
  if (value === null || value === undefined) {
    return (
      <span
        role="status"
        data-assessed="false"
        style={{ color: "var(--sg-muted)", fontVariantNumeric: "tabular-nums" }}
      >
        never assessed
      </span>
    );
  }
  return (
    <span role="status" data-assessed="true" style={{ fontVariantNumeric: "tabular-nums" }}>
      {value}
      {unit ? <span style={{ color: "var(--sg-muted)" }}> {unit}</span> : null}
    </span>
  );
}

/**
 * State as colour AND text. Section 15.4 requires a colour-blind-safe treatment
 * because the whole interface encodes status in colour; the label is the second
 * channel, and it is not optional.
 */
export function StateDot({ state }: { state: StationState | null }) {
  const colour = state ? STATE_TOKEN[state] : "var(--sg-state-unknown)";
  const label = state ?? "never assessed";
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 8 }}>
      <span
        aria-hidden="true"
        style={{
          width: 8,
          height: 8,
          borderRadius: 9999,
          background: colour,
          boxSizing: "border-box",
          // An unassessed station is hollow as well as grey: shape is the
          // second channel, so it survives a monochrome projector.
          border: state ? "none" : "1px solid var(--sg-rule-strong)",
        }}
      />
      <span style={{ color: "var(--sg-muted)", fontSize: 11 }}>{label}</span>
    </span>
  );
}
```

- [ ] **Step 5: Run the tests**

```bash
cd /c/SIH/skyguard-ai/frontend && npm test
```

Expected: PASS, 6 passed.

- [ ] **Step 6: Wire Vitest into `frontend-lint`**

Modify the `frontend-lint` target in `Makefile` so it also runs the unit tests:

```make
frontend-lint:  ## npm run lint and unit tests, skipped cleanly until the frontend exists
	@if [ -f frontend/package.json ]; then \
		cd frontend && npm run lint && npm test; \
	else \
		echo "frontend-lint: frontend/ not scaffolded yet - skipping"; \
	fi
```

- [ ] **Step 7: Commit**

```bash
cd /c/SIH/skyguard-ai && git add frontend Makefile docs/DECISIONS.md && git commit -m "feat: null renders as never assessed, and colour is never the only channel"
```

---

### Task 6: The live data spine — buffer, store, socket

**Files:**
- Create: `frontend/src/lib/live/buffer.ts`, `frontend/src/lib/live/buffer.test.ts`, `frontend/src/lib/live/store.ts`, `frontend/src/lib/live/store.test.ts`, `frontend/src/lib/live/socket.ts`
- Modify: `frontend/package.json`, `docs/DECISIONS.md`

**Interfaces:**
- Consumes: `InferenceVerdict`, `AlertSummary` from Task 3's `client.ts`.
- Produces:
  - `createRingBuffer<T>(capacity: number): { push(item: T): void; items(): readonly T[]; size(): number; clear(): void }`
  - `type LiveFrame = { kind: "verdict" | "alert" | "heartbeat"; sequence: number; verdict?: InferenceVerdict | null; alert?: AlertSummary | null }`
  - `useLiveStore` exposing `{ connected, lastSequence, gaps, verdicts, alerts, ingest, setConnected, reset }`
  - `connectLive(url, onFrame, onOpen, onClose): () => void`

- [ ] **Step 1: Install Zustand**

```bash
cd /c/SIH/skyguard-ai/frontend && npm install zustand
```

- [ ] **Step 2: Write the failing buffer test**

Create `frontend/src/lib/live/buffer.test.ts`:

```ts
import { describe, expect, it } from "vitest";
import { createRingBuffer } from "./buffer";

describe("createRingBuffer", () => {
  it("keeps items in arrival order", () => {
    const buffer = createRingBuffer<number>(4);
    [1, 2, 3].forEach((n) => buffer.push(n));
    expect(buffer.items()).toEqual([1, 2, 3]);
  });

  it("drops the oldest once capacity is reached, never the newest", () => {
    const buffer = createRingBuffer<number>(3);
    [1, 2, 3, 4, 5].forEach((n) => buffer.push(n));
    expect(buffer.items()).toEqual([3, 4, 5]);
    expect(buffer.size()).toBe(3);
  });

  it("refuses a capacity below one rather than silently holding nothing", () => {
    expect(() => createRingBuffer<number>(0)).toThrow(/capacity/i);
  });

  it("empties on clear, so a reconnect does not inherit the last connection", () => {
    const buffer = createRingBuffer<number>(3);
    [1, 2].forEach((n) => buffer.push(n));
    buffer.clear();
    expect(buffer.size()).toBe(0);
    expect(buffer.items()).toEqual([]);
  });
});
```

- [ ] **Step 3: Run it, watch it fail, then implement**

```bash
cd /c/SIH/skyguard-ai/frontend && npm test -- buffer
```

Expected: FAIL. Then create `frontend/src/lib/live/buffer.ts`:

```ts
/**
 * A capped window over a stream that never stops arriving.
 *
 * ROADMAP section 15.3 names the live chart as a demo-killing risk: the socket can
 * deliver faster than any renderer, so the cap lives here, in one place, rather
 * than in each chart. Dropping the OLDEST matches the backend's own policy on
 * its subscription queues, so client and server degrade the same way.
 */
export function createRingBuffer<T>(capacity: number) {
  if (!Number.isInteger(capacity) || capacity < 1) {
    throw new Error(`ring buffer capacity must be a positive integer; got ${capacity}`);
  }
  let items: T[] = [];
  return {
    push(item: T): void {
      items.push(item);
      if (items.length > capacity) items = items.slice(items.length - capacity);
    },
    items(): readonly T[] {
      return items;
    },
    size(): number {
      return items.length;
    },
    clear(): void {
      items = [];
    },
  };
}
```

Re-run `npm test -- buffer`. Expected: PASS, 4 passed.

- [ ] **Step 4: Write the failing store test**

Create `frontend/src/lib/live/store.test.ts`:

```ts
import { beforeEach, describe, expect, it } from "vitest";
import { useLiveStore, type LiveFrame } from "./store";

const verdictFrame = (sequence: number): LiveFrame => ({
  kind: "verdict",
  sequence,
  verdict: { station_id: "AWS-001", timestamp: "2024-01-08T01:00:00Z" } as never,
});

describe("useLiveStore", () => {
  beforeEach(() => useLiveStore.getState().reset());

  it("records verdicts in arrival order", () => {
    useLiveStore.getState().ingest(verdictFrame(0));
    useLiveStore.getState().ingest(verdictFrame(1));
    expect(useLiveStore.getState().verdicts).toHaveLength(2);
  });

  it("counts a sequence gap rather than smoothing over it", () => {
    useLiveStore.getState().ingest(verdictFrame(0));
    useLiveStore.getState().ingest(verdictFrame(5));
    expect(useLiveStore.getState().gaps).toBe(1);
    expect(useLiveStore.getState().lastSequence).toBe(5);
  });

  it("does not count a gap on the first frame of a connection", () => {
    useLiveStore.getState().ingest(verdictFrame(37));
    expect(useLiveStore.getState().gaps).toBe(0);
  });

  it("ignores a heartbeat for telemetry but still tracks its sequence", () => {
    useLiveStore.getState().ingest({ kind: "heartbeat", sequence: 0 });
    expect(useLiveStore.getState().verdicts).toHaveLength(0);
    expect(useLiveStore.getState().lastSequence).toBe(0);
  });

  it("clears the sequence baseline on reconnect, so the next frame is not a gap", () => {
    useLiveStore.getState().ingest(verdictFrame(900));
    useLiveStore.getState().setConnected(true);
    useLiveStore.getState().ingest(verdictFrame(0));
    expect(useLiveStore.getState().gaps).toBe(0);
  });
});
```

- [ ] **Step 5: Run it, watch it fail, then implement**

```bash
cd /c/SIH/skyguard-ai/frontend && npm test -- store
```

Expected: FAIL. Then create `frontend/src/lib/live/store.ts`:

```ts
/**
 * One store for everything the socket says.
 *
 * The sequence number is per subscription and the backend numbers frames BEFORE
 * dropping the oldest, so a gap is the server telling this client it fell
 * behind. It is counted and surfaced, never interpolated across: smoothing it
 * here would re-introduce in the UI exactly what the backend refuses to do.
 */
import { create } from "zustand";
import { createRingBuffer } from "./buffer";
import type { AlertSummary, InferenceVerdict } from "@/lib/api/client";

/** Frames held per stream. A cap, not a measurement (ROADMAP section 15.3). */
export const VERDICT_CAPACITY = 500;
export const ALERT_CAPACITY = 200;

export type LiveFrame = {
  kind: "verdict" | "alert" | "heartbeat";
  sequence: number;
  verdict?: InferenceVerdict | null;
  alert?: AlertSummary | null;
};

type LiveState = {
  connected: boolean;
  lastSequence: number | null;
  gaps: number;
  verdicts: readonly InferenceVerdict[];
  alerts: readonly AlertSummary[];
  ingest: (frame: LiveFrame) => void;
  setConnected: (value: boolean) => void;
  reset: () => void;
};

const verdictBuffer = createRingBuffer<InferenceVerdict>(VERDICT_CAPACITY);
const alertBuffer = createRingBuffer<AlertSummary>(ALERT_CAPACITY);

export const useLiveStore = create<LiveState>((set, get) => ({
  connected: false,
  lastSequence: null,
  gaps: 0,
  verdicts: [],
  alerts: [],

  ingest(frame) {
    const previous = get().lastSequence;
    // A gap is only meaningful against a previous frame on the same connection.
    const missed = previous !== null && frame.sequence > previous + 1;

    if (frame.kind === "verdict" && frame.verdict) verdictBuffer.push(frame.verdict);
    if (frame.kind === "alert" && frame.alert) alertBuffer.push(frame.alert);

    set({
      lastSequence: frame.sequence,
      gaps: get().gaps + (missed ? 1 : 0),
      verdicts: verdictBuffer.items(),
      alerts: alertBuffer.items(),
    });
  },

  setConnected(value) {
    // A new connection restarts the numbering, so the previous sequence must
    // not survive it — otherwise the first frame after a reconnect reads as a
    // gap of thousands.
    set(value ? { connected: true, lastSequence: null } : { connected: false });
  },

  reset() {
    verdictBuffer.clear();
    alertBuffer.clear();
    set({ connected: false, lastSequence: null, gaps: 0, verdicts: [], alerts: [] });
  },
}));
```

Re-run `npm test -- store`. Expected: PASS, 5 passed.

- [ ] **Step 6: Implement the socket**

Create `frontend/src/lib/live/socket.ts`:

```ts
/**
 * One socket, one reconnect policy.
 *
 * Returns its own teardown so a React effect can call it directly. Reconnect
 * backs off rather than hammering a backend that is down, and every reconnect
 * resets the sequence baseline because numbering is per connection.
 */
import type { LiveFrame } from "./store";

/** Backoff bounds. Chosen values, not measurements. */
const FIRST_RETRY_MS = 500;
const MAX_RETRY_MS = 8000;

export function connectLive(
  url: string,
  onFrame: (frame: LiveFrame) => void,
  onOpen: () => void,
  onClose: () => void,
): () => void {
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let delay = FIRST_RETRY_MS;
  let stopped = false;

  const open = () => {
    if (stopped) return;
    socket = new WebSocket(url);

    socket.onopen = () => {
      delay = FIRST_RETRY_MS;
      onOpen();
    };

    socket.onmessage = (event) => {
      try {
        onFrame(JSON.parse(event.data as string) as LiveFrame);
      } catch {
        // A malformed frame is dropped rather than tearing down a working
        // connection. It is not silent: the sequence gap it leaves is counted
        // by the store, which is where a dropped frame is meant to show up.
      }
    };

    socket.onclose = () => {
      onClose();
      if (stopped) return;
      timer = setTimeout(open, delay);
      delay = Math.min(delay * 2, MAX_RETRY_MS);
    };

    socket.onerror = () => socket?.close();
  };

  open();

  return () => {
    stopped = true;
    if (timer) clearTimeout(timer);
    socket?.close();
  };
}
```

- [ ] **Step 7: Run the frontend gate and commit**

```bash
cd /c/SIH/skyguard-ai && make frontend-lint && make frontend-build
```

Expected: both exit 0.

```bash
cd /c/SIH/skyguard-ai && git add frontend docs/DECISIONS.md && git commit -m "feat: the live spine - one buffer, one store, one socket, and gaps are counted"
```

---

### Task 7: Query client, and WS frames patching the cache

**Files:**
- Create: `frontend/src/lib/api/queries.ts`, `frontend/src/lib/live/patch.ts`, `frontend/src/lib/live/patch.test.ts`, `frontend/src/app/providers.tsx`
- Modify: `frontend/src/app/layout.tsx`, `frontend/package.json`, `docs/DECISIONS.md`

**Interfaces:**
- Consumes: `getJson` (Task 3), `useLiveStore`/`LiveFrame` (Task 6).
- Produces: `stationsQueryKey`, `alertsQueryKey`, `useStations()`, `useAlerts()`, `applyFrame(client: QueryClient, frame: LiveFrame): void`, `<Providers>`.

- [ ] **Step 1: Install TanStack Query**

```bash
cd /c/SIH/skyguard-ai/frontend && npm install @tanstack/react-query
```

- [ ] **Step 2: Write the failing patch test**

Create `frontend/src/lib/live/patch.test.ts`:

```ts
import { QueryClient } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";
import { applyFrame } from "./patch";
import { alertsQueryKey, stationsQueryKey } from "@/lib/api/queries";

const alert = (id: string) => ({ id, station_id: "AWS-001" }) as never;

describe("applyFrame", () => {
  it("prepends a new alert so the newest is first", () => {
    const client = new QueryClient();
    client.setQueryData(alertsQueryKey, { alerts: [alert("ALERT-0001")], total: 1 });

    applyFrame(client, { kind: "alert", sequence: 1, alert: alert("ALERT-0002") });

    const data = client.getQueryData(alertsQueryKey) as { alerts: { id: string }[]; total: number };
    expect(data.alerts[0].id).toBe("ALERT-0002");
    expect(data.total).toBe(2);
  });

  it("replaces an alert already in the cache rather than duplicating it", () => {
    const client = new QueryClient();
    client.setQueryData(alertsQueryKey, { alerts: [alert("ALERT-0001")], total: 1 });

    applyFrame(client, { kind: "alert", sequence: 2, alert: alert("ALERT-0001") });

    const data = client.getQueryData(alertsQueryKey) as { alerts: { id: string }[]; total: number };
    expect(data.alerts).toHaveLength(1);
    expect(data.total).toBe(1);
  });

  it("leaves the cache untouched when nothing has been fetched yet", () => {
    const client = new QueryClient();
    applyFrame(client, { kind: "alert", sequence: 1, alert: alert("ALERT-0002") });
    expect(client.getQueryData(alertsQueryKey)).toBeUndefined();
  });

  it("does nothing on a heartbeat", () => {
    const client = new QueryClient();
    client.setQueryData(stationsQueryKey, { stations: [] });
    applyFrame(client, { kind: "heartbeat", sequence: 3 });
    expect(client.getQueryData(stationsQueryKey)).toEqual({ stations: [] });
  });
});
```

- [ ] **Step 3: Run it, watch it fail, then implement**

```bash
cd /c/SIH/skyguard-ai/frontend && npm test -- patch
```

Expected: FAIL. Then create `frontend/src/lib/api/queries.ts`:

```ts
/**
 * Read paths. Every page reads from here, so no page branches on whether a
 * value was fetched or streamed - the socket patches these same caches.
 */
import { useQuery } from "@tanstack/react-query";
import { getJson, type AlertSummary, type StationSummary } from "./client";

export const stationsQueryKey = ["stations"] as const;
export const alertsQueryKey = ["alerts"] as const;

export type StationList = { stations: StationSummary[] };
export type AlertList = { alerts: AlertSummary[]; total: number };

export function useStations() {
  return useQuery({
    queryKey: stationsQueryKey,
    queryFn: ({ signal }) => getJson<StationList>("/api/v1/stations", signal),
  });
}

export function useAlerts() {
  return useQuery({
    queryKey: alertsQueryKey,
    queryFn: ({ signal }) => getJson<AlertList>("/api/v1/alerts", signal),
  });
}
```

And `frontend/src/lib/live/patch.ts`:

```ts
/**
 * A frame from the socket updates the same cache a fetch filled.
 *
 * Patching rather than invalidating: an invalidate would refetch the whole
 * list on every scored reading, which at the simulator's pace is a request per
 * tick. The cache is only touched if something has already populated it -
 * writing into an empty cache would leave a partial list that looks complete.
 */
import type { QueryClient } from "@tanstack/react-query";
import { alertsQueryKey, type AlertList } from "@/lib/api/queries";
import type { LiveFrame } from "./store";

export function applyFrame(client: QueryClient, frame: LiveFrame): void {
  if (frame.kind !== "alert" || !frame.alert) return;

  const current = client.getQueryData<AlertList>(alertsQueryKey);
  if (!current) return;

  const incoming = frame.alert;
  const existing = current.alerts.findIndex((row) => row.id === incoming.id);

  if (existing >= 0) {
    // An alert that closed arrives as the same id with closed_at set. Replacing
    // in place keeps its position; prepending would make a closure look like a
    // new alert, which is the opposite of what it is.
    const alerts = [...current.alerts];
    alerts[existing] = incoming;
    client.setQueryData<AlertList>(alertsQueryKey, { ...current, alerts });
    return;
  }

  client.setQueryData<AlertList>(alertsQueryKey, {
    alerts: [incoming, ...current.alerts],
    total: current.total + 1,
  });
}
```

Re-run `npm test -- patch`. Expected: PASS, 4 passed.

- [ ] **Step 4: Wire the provider**

Create `frontend/src/app/providers.tsx`:

```tsx
"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { apiBaseUrl } from "@/lib/api/client";
import { connectLive } from "@/lib/live/socket";
import { useLiveStore } from "@/lib/live/store";
import { applyFrame } from "@/lib/live/patch";

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(() => new QueryClient());
  const ingest = useLiveStore((s) => s.ingest);
  const setConnected = useLiveStore((s) => s.setConnected);
  const clientRef = useRef(client);

  useEffect(() => {
    const url = `${apiBaseUrl.replace(/^http/, "ws")}/api/v1/ws/live`;
    return connectLive(
      url,
      (frame) => {
        ingest(frame);
        applyFrame(clientRef.current, frame);
      },
      () => setConnected(true),
      () => setConnected(false),
    );
  }, [ingest, setConnected]);

  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
```

In `frontend/src/app/layout.tsx`, import `Providers` from `./providers` and wrap `{children}` in it.

- [ ] **Step 5: Run every gate**

```bash
cd /c/SIH/skyguard-ai && make frontend-lint && make frontend-build && make frontend-contract-verify && make ci-python
```

Expected: all exit 0.

- [ ] **Step 6: Commit**

```bash
cd /c/SIH/skyguard-ai && git add frontend docs/DECISIONS.md && git commit -m "feat: reads and the socket share one cache, so no page asks where a value came from"
```

---

### Task 8: Remove the compose profile — **requires a working Docker engine**

**Files:**
- Modify: `docker-compose.yml`, `Makefile`, `frontend/Dockerfile`, `docs/STATE.md`, `docs/BLOCKERS.md`

**Do not start this task until `docker version` reports a running engine.** If it does not, stop and tell the human: `wsl --install` in an elevated PowerShell, reboot, start Docker Desktop, wait for "Engine running".

- [ ] **Step 1: Confirm the engine is up**

```bash
cd /c/SIH/skyguard-ai && docker version && docker compose version
```

Expected: both report versions with no "unable to start".

- [ ] **Step 2: Build the frontend image for the first time in the project's life**

```bash
cd /c/SIH/skyguard-ai && docker compose --profile frontend build frontend; echo "EXIT=$?"
```

Expect failures. This Dockerfile has never run. Likely candidates: the lockfile name, the standalone output path, a missing `public/`. **Fix the Dockerfile, not the test.**

- [ ] **Step 3: Remove the profile gate**

In `docker-compose.yml`, delete the line `    profiles: ["frontend"]` and the comment block above it explaining why it existed.

In `Makefile`, delete the guard inside `docker-build` (the block that greps for `profiles:`).

In `frontend/Dockerfile`, delete the `NOT YET EXERCISED` header block — it is no longer true.

- [ ] **Step 4: Run the gate that has never passed**

```bash
cd /c/SIH/skyguard-ai && make docker-build; echo "EXIT=$?"
```

Expected: **EXIT=0**. First time in this project's history.

- [ ] **Step 5: Run the whole gate**

```bash
cd /c/SIH/skyguard-ai && make ci; echo "EXIT=$?"
```

Expected: **EXIT=0**. P0's blocker is now clear.

- [ ] **Step 6: Update the ledger, close the blocker, tag P0**

In `docs/BLOCKERS.md`, mark the WSL entry `RESOLVED` with the date and how, keeping the entry (the file is a log, not a todo list).

In `docs/STATE.md`, record that `make ci` now exits 0 and that P0 is tagged. Then:

```bash
cd /c/SIH/skyguard-ai && git tag -a phase-0-green -m "make ci exit 0"
```

- [ ] **Step 7: Commit**

```bash
cd /c/SIH/skyguard-ai && git add docker-compose.yml Makefile frontend/Dockerfile docs/STATE.md docs/BLOCKERS.md && git commit -m "feat: the frontend image builds, the profile gate comes out, and make ci exits 0"
```

---

## Self-Review

**Spec coverage**, section by section:

| Spec section | Where it lands |
|---|---|
| §1 fixed constraints | Tasks 2, 3, 4 |
| §2 palette | Task 4 |
| §3 geospatial | Task 1 vendors the geometry; the canvas is a later sub-plan |
| §4 motion | later sub-plans |
| §5 material | Task 4 tokens; components later |
| §6 architecture | Tasks 3, 6, 7 |
| §7 entry (cold open) | later sub-plan |
| §8 `AWS-042` binding | later sub-plan, where the Command Centre names its narrative station |
| §9 dependencies | ADR entries in Tasks 2 through 7 |
| §10 testing | Tasks 1, 4, 5, 6, 7; Playwright is the final sub-plan |
| §11 open items | Task 1 closes the boundary blocker |
| §12 Docker | Task 2 step 11, and Task 8 |

**Deliberately left to later sub-plans:** the map canvas and reveal, bento layout, cold open, CardStack, the five pages, the Playwright smoke, and `GET /alerts` pagination.

**Type consistency checked.** `LiveFrame` is defined once in `store.ts` and imported by `socket.ts`, `patch.ts` and both test files. `StationState` is defined in `Figure.tsx`. `alertsQueryKey`/`stationsQueryKey` are defined in `queries.ts` and imported by `patch.ts` and its test. `createRingBuffer` returns `{push, items, size, clear}` — `clear()` is defined in Task 6 step 3 and has its own test in step 2, because `reset()` in step 5 depends on it.

**One known weakness, stated rather than hidden.** Task 1 cannot name the boundary source URL in advance, because it depends on what is actually published and redistributable. Its acceptance criteria and its failure mode (escalate, never substitute a community dataset) are concrete, and the checksum gate is proven to fail in step 6.
