# T-178 — Derived parallel tracks: offset, widening in curves, regeneration with the reference

**Milestone:** P2.M3 Tracks, sections, earthworks. **Depends on:** T-173 (the design service), T-177 (every
transition kind), T-176 (templates carry the track spacing).
**ADRs:** 0015 §8 (derived tracks, D4), 0013 (commands, span-local deltas), 0016 (definition files).

## Context

ADR 0015 §8 says how a second track works:
- It is derived from a reference track.
- It keeps the reference's id and a spacing rule: a constant offset, widening in curves from a rule, and
  local overrides by station range.
- It is regenerated when the reference changes.
- It is an `AlignmentDesign` of its own, with its own LRS.

Phase 2's exit asks for "a double track … designed and edited in any mode by PI and VPI".

## The geometry (the contract the tests pin)

The reference design has PIs Pᵢ, with radius Rᵢ, transitions (kind, L) and cant. The derived track is on side
`s`: +1 is left of the reference's direction of travel, −1 is right. Its spacing is `d` on straights.

1. **The tangent polygon.**
   - Each straight of the reference is offset by s·d along its left normal.
   - The derived PIs are the intersections of consecutive offset straights. The end points are the reference
     ends, moved by s·d along the end straight's normal.
   - At an inner PI, the derived PI lies on the angle bisector, at d / cos(Dᵢ/2) from Pᵢ.
2. **The arcs are concentric with the reference's arcs.** The track on the inside of the curve has radius
   R − (d + eᵢ); the one on the outside has R + (d + eᵢ). Here eᵢ is the widening in that curve from the
   spacing rule (item 4), so in the arc the spacing is exactly d + eᵢ.
3. **The transitions keep the arcs concentric.**
   - The two centres coincide exactly when R' + p' = R + p ± d, where p is a transition's shift (T-172's
     `shift_and_offset`), with − when the derived track is on the inside of that curve and + when it is
     outside. With R' = R ∓ (d + e), that means p' = p + e on the inside and p' = p − e on the outside.
   - The reference never moves, so the derived track takes the widening on both sides of a curve. On the
     outside, a widening larger than the reference's shift is infeasible (acceptance 4).
   - The derived track keeps the reference's transition kinds.
   - It solves each transition length L' so that p'(L', R') meets that condition, by a bracketed scalar solve
     to 1e-9 m on the shift. Entry and exit are solved independently.
   - If no L' ≥ 0 gives the required shift, the derived design is refused at that PI. The sentence names the
     PI, the spacing and the widening, for example "the widening of 0.3 m at PI 4 needs a longer transition
     than the 120 m straight allows".
4. **The spacing rule**, stored with the derived track:
   - `d`, in metres;
   - optional `widening`: a list of `(max_radius_m, e_m)` rows, where the row with the smallest
     `max_radius_m ≥ R` applies, and none means e = 0;
   - optional `overrides`: station ranges on the reference with their own `d`.

   T-176's template gives the default `d`, and this task adds an optional `widening` table to `template/1`.
   - **Overrides in this task:** an override that changes `d` is allowed only over a range that starts and
     ends on reference straights. It inserts two reverse curves, or an S of straights and arcs, into the
     derived polygon there, with the template's default radius. If it cannot fit, it is refused with a
     sentence.
   - If that is too much for this task, report it. Overrides may be deferred, but `d` and widening may not.
5. **The vertical profile.**
   - The derived track's VPIs are the reference's VPIs at their projected stations (the derived station of
     the point on the derived track nearest to the reference VPI's position), with the same heights and
     vertical radii.
   - The derived heights are within 1 mm of the reference's heights at the projected cross-sections. Measure
     and report the worst.
6. **Cant.** The cant per curve is copied from the reference, by default. The ramp lengths follow the derived
   transitions. A derived track can override its own cant per curve.
7. **Stations.**
   - The derived track has its own LRS: it starts at the reference's start station and is continuous.
   - `alignment.frame_table` serves it like any design.
   - A cross-reference `reference_station(s_derived)` and its inverse are served for the client's bands and
     the shared cursor (T-175). They are computed by the backend, on the frame tables.

## Deliverables

- **Backend:**
  - `backend/packages/design/src/coypu_design/alignment/parallel.py`: `derive_parallel(reference:
    AlignmentDesign, rule: SpacingRule, side: int) -> AlignmentDesign | Infeasible`;
  - `SpacingRule`, as frozen dataclasses;
  - the `template/1` widening table;
  - commands:
    - `design.add_parallel {reference_id, side, rule?}`;
    - `design.set_spacing_rule {design_id, rule}`;
    - `design.detach {design_id}`, which turns a derived track into an independent design.
  - Regeneration: after any command that changes a reference design, its derived tracks are regenerated in
    the same command, and so share its undo. The reply's span list names every changed alignment.
  - The station cross-reference read-only method.
  - Tests: `test_parallel_tracks.py`.
- **Client** (`coypu_alignment`):
  - "Add parallel track" on the Alignment ribbon tab, with the side and the spacing, defaulting to the
    template's;
  - the spacing rule in the Inspector for a derived track;
  - a derived track's PIs drawn as non-draggable handles, with a tooltip saying "derived from <reference>;
    detach to edit";
  - "Detach".
  - Tests.
- The manual pages, in `en` and `cs`.

## Acceptance criteria

1. **Straights and arcs.** On a synthetic reference with three curves (clothoid, Bloss, cubic parabola; one
   left and two right) and d = 4.0 m:
   - the distance between the two tracks, sampled every metre on the reference's straights and arcs, is d
     within 1e-6 m;
   - with widening e = 0.2 m for R ≤ 600 m, it is d + e within 1e-6 m in those arcs.

   Over the transitions, report the deviation profile.
2. **Concentric.** In each derived arc, the centre coincides with the reference arc's centre within 1e-9 m.
3. **Regeneration.** Moving a reference PI regenerates the derived track:
   - only the derived span that maps onto the reference's changed span changes, plus its Δ;
   - one Ctrl+Z restores both tracks bit-identically.
4. **Refusals.**
   - A widening that needs a negative transition length is refused, naming the PI.
   - A spacing larger than the smallest inner radius is refused.
   - A reference edit that makes its derived track infeasible is refused as a whole, with the derived track's
     sentence, and changes nothing.
5. **Kralupy.** A parallel track at 4.0 m on the Kralupy-derived design:
   - it derives;
   - its frame table is served;
   - its profile is within 1 mm of the reference at projected cross-sections;
   - it exports to LandXML (T-169) and reads back.
6. **Detach.** A detached track keeps its geometry bit-identically, becomes draggable, and no longer follows
   the reference. Undo re-attaches it.
7. **Mutants**, each failing at least one test:
   - the bisector distance d instead of d / cos(D/2);
   - the shift correction with the wrong sign, p′ = p − e on the inside of a curve;
   - the transition length copied instead of solved;
   - the profile copied by equal station instead of by projected station.

## Out of scope

- Junctions and crossovers between the tracks: Phase 3.
- Section assemblies and the corridor: T-179.
- More than two tracks: derive again from either track, which works with no extra code. Test one triple-track
  case.
