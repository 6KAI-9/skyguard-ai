# DECISIONS — append-only ADR log

One paragraph per entry. Every dependency added and every algorithm chosen over an alternative
gets a record here. Never edit or delete a past entry — supersede it with a new one and
cross-reference.

---

## ADR-0001 — Adopt `docs/ROADMAP.md` as the build contract, distill `CLAUDE.md` from it

**Date:** 2026-08-29 (Day 0)

**Decision:** `docs/ROADMAP.md` (91 KB, 25 sections) is the single source of truth for scope,
architecture, evaluation protocol, and phase plan. It already resolves a conflict between two
prior source documents (a 62-point SkyGuard blueprint and a maximalist "Principal Meteorological
Systems Architect" prompt) — see ROADMAP.md §2 for the full reconciliation table. `CLAUDE.md` at
the repo root is a short distillation of ROADMAP.md §1, §2, and §16 (commands, conventions,
invariants) so the operating rules load into every session's context without the full 91 KB.

**Alternatives considered:** Keep the full roadmap as `CLAUDE.md` directly. Rejected per the
roadmap's own §0.2 — it specifies `CLAUDE.md` as a *distilled* file, and loading 91 KB into
every session context is wasteful and buries the invariants that actually need to be top of
mind.

**Consequence:** `CLAUDE.md` and `docs/ROADMAP.md` can drift. If they disagree, `ROADMAP.md`
wins and `CLAUDE.md` gets fixed to match.

---

## ADR-0002 — §0.4 ground-truth check: PS 26073 text vs ROADMAP.md §2

**Date:** 2026-08-29 (Day 0)

**Decision:** Proceed with `docs/ROADMAP.md` §2's scope resolution unchanged — no contradiction
found between the compiled official-PS text (`docs/PROBLEM_STATEMENT.md`) and the roadmap.

**Findings:**
- The official PS specifies exactly **T, P, RH** as the three input parameters — directly
  confirms the roadmap's §2 cut from 8 sensors to 3 + derived. No 4th measured variable is
  required or implied.
- Official deliverables (real-time alerts, confidence scores, root-cause classification,
  dashboard, sensor health status, optional corrected estimates) map 1:1 onto the architecture
  already planned in §5 and §12–13. Nothing in the official list requires hardware/edge — the
  Software-category, no-ESP32 decision holds.
- **New information not previously in the roadmap: judge evaluation weights.** Innovation &
  Novelty is the single highest-weighted criterion (25%), ahead of Detection Accuracy (20%).
  This supports leading the pitch with the vapour-pressure/thermodynamic-coherence
  differentiator (§10.4, §25) exactly as §19/§23 already plan.
- **Gap: "Energy Efficiency" is a scored criterion (5%) and the roadmap never mentions it.** No
  architecture change needed — CPU-only LightGBM instead of a GPU deep model is already the more
  energy-efficient choice — but the deck (§23) and demo script (§19) should say this explicitly
  as an evaluated point, not leave it implicit. Added as a follow-up for the QA/Docs owner
  (§18) when building slide 6/9.

**Caveat:** the official `sih.gov.in` portal returned `403` to an unauthenticated fetch (full PS
detail requires a registered team login). The text above is compiled from two independent
third-party mirrors, not fetched verbatim from `sih.gov.in` itself. Low risk — both mirrors agree
— but flagged per §0.4's instruction not to proceed on assumption. Re-verify from the team's own
sih.gov.in login when convenient; if it diverges, this ADR gets superseded.
