# T-177 — Bloss and cubic-parabola transitions in alignment design

**Milestone:** P2.M2 Alignment design. **Depends on:** T-165 (the elements), T-172 (the design core).
**ADRs:** 0015 (alignment design model), 0006 (cant).

## Why

T-172 built the PI and VPI design layer before T-165 had added the Bloss and cubic-parabola elements. So
`domain/design/pi_solver.py` accepts only `none` and `clothoid`. Any other `TransitionSpec` kind is refused
with "is not available in this build (T-165)", and so is a Bloss cant ramp. `derive` also refuses an imported
curve whose transitions are not clothoids. Both elements are now on master, so this task plugs them in.

## Deliverables

- `backend/src/coypu_builder/domain/design/pi_solver.py`:
  - `turn_of`, `spiral`, `arc_length` and `symmetric_shift` handle every kind in `TRANSITION_KINDS`;
  - `AVAILABLE_TRANSITIONS` becomes all of them;
  - `UNAVAILABLE_NOTE` and `TransitionUnavailable` are removed if nothing uses them any more.
- `backend/src/coypu_builder/domain/design/alignment_design.py`:
  - feasibility for the new kinds (below);
  - Bloss cant ramps, with the "not available" issue removed.
- `backend/src/coypu_builder/domain/design/cant_design.py`: emits `CantProfile.ramp_shapes`, so a Bloss ramp
  reaches `lrs.frames` as a Bloss ramp.
- `backend/src/coypu_builder/domain/design/derive.py`: a spiral, arc, spiral run whose transitions are Bloss
  or cubic-parabola elements derives to the matching `TransitionSpec` kind.
- `backend/tests/test_design_transitions.py` (new). Extend T-172's test modules only where a parametrised kind
  list belongs there.
- `tools/make_golden.py`: add a Bloss PI and a cubic-parabola PI to `alignment_design()`. Regenerate with the
  tool. Only `alignment_design.json` may change, and only by the added cases.
- `docs/data-contracts/geometry.md` or ADR 0015: one paragraph on how each kind's turn and tangent length are
  computed. Choose one place and say which.

## Contract

The signatures in `domain/design/__init__.py` do not change. A `TransitionSpec.length` is the element's arc
length, the domain's convention for every station.

| Kind | Element built | Turn τ for a transition of length L into radius R |
|---|---|---|
| `clothoid` | `Clothoid(x, y, h, L, k0, k1)` | L / (2R), as now |
| `bloss` | `BlossCurve(x, y, h, L, k0, k1)` | L / (2R). The Bloss curvature's mean over the element is (k0 + k1)/2, so its turn equals the clothoid's. Prove it with a test against the element's own `heading_end` |
| `cubic_parabola` | `CubicParabola(x, y, h, L, R, σ, is_exit)` | atan(X / (2R)), where X = `projected_length_from_arc(L, R)` |

Then:
- **Arc length.** The arc between the two transitions has length R·(D − τ1 − τ2), each τ from its own kind.
  `arc_length` takes both kinds and no longer assumes clothoids.
- **Shift and offset.** p and k come from each element's own end point and turn, as `shift_and_offset`
  already does. The symmetric shortcut is used only when both kinds and both lengths are equal.
- **The cubic parabola's curvature step.** The element ends at curvature (1/R)(1 + q²)^(−3/2), not 1/R, so it
  meets the arc with a small step. That is the element's nature. It is not an infeasibility, and
  `HorizontalAlignment.discontinuities` reports it as it does for imports.
- **Feasibility for the new kinds.** Each issue is one sentence naming the PI, and carries a severity
  (amended 2026-12-10: `Issue.severity` is `error` by default, or `warning`; only errors refuse):
  - a cubic parabola whose q = X/(2R) exceeds `DEFLECTION_LIMIT_Q`, so its end deflection is above 24.09°, is
    a **warning**: the design evaluates, derives and imports, and `Evaluation.warnings` carries it;
  - a cubic parabola longer than its radius allows (`projected_length_from_arc` refuses it) is an error;
  - the existing rule, transitions that turn more than the deflection, is an error.
- **Cant ramps.** A `CurveCant` ramp of shape `"bloss"` becomes a Bloss interval in
  `CantProfile.ramp_shapes`. `"linear"` stays linear. `None` follows the transition at that end (amended
  2026-12-10, ADR 0015): clothoid, cubic parabola and none give linear, and Bloss gives Bloss. `derive`
  always emits the shape explicitly. A profile whose ramps are all linear keeps `ramp_shapes=None`, so
  existing designs evaluate bit-identically.
- **Derivation.** `derive` maps an imported `bloss` or `cubic_parabola` segment to the same kind. The
  deviation report and its tolerances apply unchanged. An imported cubic parabola past the deflection limit is
  derived anyway, with a deviation note, because the import already warned about it.
- **Edits.** Changing a transition's kind (for example clothoid to Bloss) is a transition edit with T-172's
  span rules. Nothing new is needed beyond the kind passing through.

## Acceptance

1. **Evaluation.** For each kind, a single-PI design (entry and exit of the same kind, and each mixed pair)
   evaluates to an alignment whose:
   - elements are of that kind;
   - transitions end at the TS and ST that T1 and T2 predict, within 1e-9 m;
   - outgoing straight's heading equals the PI's outgoing tangent heading, within 1e-12 rad.

   Test deflections of 5°, 30° and 90° for Bloss and clothoid, and 5° and 20° for the cubic parabola.
2. **Round trip through derive.** Evaluate a design that has one curve of each kind, then derive a design
   from the result. The derived design has the same PIs within 1e-9 m and the same kinds, radii and lengths
   within 1e-9.
3. **Bloss cant.** A Bloss-ramped curve gives `lrs.frames` rolls equal to T-165's Bloss ramp evaluated
   directly, within 1e-12 rad. An all-linear design's frames are bit-identical to master's.
4. **Refusals.** Each new feasibility rule has a test that checks the sentence names the PI.
5. **No regression.**
   - T-172's 228 design tests pass, with the "not available" tests replaced by tests of the new behaviour.
   - The golden suite passes with only the added `alignment_design.json` cases changed.
   - The random-edit property test still finds 0 changes outside the span, with Bloss and cubic kinds added
     to its generator.
6. **Mutants**, each run on a scratch copy and reported in a table:
   - Bloss turn L/(3R);
   - the cubic parabola's turn using L instead of X;
   - the arc length ignoring the exit's kind;
   - the Bloss ramp written as linear.

   Each must fail at least one test.

## Out of scope

The client (T-174), the design service (T-173), and signed reverse cant (F98).
