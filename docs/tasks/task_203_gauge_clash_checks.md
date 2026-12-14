# T-203 — Checks, part 2: gauge infringement and clashes (Part A); earthworks, drainage and junctions (Part B)

**Milestone:** P3.M4 Checks. **Depends on:**
- Part A: T-189 (the check engine), T-191 (placement), T-192 (models), T-195 (structures), T-197 (systems by
  rule), T-190 (the issue list).
- Part B: Part A and T-180 (the cross-section view).

**ADRs:** 0021 (rules and checks), 0022 (placement), 0018 (sections), 0006 (the LRS model), 0013 (live checks
in the commit).

## Context

P3.M4's exit asks that a rule pack loaded from a file flags a radius, a gauge infringement and a clash, each
linked to its object. T-189 built the engine with the alignment, speed and spacing checks. Its `DocumentView`
sees only designs.

This task adds the two families that read objects:
- **clearance:** an object inside a track's structure gauge;
- **clash:** two objects that overlap.

Part B adds earthworks, drainage and junction checks. Its contract is at the end, and it starts after T-180
lands.

## Part A — Deliverables

- `coypu_design.checks`:
  - `objects.py`: the `CheckObject` value and its geometry: oriented boxes, track-relative swept profiles,
    their cross-section at a station, and box-to-box separation;
  - `clearance.py`: the gauge check;
  - `clash.py`: the clash check.
- `registry.DocumentView` gains `objects()`, and `StaticView` gains an `objects` field. The default is empty,
  so every existing check and test is unchanged.
- The server's check view builds the objects from the document:
  - placed objects, from their pose and their item's local bounds;
  - generated objects, from rule generators and the array and scatter generators;
  - structures, as swept profiles over their station ranges;
  - platforms, as swept profiles.

  An item's local bounds are computed once per mesh hash and cached beside the mesh. The pure package gets
  numbers, never meshes or blobs.
- Placement, generator and structure commits run live checks on their spans, as design and junction commits do
  (`commands.LIVE_CHECKS_PREFIX`).
- The example packs gain the new limits, with synthetic round values.
- The client: an issue with object ids selects and frames its object in 3D, and its marker sits at the
  object's position. It reuses T-190's issue list and T-193's object selection.
- Tests, the `ipc.md` regeneration, and the manual's chapter 17 (checks) amended in `en` and `cs`.

## Part A — Contract

1. **`CheckObject`** is a frozen dataclass:
   - `id` and `guid`;
   - `kind`: `placed`, `generated`, `structure` or `platform`;
   - `category`: the item's catalogue category;
   - `group`: the assembly instance or generator it belongs to, or None;
   - `contacts`: the ids it is meant to touch (its attach parent and children, a foundation);
   - **geometry**, one of:
     - `boxes`: world-space oriented boxes (centre E, N, H; three unit axes; three half extents; float64);
     - `profile`: `(design_id, s_from, s_to, polygon)`, a `(y, z)` polygon in the design's track frame, swept
       between two stations.
   - `stations`: per design, the `(s_from, s_to)` range the object occupies, used for spans and for the issue's
     station range.
2. **The gauge check** (`clearance.gauge`, family `clearance`, span-local):
   - **Limits:**
     - `gauge.<name>`, the outline named by the mode's `gauge.default`;
     - `clearance.min`;
     - optionally `gauge.widening`, an expression in `R` (m) giving the outline's widening on a curve. Without
       it, the outline is used unwidened, and the check's summary says so.
   - **Every station goes through the one frame function.** For each design and each object within 10 m of its
     axis, the object is cut by the plane normal to the track at stations along its range. Those stations are
     its ends and every ≤ 1 m between them. The cut's `(y, z)` polygon comes from `coypu_kernel.lrs.frames`,
     cant included; nothing else applies cant (CLAUDE.md).
   - **An issue** is raised where the polygon comes closer to the outline than `clearance.min`, or enters it.
     Neighbouring infringing stations merge into one station range.
   - **The issue's fields:**
     - `objects`: the object and the design;
     - `value`: the smallest signed distance in m, negative inside;
     - `limit`: `clearance.min`;
     - `key` `checks.gauge_infringement`;
     - severity `error`.
3. **The clash check** (`clash.objects`, family `clash`, span-local):
   - **Limit:** `clash.tolerance` (a new limit name; record it in ADR 0021's list).
   - **Pairs:** a broad phase by station bucket, or by a world grid for objects with no station, then an exact
     narrow phase:
     - box against box: the separating-axis test with all 15 axes, giving the penetration depth;
     - a box against a profile, or a profile against a profile: through cross-sections at ≤ 1 m.
   - **No issue when:**
     - the penetration is ≤ `clash.tolerance`;
     - the two share a `group`;
     - either lists the other in `contacts`.
   - **The issue's fields:**
     - `objects`: both objects;
     - `value`: the penetration in m;
     - `key` `checks.clash`;
     - severity `error`.
4. **Stability.** Issue ids follow ADR 0021: the check, the sorted object ids, and the station bucket. They
   survive a re-run and an unrelated edit elsewhere. A span-local run equals the full run restricted to the span
   (`registry.restrict`).
5. **A missing limit** skips the check, which is reported as `not checked` (ADR 0021). It never passes.
6. **Performance,** on Kralupy with the example systems generated (catenary masts on both tracks, platforms,
   signals, one bridge):
   - a live gauge and clash check on a 2 km span: median ≤ 30 ms, through `timing_budget.assert_within_budget`;
   - the full `checks.run` job: ≤ 2 s;
   - an existing commit's 300 ms budget still holds.

## Part A — Acceptance criteria

1. **A mast and the gauge.** A mast placed beside a straight track:
   - at an offset that puts its face inside the outline, it gives one gauge issue, linked to the mast and the
     design;
   - at an offset 0.05 m beyond `clearance.min`, it gives none.
2. **Cant matters.** On a canted curve, a mast on the inside at an offset that is clear without cant infringes
   with it, and the reverse on the outside. A mutant that skips cant fails this test.
3. **A platform.** A platform whose edge sits too close infringes over its whole length. The issue's station
   range equals the platform's within 0.5 m.
4. **A clash.** Two masts placed 0.2 m apart with overlapping boxes give one clash issue linked to both.
5. **No clash where none is meant.**
   - A mast and its own foundation (one assembly) give none.
   - Two objects touching within `clash.tolerance` give none.
   - A mutant that drops the group exclusion fails.
6. **Rotated boxes.** Two boxes rotated about different axes, separated only along an edge-to-edge cross axis,
   give no clash. A mutant that tests only the 6 face axes fails this test.
7. **Span-local equals full.** The span-local and full results agree on 50 random spans and edits. The issue
   ids stay stable through an unrelated edit 5 km away.
8. **A pack without `clearance.min`** reports the gauge check as `not checked`.
9. **The phase's exit test.** A live test loads a rule pack from a file and gets a radius issue, a gauge
   infringement and a clash. Each one, picked in the client's issue list, selects its object or design in 3D.
10. **Performance** as in contract 6. The gates, hygiene, the LF check, and both full suites, run separately,
    pass.

**Mutants (at least 5), each on a byte-exact backup with the restore verified by sha256:**
- cant ignored;
- the widening ignored;
- the group exclusion removed;
- the face axes only;
- a wrong span restriction.

## Part B — Earthworks, drainage and junctions (starts after T-180 lands)

1. **Earthworks** (family `earthworks`), from the corridor sweep (T-179):
   - `cut_slope.max` and `fill_slope.max`: a built slope steeper than the limit, with its station range;
   - `formation.min_width`: a formation narrower than the section requires.
2. **Drainage:** `drainage_gradient.min`. A side drain or the formation whose longitudinal gradient stays below
   the limit for more than `drainage.flat_length.max` gives one issue per flat run.
3. **Junctions** (family `alignment`):
   - `junction_spacing.min`: the distance between neighbouring junctions on one track, from the end of one to
     the start of the next;
   - `junction.in_transition`: a junction placed in a horizontal transition, a cant ramp or a vertical curve.
4. **The client:** the cross-section view (T-180) draws the mode's gauge outline at the cursor, tilted by cant
   as returned, and shows an infringing object's cut in the issue colour.
5. **Acceptance:** each check has a hand-built positive case and a negative case, a span-local versus full
   equality test, and a mutant. The live budget is unchanged.

## Out of scope

- Kinematic gauge envelopes (Phase 5).
- Clashes with terrain or buildings from context layers.
- Per-design gauge overrides: the mode's default gauge applies.
- BCF export of issues (P4.M3).
