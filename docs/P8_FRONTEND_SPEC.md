# P8 · Frontend — design specification

**Date:** 2026-09-23 · **Status:** awaiting human review · **Phase:** P8, opened after `phase-7-green`

This is the validated design for §15.2's console. It records decisions taken with the human on
2026-09-23 and the constraints they must respect. It is not an implementation plan — that follows
once this is approved.

> **Revision, same day.** An earlier draft specified a dark base with a cyan→violet chrome
> spectrum, frosted glass and glow. The human reviewed it and **chose to follow ROADMAP §15.4
> instead**. That palette is withdrawn. The consequence is recorded here rather than quietly
> edited away, because the withdrawn version is what the approved mockups showed.

---

## 1. What is fixed before any of this

Carried in from the roadmap and from P7's ledger. None of it is re-opened here.

- **The five pages of §15.2**: Command Centre, Station Detail, Alert Investigation, Sensor Health,
  FaultLab.
- **No internet in the demo path** (§3). Every asset is bundled; nothing resolves at runtime.
- **API types are generated from `contracts/openapi.json`** (§8, ADR-0010), never hand-written,
  and **regenerated against the current contract** — P7 made three breaking moves (ADR-0060,
  ADR-0061, ADR-0067).
- **Null means "never assessed" and must not render as a default** (ADR-0060). Five fields are
  nullable; a station nothing has assessed has null status, health and trust.
- **`frontend/Dockerfile` preconditions**: `output: "standalone"` in the Next config, and a
  `public/` directory that exists. `make docker-build` deliberately **exits 1** the moment
  `frontend/package.json` appears while the compose `frontend` profile still exists — that gate is
  self-removing and will fire on the first commit of this phase. It is doing its job.
- **The Playwright smoke test transferred from P7's gate** is P8's first checkbox.

**One blocker remains** (the §15.4 ADR that an earlier draft required is gone, because there is no
longer a divergence to record): an **officially-approved India boundary file**, which the human has
authorised sourcing.

## 2. Visual direction — ROADMAP §15.4, followed rather than diverged from

*"An operations console for meteorologists, not a consumer analytics dashboard. The visual
reference points are instrument panels and synoptic charts — dense, calm, legible at a glance from
three metres away, with colour reserved almost entirely for state. Resist the default
dark-dashboard-with-neon-accents look; it is what every other team will ship."*

**Dark, but muted instrument panel.** Dark is permitted — §15.4 forbids dark *with neon accents*,
not dark.

| Role | Treatment |
|---|---|
| Base | matte graphite, no gradient |
| Surface | slate panels separated by **hairline rules**, not by glow or shadow |
| Accent | a single desaturated steel, for focus rings, links, active state |
| Type | bone white, high contrast, dense |
| normal · watch · suspicious · critical | **the only saturated ink anywhere on screen** |

**Explicitly out**, all of it present in the withdrawn draft and in the approved mockups:
gradient chrome, violet, backdrop-blur glass, bloom, glowing rims, shadow used as light. Elevation
is expressed by value and rule weight, not by luminosity.

### Token basis — the Apple "midnight endurance instrument" system

The human supplied this reference on 2026-09-23 and it is adopted as the concrete token system,
because it reaches §15.4's conclusions independently and with measurements: colour rationed to
signals, *"do not add drop shadows — separation comes from canvas contrast and clipping"*, no
gradients behind the hero, and a vivid accent reserved for one metric and explicitly barred from
navigation or generic success states.

**Adopted:** the surface ladder (carbon canvas / absolute-black stage / control charcoal),
polar-white and steel type values, the radius language (cards and media tiles at the large radius,
pills for controls), and above all the **elevation rule — no box shadows on cards at all**.

**Four carve-outs, because that reference is a product page and this is a console:**

1. **Spacing scale not adopted.** Its density is "comfortable" with very large section gaps and a
   vertically-sequenced, image-led narrative. §15.4 requires dense and legible at three metres.
   The type scale is adopted at its low end for the console; display sizes are reserved for the
   cold open and for single hero metrics.
2. **Battery Green is not adopted.** It is a vivid green reserved for a *metric*; our green means
   *healthy*. Two greens meaning different things on one screen is precisely the conflation §15.4
   guards against. **Our state ramp's emerald is the analogue** — same role, one meaning.
3. **Link Blue becomes the single accent**, carrying focus rings, links, active state and the
   INJECT control. Blue sits nowhere near the green→red ramp, so it can never be read as state.
   Purchase Blue has no analogue; nothing is sold here.
4. **Light tiles and footer bands are dropped.** They are late-page contrast breaks for a
   marketing narrative. A console that inverts to white mid-session flashes at three metres.

**Fonts are self-hosted and bundled, never fetched.** Inter is the named substitute for SF Pro;
§3 forbids network in the demo path, so a Google Fonts CDN reference is the same class of defect
as a map tile CDN — invisible in development, blank on venue wifi.

Colour-blind safety remains mandatory (§15.4) because the interface encodes status in colour: a
second channel — shape, label, position — carries state wherever it is load-bearing.
`design:accessibility-review` runs over the state palette before the phase closes.

## 3. Geospatial surface

**India only. No globe.** Nine stations spanning Srinagar to Thiruvananthapuram do not earn a
sphere, and rotating one to find them is worse than a map of the country they are in.

- **Free-panning, zoomable canvas.** Drag to pan, wheel to zoom, camera on springs so it settles
  rather than stopping dead.
- **Proximity reveal, in luminance only.** A cursor-following radial field raises the *brightness*
  of grid dots and cell seams beneath it. No colour shift, no bloom gradient, no glow — the effect
  is that the grid under the cursor becomes legible, which is what a reveal is for on an
  instrument panel. **Only dots inside the reveal radius are recomputed per frame**; the base grid
  is a single cheap pass. Recomputing every dot per frame is how §15.3's performance risk arrives
  from a second direction.
- **Approach animation in scale and weight, not light.** Marker size and ring weight respond to
  distance from viewport centre and cursor, on springs. Status rings on unhealthy stations widen
  and thicken as the station approaches the centre; they do not glow.
- **Station catchment cells, not political regions.** A Voronoi tessellation over the nine
  stations, each cell tinted by that station's state at low saturation, with hairline seams. It is
  derived from our own registry, it means "the area this station speaks for", and it gives a
  regions-and-boundaries reading without making any claim about a border.

**Boundary sourcing is a hard constraint, not a design preference.** India's boundaries are
politically sensitive and SIH is a Government of India programme. The committed outline must be an
**officially-approved depiction**, vendored offline like every other dataset here, with a manifest
entry and checksum. No hand-drawn national or state border ships. The human has authorised
sourcing this; it is the first task of P8.1.

## 4. Motion

**Chrome animates. Data snaps. Anomalies get emphasis.**

- Layout transitions, panel entrances, hover, view changes and marker response use **physics-based
  springs** (Framer Motion defaults: stiffness 170, damping 26 <!-- threshold: library defaults, an input, not a measurement -->).
  Panels enter with **staggered children**. Nothing in the chrome snaps.
- **The telemetry line never interpolates.** A reading lands at its measured value immediately.
  An eased spike understates abruptness, and abruptness is what distinguishes sensor fault from
  weather — the entire product. There is precedent: the history route downsamples by taking the
  *first* reading of a bucket, not the mean, because a bucket mean is a number nobody measured.
- **Emphasis fires on the annotation, not the value** — and now in weight rather than light. When
  a reading crosses the operating point, an expanding ring, a rule that thickens and a label draw
  attention to a point already plotted at full height.
- Emphasis animations are **not** subject to the render throttle, so the flagged frame is never
  delayed by batching.

The human has asked for **more animation and UI richness in the final build than any mockup
showed**. Accepted, bounded by three rules: motion never fabricates a value, motion never costs
three-metre legibility, and motion is expressed in position, scale, weight and opacity — never in
glow. Showpiece interaction belongs on the INJECT button, the alert panel and the accept/reject
controls; the nine-row grid stays calm.

## 5. Material and composition

Matte panels. Hairline rules. Restrained ambient shadow for depth where a surface genuinely floats
above another; never used as a light source. Bento composition — **layout C**, chosen by the human:
tall map anchoring the left, counts as their own tiles, alert stream spanning two columns, station
grid full-width beneath.

**CardStack is adopted for one station's three variables**, not for the station list. A fanned
stack shows one card well and obscures its neighbours; the Command Centre's job is comparison, and
§19 opens on all nine green at a glance. Temperature / pressure / humidity as three cards, each
carrying its live sparkline as the card's own content, is one-at-a-time by nature and is where the
component earns its place. Card artwork is the data — not a gradient.

## 6. Application architecture

**Client-owned data; Next.js as shell.** Chosen over RSC reads because there is no auth, no
per-user data and no SEO here — and because the cold-open animation covers the window RSC would
optimise. One data path removes the failure where a server-rendered value and a socket-patched
value disagree on screen.

- **TanStack Query** for reads, **Zustand** for live state, **Framer Motion** for chrome,
  Tailwind with copy-in components.
- **One socket, one store, one reconnect policy.** `LiveSocket` owns `/api/v1/ws/live`; everything
  subscribes to the store. Frames are `verdict | alert | heartbeat`, each carrying a
  per-subscription `sequence`.
- **WS frames patch the Query cache.** A `verdict` updates that station's cached row; an `alert`
  prepends to the alert list. No page branches on "fetched or streamed".
- **Sequence gaps are surfaced, never smoothed.** The backend numbers frames before dropping the
  oldest, so a gap is the server telling this client it fell behind. It renders as a stream-gap
  marker. Interpolating across it would re-introduce in the UI exactly what the backend refuses to
  do.
- **Backpressure in one place**: a capped ring buffer flushed on `requestAnimationFrame` at the
  rate §15.3 prescribes <!-- threshold: ROADMAP §15.3's stated cap, an input, not a measurement -->.
  The socket may deliver faster; the render does not.

```
app/(console)/
  page.tsx                 Command Centre   ← cold open lives here
  stations/[id]/page.tsx   Station Detail
  alerts/[id]/page.tsx     Alert Investigation
  health/page.tsx          Sensor Health
  faultlab/page.tsx        FaultLab
lib/api/generated.ts       ← from openapi.json, never edited
lib/live/{socket,store,buffer}.ts
components/state/Figure.tsx  ← the null rule, enforced once
components/{map,charts,bento,panel}/
```

**The null rule becomes a type, not a convention.** Generated types make those fields `| null`. A
single `<Figure>` primitive renders null as "never assessed", and nothing else formats a figure.
P7 spent itself stopping the API inventing answers; this stops the last layer re-inventing them.

## 7. Entry

**No separate landing page.** The Command Centre boots through a cold open — brand mark, the map
drawing itself in, markers resolving to live state, panels settling into the bento grid — then
becomes the console. Muted, in keeping with §2: the drama is in the drawing-in, not in light.
Skippable on click, so rehearsal is not held hostage to it. This gives the entrance moment without
a sixth surface (§21 names scope creep as the top project risk).

## 7a. Entry, restated against the token system

The cold open is where the reference's **display scale** is used and the only place it is: an
oversized headline on an absolute-black stage, the map drawing itself in beneath it, no gradient
behind it. The console that follows uses the low end of the scale throughout.

## 8. `AWS-042` is a placeholder, and P8 binds it

**Corrected 2026-09-23.** An earlier draft of this spec called §19's `AWS-042` a factual error and
proposed changing it. That was a misreading, and the evidence is in the repository: `AWS-042`
appears in **eight** places and seven are unambiguously illustrative — `units.py`'s docstring on
identifier format (*"e.g. `AWS-042`"*), the OpenAPI `station_id` parameter description,
`attribution.py`'s narrative example, `generator.py`'s CLI usage line and its ROADMAP §6.4 twin,
§12.2's illustration, and §15.1's worked example payload.

**`AWS-042` is this project's documentation placeholder** — its `foo`, its `192.0.2.1` — used
consistently throughout. §19 uses the same convention, and it had to: §19 was written before §6.1's
acquisition existed, so no real handle could have been named there.

**Therefore there is no mismatch, and ROADMAP is not edited** (the human declined an edit, and was
right to). P8 **binds** the placeholder: the narrative station is **`AWS-001`, New Delhi / Palam**,
which the stream simulator already streams and which carries §19's heatwave beat. The binding lives
in one named constant in the frontend and in the demo notes, so it is stated once and cannot drift.

**What was rejected, and why it mattered.** Vendoring a real tenth station named `AWS-042` would
have added a row to `data/MANIFEST.json` and therefore changed the **dataset manifest hash** that
every benchmark provenance block records. Future re-runs would stop matching the committed runs,
breaking the "every measured number has been reproduced at a later commit" property maintained
since P3 — a serious integrity cost paid for a cosmetic naming fix. Re-iding an existing station
was rejected separately: the handle is embedded in sealed FaultLab digests that §1.1 forbids
modifying.

## 9. Dependencies

Magic UI, 21st.dev and shadcn-style registries distribute by **copying source into the repo**, so
they add no runtime dependency and nothing resolves at demo time — confirm this per library at
install. Their default styling is glass-and-glow; anything taken from them is **restyled to §2**
before it ships, or not taken. Any library that is a real npm package (Componentry among them)
needs a one-line justification in `docs/DECISIONS.md` before it is added; §1.1 makes that
non-optional.

## 10. Testing

- **Playwright smoke against the live backend** — P7's transferred obligation, and P8's gate.
- **Contract conformance**: the generated client must match `contracts/openapi.json`; a drifted
  client fails before it reaches a page.
- **The null rule is a test, not a hope**: a station with no `sensor_health` rows renders "never
  assessed" on the list, the detail page and the health page.
- **Sequence-gap rendering**: a synthetic dropped frame produces a visible gap marker.
- **Reduced motion**: `prefers-reduced-motion` disables springs, reveal and emphasis without
  changing a single value on screen.
- **Accessibility review** (§15.4) over the state palette, with the second channel verified.

## 11. Open, and deliberately so

- The officially-approved India boundary file is **not yet sourced**. Authorised; first task of
  P8.1. It blocks the map's final geometry, nothing else.
- Which `benchmarks/results/*.json` run is the published one — still unanswered from P7, and
  `/models/status` reports no metrics until it is. §14.6 forbids a number reaching a surface any
  other way, so the results slide depends on it.
- `AWS-003` and `AWS-005` have no verified city or climate-zone label. They render their ID and a
  dash, not a guess.

## 12. Docker, and the exact moment it becomes critical

Recorded here because the human asked for the precise deadline.

- **Hard deadline: the P8→P9 boundary.** §17.2's P9 promises a literal `docker compose up --build`,
  and `make ci` cannot exit 0 without a working engine — which is the only thing still keeping
  **P0 untagged**. This matches the human's earlier deferral decision.
- **Sharper, earlier trigger: the commit that creates `frontend/package.json`.** At that commit the
  self-removing profile gate fires and `make docker-build` gains a second failure reason. More
  importantly, **`frontend/Dockerfile` has never built anything** — it was written at P0 against an
  empty directory, and that commit is the first time it can be exercised.
- **Therefore: strongly recommended before P8.1 lands `frontend/package.json`.** The agent flags
  that commit explicitly when it arrives.


---

## Revision 2026-09-28 — ADR-0092: palette A, glass, hero layout

**This section supersedes §2's palette and elevation rules, §4's "never in glow" clause and §5's
layout C.** Everything else above stands: bundled fonts, no network, the null rule, colour-blind
second channels, data that never interpolates.

### Palette A — "Deep Ocean"

| Token | Value | Role |
|---|---|---|
| `--sg-canvas` | `#070B18` | base, with a deep luminous gradient so glass has depth to refract |
| `--sg-surface` | `#101830` | solid panels |
| `--sg-glass` | `#16213F` at ~60 % | glass panels (backdrop blur, 1 px bright inner edge, faint grain) | <!-- threshold: a design value chosen in ADR-0092, not a measurement -->
| `--sg-text` / `--sg-muted` | `#E8EEFF` / `#8D9AC0` | type |
| `--sg-accent` | `#7CC4FF` ice | focus, links, active, primary actions |
| `--sg-state-normal` | `#5FD1E6` | cyan |
| `--sg-state-watch` | `#8C9CFF` | periwinkle |
| `--sg-state-suspicious` | `#B784FF` | violet |
| `--sg-state-critical` | `#FF4FA0` | hot magenta — brightest, the only pulse, always labelled |
| `--sg-state-unknown` | hollow, `#3A4466` | never assessed |

### Light and gradients

Allowed, under three rules: **one light source** (light starts in data and spills onto surfaces;
chrome never glows on its own — the only exception is a hover sheen that answers the cursor);
**gradients inside one hue family**; **brightness follows importance**.

### Layout

```
┌──┬──────────────────────────────────────────┬───────────────────┐
│  │ headline: the situation in words   [Live] │ inspector          │
│R │                                          │ (selected station, │
│A │        INDIA MAP HERO                    │  AWS-001 default): │
│I │  station orbs, halo by severity,         │ T/P/RH + range     │
│L │  network ring floating on the hero       │ health / trust ring│
│  ├──────────────────────────────────────────┤ evidence radar     │
│  │ pipeline strip: QC ▸ Channels ▸ Fusion ▸ │ corrected value    │
│  │ Guard ▸ Cause ▸ Correction (newest verdict)│ [Open station ↗]  │
│  ├──────────────────────────────────────────┤                    │
│  │ Stations | Alerts (one glass panel, tabs) │                    │
└──┴──────────────────────────────────────────┴───────────────────┘
```

No dot grid under the map. Count tiles are replaced by the network ring. Status dots are replaced by
edge light, tint and a glass pill with the state in words.

### Motion

A ring or bar sweeps to its value; its figure appears at the real value when the sweep ends, never
counted up; with reduced motion it appears at once. Liveliness comes from real events: a station orb
pulses when a reading lands, the pipeline strip ticks through for each new verdict. Clicking a card
expands it into a focus view (shared-layout transition).

### Type

Inter, plus JetBrains Mono (bundled) for machine states and codes only.
