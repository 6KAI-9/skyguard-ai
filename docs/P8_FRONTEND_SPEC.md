# P8 · Frontend — design specification

**Date:** 2026-09-23 · **Status:** awaiting human review · **Phase:** P8, opened after `phase-7-green`

This is the validated design for §15.2's console. It records decisions taken with the human on
2026-09-23 and the constraints they must respect. It is not an implementation plan — that follows
once this is approved.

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

## 2. Visual direction

**Base is dark; chrome is cyan→violet; the status ramp is reserved.**

| Role | Colour | Rule |
|---|---|---|
| Base / surface | near-black slate, graphite cards | — |
| Chrome, focus, links, CTAs, reveal, glass rim | ice cyan → indigo → violet | **never** encodes state |
| normal · watch · suspicious · critical | emerald · amber · orange · red | **only** ever state |

The chrome spectrum was widened from cyan alone into cyan→violet specifically so the UI can be
vibrant without spending the status ramp. A red marker must remain the only red on screen.
Colour-blind safety is not optional here because the entire interface encodes status in colour
(§15.4); a second channel — shape, label, position — carries state wherever it is load-bearing.

**This diverges from ROADMAP §15.4**, which says to resist the dark-dashboard-with-neon-accents
look. The divergence is deliberate and was taken by the human after the conflict was put to them
explicitly. Per `CLAUDE.md`, ROADMAP wins unless a decision is recorded — so **an ADR must be
written before the first P8 feature commit**, stating the divergence, what was kept from §15.4
(colour reserved for state, density, three-metre legibility, accessibility review) and what was
overruled (the anti-dark-neon instruction).

## 3. Geospatial surface

**India only. No globe.** Nine stations spanning Srinagar to Thiruvananthapuram do not earn a
sphere, and rotating one to find them is worse than a map of the country they are in.

- **Free-panning, zoomable canvas.** Drag to pan, wheel to zoom, camera on springs so it settles
  rather than stopping dead.
- **Proximity Reveal** (Fluent "reveal highlight"). A cursor-following radial field brightens grid
  dots and borders beneath it, shifting cyan→violet toward the centre. **Only dots inside the
  reveal radius are recomputed per frame**; the base grid is a single cheap pass and the ambient
  bloom is one composited gradient. Recomputing every dot per frame is how §15.3's performance
  risk arrives from a second direction.
- **Approach animation.** Marker bloom is driven by distance from viewport centre and from the
  cursor, on springs; status rings on unhealthy stations widen and intensify as the station
  approaches the centre.
- **Station catchment cells, not political regions.** A Voronoi tessellation over the nine
  stations, each cell tinted by that station's state, with luminous seams. It is derived from our
  own registry, it means "the area this station speaks for", and it gives the regions-and-
  boundaries look without making any claim about a border.

**Boundary sourcing is a hard constraint, not a design preference.** India's boundaries are
politically sensitive and SIH is a Government of India programme. The committed outline must be an
**officially-approved depiction**, vendored offline like every other dataset here. No hand-drawn
state or national borders ship. Until that file is sourced, mockups carry an explicit "approximate,
not a boundary claim" label.

## 4. Motion

**Chrome animates. Data snaps. Anomalies get emphasis.**

- Layout transitions, panel entrances, hover, view changes and marker blooms use **physics-based
  springs** (Framer Motion defaults: stiffness 170, damping 26 <!-- threshold: library defaults, an input, not a measurement -->).
  Panels enter with **staggered children**. Nothing in the chrome snaps.
- **The telemetry line never interpolates.** A reading lands at its measured value immediately.
  An eased spike understates abruptness, and abruptness is what distinguishes sensor fault from
  weather — the entire product. There is precedent: the history route downsamples by taking the
  *first* reading of a bucket, not the mean, because a bucket mean is a number nobody measured.
- **Emphasis fires on the annotation, not the value.** When a reading crosses the operating point,
  an expanding ring, glow and panel lift draw attention to a point already drawn at full height.
  This makes the demo's 1:00–1:40 beat louder, not softer.
- Emphasis animations are **not** subject to the render throttle, so the flagged frame is never
  delayed by batching.

The human has asked for **more animation and UI richness in the final build than any mockup
showed**. That is accepted as a direction, bounded by two rules: motion never fabricates a value,
and motion never costs three-metre legibility on a dense surface. Showpiece interaction belongs on
the INJECT button, the alert panel and the accept/reject controls; the nine-row grid stays calm.

## 5. Material

Premium frosted glass for overlay cards: dark translucent fill, heavy backdrop blur with
saturation, a 1px gradient border that catches light around the rim (cyan→violet), and soft ambient
shadow. Bento composition — **layout C**, chosen by the human: tall map anchoring the left, counts
as their own tiles, alert stream spanning two columns, station grid full-width beneath.

**CardStack is adopted for one station's three variables**, not for the station list. A fanned
stack shows one card well and obscures its neighbours; the Command Centre's job is comparison, and
§19 opens on all nine green at a glance. Temperature / pressure / humidity as three rich cards,
each with its live sparkline as the card's artwork, is one-at-a-time by nature and is where the
component earns its place.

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
components/{map,charts,bento,glass}/
```

**The null rule becomes a type, not a convention.** Generated types make those fields `| null`. A
single `<Figure>` primitive renders null as "never assessed", and nothing else formats a figure.
P7 spent itself stopping the API inventing answers; this stops the last layer re-inventing them.

## 7. Entry

**No separate landing page.** The Command Centre boots through a cold open — brand mark, the map
drawing itself in, markers resolving to live state, panels settling into the bento grid — then
becomes the console. Skippable on click, so rehearsal is not held hostage to it. This gives the
hero moment without a sixth surface (§21 names scope creep as the top project risk).

## 8. Two corrections this phase must carry

1. **`AWS-042` does not exist.** §19's demo script names it as the narrative station; it was an
   invention of the Day-2 mock, deleted in P7. The narrative moves to **`AWS-001`, New Delhi /
   Palam** — what the stream simulator already streams, and the strongest station for §19's
   heatwave beat. ROADMAP §19 should be corrected rather than worked around.
2. **`GET /alerts` is unbounded** (ADR-0067 §4). Adding pagination is a breaking contract move and
   belongs with the page that will do the paging.

## 9. Dependencies

Magic UI, 21st.dev and shadcn-style registries distribute by **copying source into the repo**, so
they add no runtime dependency and nothing resolves at demo time — confirm this per library at
install. Any library that is a real npm package (Componentry among them) needs a one-line
justification in `docs/DECISIONS.md` before it is added; §1.1 makes that non-optional.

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

- The officially-approved India boundary file is **not yet sourced**. It blocks the map's final
  geometry, nothing else.
- Which `benchmarks/results/*.json` run is the published one — still unanswered from P7, and
  `/models/status` reports no metrics until it is. §14.6 forbids a number reaching a surface any
  other way, so the results slide depends on it.
- `AWS-003` and `AWS-005` have no verified city or climate-zone label. They render their ID and a
  dash, not a guess.
