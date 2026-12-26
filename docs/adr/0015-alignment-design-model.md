# ADR 0015 — Alignment design by PI and VPI

Status: accepted (2026-12-10). It follows the Phase 2 definition's D3, D4, D12, D23, D34, D35, D42 and D43, and
ADR 0013's editing model.

## Context

Builder authors alignments itself (D3). The user chose:
- PI-based horizontal design (D12): a tangent polygon whose PIs carry a radius and its transitions;
- VPIs with circular vertical curves by radius;
- cant designed per curve, with ramps;
- the three transition and ramp types of D23;
- one alignment per track (D4).

The domain's LRS stays continuous absolute metres, and chainage breaks are a labelling layer (D42). An
imported alignment stays recorded, and editing it creates a derived design (D43). The same tools serve roads,
with crossfall in place of cant (D35).

Today an `Alignment(H, V, cant)` is an evaluated element chain. `lrs`, frames, meshes and goldens build on
it.

## Decision

1. **`AlignmentDesign` is the source of truth for an authored alignment, and it evaluates to the existing
   `Alignment`.**
   - Nothing downstream of `Alignment` changes: `lrs`, `frames()`, frame tables, meshes, goldens.
   - It lives in the `design` package.
   - Evaluation is pure and deterministic: the same design always gives a bit-identical `Alignment`.
2. **Horizontal: an ordered list of PIs.**
   - The first and last PIs are the start and end points.
   - Each inner PI holds:
     - its position (E, N);
     - a radius R. The evaluator accepts an angle point with no radius; refusing one for rail modes, or
       allowing it for service roads, is the rule pack's check;
     - an entry and an exit transition, each with a type (none, clothoid, cubic parabola, Bloss) and a
       length;
     - locks: the position, R, and the transition lengths.
   - Evaluation builds tangent → transition → arc → transition → tangent per PI with the exact elements of
     the kernel. It solves each PI's tangent lengths in closed form from each transition's end vector and end
     heading, so one formula serves every transition type. The heading a transition turns is set by its kind
     (`pi_solver.turn_of`): 0 for none; L/(2R) for a clothoid and for a Bloss, whose curvature averages
     (κ0 + κ1)/2 over the element, so its turn equals the clothoid's (a test pins it against the element's
     own end heading); atan(X/(2R)) for a cubic parabola, X being its projected length
     (`projected_length_from_arc`), which is the element's own end heading. The arc between the two
     transitions then has length R(D − τ1 − τ2), each τ from its own kind. A cubic parabola whose turn
     passes the PI's deflection is infeasible, named at its PI. A cubic parabola whose end deflection
     atan(X/(2R)) passes the 24.09 degree limit is a warning, not a refusal (see severities below). A
     cubic parabola's curvature at its free end is (1/R)(1+q²)^(-3/2), q = X/(2R), not 1/R, so at each junction
     with the arc it steps the curvature by (1/R)(1 − (1+q²)^(-3/2)), positive at the entry and negative at the
     exit; `HorizontalAlignment.discontinuities` reports it, and the other junctions are continuous. A turn
     that is not finite (a length too large for its radius) is infeasible. `tangent_lengths` takes its
     symmetric closed form only when the entry and exit lengths are equal and their kinds are equal; any other
     pair uses the general chain.
   - Non-finite or negative lengths, non-finite coordinates, heights or cant, and an applied cant not below
     the base width are infeasible, never evaluated.
   - Severities: each reason is an error or a warning. An error is infeasible; a warning is built as drawn
     and carried by the evaluation (`Evaluation.warnings`), named at its PI. Feasibility refuses on errors
     alone, so an edit or a derivation that only adds warnings is accepted and shows them. The one warning
     is a cubic parabola past its 24.09 degree limit, where its curvature stops rising monotonically.
   - A PI whose curve and transitions do not fit between its neighbours' curves is **infeasible**:
     - the evaluation reports it and draws nothing past it in a ghost;
     - a commit that would leave it infeasible is refused with the reason ("the curves at PI 4 and PI 5
       overlap by 23.4 m").
3. **Vertical: VPIs.**
   - Each VPI holds its station and height, with a vertical curve by radius at each inner VPI.
   - The curve is the kernel's vertical curve: the parabola of length L = R·|g2 − g1| tangent to both
     grades. That is LandXML's and the importer's convention, so design and import agree exactly. Against a
     true circle it differs by at most 0.8 mm in height and 0.11 m in extent, for |g| ≤ 6 % and R ≥ 500 m.
     A true circle would need the kernel, the importer and the goldens to change together.
   - A VPI keeps a kind label (circular or parabolic) for exchange; evaluation is the same for both.
   - VPI stations are absolute metres on the design's own horizontal. When the horizontal's length changes,
     a VPI is kept at its station or by proportional mapping inside the changed span (decision 6).
   - Overlapping vertical curves are infeasible, like the horizontal case.
4. **Cant and crossfall.**
   - Per horizontal curve: the applied cant D (mm), or crossfall (%) for a road.
   - Its ramps follow the curve's transitions by default: the same length. A ramp's shape of None follows
     the transition at that end: clothoid → linear, Bloss → Bloss, cubic parabola → linear, none → linear.
     An explicit "linear" or "bloss" overrides the transition. A design whose ramps are all linear keeps no
     ramp shapes.
   - A ramp may be set explicitly: its length and its shape. An entry ramp starts where the entry transition
     starts, and an exit ramp ends where the exit transition ends. An offset from the transition is not
     modelled in the MVP.
   - The pivot follows ADR 0006 and CLAUDE.md: `lrs.frames` stays the one place the roll is applied.
   - Cant is a magnitude, tilting towards the inside of the curve, as `CantProfile` stores it. Negative
     cant is refused. Reverse cant (turnouts in canted track, Phase 3) will need a signed value in
     `CantProfile` and in `lrs.frames` first, for example positive towards the inside and
     roll = −sign(κ)·sign(D)·asin(|D|/base). That change belongs to ADR 0006 and this ADR together, and
     the design layer follows it, never the other way round.
   - A road's rotation axis comes from its rule pack (open question O10).
5. **Chainage breaks** are a list of (absolute station, back value, ahead value) on the design.
   - They map absolute metres to displayed km for every label, readout, drawing and export (D42).
   - LandXML and IFC carry them.
   - Inside the domain, stations stay absolute.
6. **An edit is span-local, with a station shift beyond.**
   - The changed span [s0, s1] is tight: from the earliest to the latest curve start and curve end, before and
     after the edit, of the curves that actually change.
     - A radius or transition change at PI k spans only PI k's curve.
     - Moving a VPI changes the grades on both sides of it, so the span runs from the previous VPI's curve
       start to the next VPI's curve end.
     - A vertical-radius change at VPI k spans only that vertical curve, the wider of its old and new extent.
   - **The ends.** The first straight runs from the alignment start to the first curve, and the last straight
     from the last curve to the end. The profile extrapolates its first and last grades beyond the first and
     last VPI.
     - An edit that turns the first straight spans from the alignment start: moving PI 0 or PI 1, or
       inserting or deleting at index 1.
     - An edit that turns the last straight spans to the alignment end, the same way.
     - An edit that changes the first grade (VPI 0 or VPI 1) spans from the alignment start when VPI 0 lies
       after it.
     - An edit that changes the last grade spans to the alignment end when the last VPI lies before it.
   - The span includes the profile's consequences. When a horizontal edit moves VPIs inside the span, the span
     reaches back to the curve start of the last VPI before s0, and on to the curve end of the first VPI
     beyond s1. The end rules above then apply to the VPIs it reaches.
   - The span is topological, not a comparison of values: it may include stations whose values happen to be
     unchanged, as on a flat profile, but it never excludes a station whose value changes.
   - Outside the span, everything keeps its geometry: position, height and cant at stations shifted by Δ,
     the change in length.
   - A commit result (ADR 0013) reports, per alignment:
     - the changed span before and after;
     - Δ.

     The client replaces the span of its frame table and shifts the tail's stations by Δ, rather than
     refetching the tail.
   - **Downstream LRS anchors** (D29), such as VPIs, objects and junctions beyond s1, have Δ added to their
     stations, so they stay where they are on the ground.
   - **Anchors inside the span**, including an anchor exactly at s1 such as the end VPI, map
     proportionally: s′ = s0 + (s − s0)·(s1′ − s0)/(s1 − s0).
     - The mapping keeps the order, is continuous with the tail's shift, and moves no anchor by more than
       |Δ|, so it never refuses a feasible edit. Keeping stations and clamping was rejected: clamped anchors
       can coincide.
     - An anchor that the edit moved by more than its tolerance is flagged as an issue for review (the
       session's check, from the stations before and after).
   - Chainage breaks follow the same rules: beyond s1 they shift by Δ, and inside the span they map
     proportionally.
   - **Displayed km downstream** can be kept: the edit may add a chainage break at s1′, whose back value is
     the displayed chainage there and whose ahead value is the displayed chainage s1 had before the edit.
     It is an option on the tool, on by default for an edit of an existing line and off for a new design.
     This is the familiar station equation.
   - An edit takes the committed evaluation as its base and returns the new evaluation with the design and
     the span, so a preview costs one span evaluation.
7. **Derived designs from imports (D34, D43).**
   - An imported `Alignment` (LandXML, IFC, COYPU) stays recorded as its source. Editing it first derives
     an `AlignmentDesign`:
     - the tangents from its line elements;
     - each curve's R and transitions from its arc and spiral elements;
     - the PIs from intersecting the tangents;
     - the VPIs from the profile's grade lines;
     - the cant from its cant rows.
   - The derivation re-evaluates and compares the result with the import at dense samples.
     - **Within tolerance** (1 mm in position; 0.1 mm in height; in station, 1 mm plus 1e-7 of the distance
       from the start): the design is exact for practical purposes, and editing proceeds.
       - The station allowance grows with length because imported files are rarely consistent to better than
         about 1e-6 rad between elements, and re-solving each chain exactly changes arc lengths by
         millimetres that accumulate. The cumulative drift is reported separately.
       - A first or last VPI within the station tolerance of the rebuilt start or end snaps to it.
       - Cant ramps that differ from their transitions are derived as explicit ramps. Every derived ramp is written
  with an explicit shape ("linear" or "bloss", never None), read from the source profile's shape for its
  interval, and its length is read from the profile's own stations, so it is exact. Collinear lines merge.
       - Inexpressible runs get a direct sentence, such as an arc of 180° or more, a reverse curve with no
         tangent, or two arcs back to back.
     - **Outside it**, for example an element sequence a PI design cannot express: the alignment stays
       source-driven. The tool says which elements could not be represented, and a later element-chain
       editor (Phase 5) handles it.
   - A golden pins the Kralupy derivation.
   - A re-import of the source gives a change report against the design: accept per element, or ignore.
   - **Kinks and a chosen tolerance (amended 2026-12-21, T-256).**
     - A heading jump of more than 0.01° between two consecutive elements is a kink. The threshold is the
       project setting `import.kink_deg`, from above 0 to 10°. Two straights that meet at an angle are a
       corner, which a PI without a curve keeps exactly, so they are not a kink.
     - The LandXML and COYPU imports warn once, keyed `alignment.heading_kink`, with the station and angle
       of the first ten kinks and the count of the rest. The full check run lists every kink as an issue
       `alignment.heading_kink` of the imported alignment, severity warning.
     - A PI design has no kinks, so before it solves, the derivation refuses an import with one, keyed
       `design.derive_kinks` with the first kink's station and angle and the count. Before this rule a kink
       was refused as a position deviation or as two curves that overlap, which named the wrong cause.
     - The tolerance is the user's choice: 1 mm by default, and 5, 10 or 50 mm, or any value up to 100 mm.
       The station tolerance equals the position tolerance. The station's relative allowance and the
       height tolerance are their defaults scaled by the same factor, capped at 0.01 and 50 mm.
       `design.derive` refuses a tolerance above its limit (`design.derive_tolerance`), which is 0.1 m for
       the position and the station, 0.01 for the relative allowance and 0.05 m for the height.
     - The derivation report records the tolerance (`tolerance_m`), and the alignment summary shows it for
       the design (`derived_tolerance_m`). A tolerance above 1 mm adds a note to the report that names it.
8. **Derived tracks (D4).** A track derived from a reference keeps the reference's id and a spacing rule:
   - a constant offset;
   - widening in curves from the rule pack;
   - local overrides by station range.

   It is regenerated when the reference changes, and it is an `AlignmentDesign` of its own with its own
   LRS.
   - **Span-local re-derivation (amended 2026-12-14, T-205).** When the reference changed in one span,
     only the derived PIs whose offset reads a changed reference PI are derived again: the changed PI's
     neighbours, k−1 to k+1, and the new ends. The horizontal is rebuilt from the units the old track
     had.
   - The profile is projected again only at the stations whose reference point moved or that lie in the
     changed span. Every other station is its old derived station shifted by Δ (§6). Where the
     reference profile's shape changed, the whole profile is projected.
   - **Profile by cross-sections (amended 2026-12-26, T-309).** In each cross-section normal to the reference both
     tracks have the same rail level. The reference's VPIs at their projected stations do not give that alone,
     since the two tracks are not equally long in a curve. The derivation therefore gives each
     transition on a grade a vertical curve of its own, rounds a joint without a transition by a curve of at
     most 2 m, and cuts a vertical curve of the reference at the joints under it. The curves touch, so the
     gradient never turns at a point. A VPI it adds has `VPI.derived`: it is part of the
     derivation, so the checks take the parts of one grade line as one line and touching curves as
     one curve, and an edit of it, after detaching, makes it the designer's. The profile is projected whole on each
     regeneration, and the points that did not move keep their values bit for bit.
   - `derive_parallel_full` stays the reference. The span-local result equals it within 1e-9 m in
     position and in profile station: a profile station comes from a Newton projection, so 1e-12 is
     out of reach.
   - **Station extent (amended 2026-12-15, T-244).** A derived track may carry a station extent: a partial track covers
     the reference stations `[from, to]`, and its geometry is the whole derived track's over that range.
     - Both ends lie on reference straights, at least 1 m from their tangent points, outside the whole derived
       track's vertical curves and cant ramps, at least 50 m apart, and inside the reference. Each end is the
       reference point at its station moved by the spacing along its straight's normal. A refused extent is
       keyed `design.parallel.extent_order`, `design.parallel.extent_outside` or
       `design.parallel.extent_not_on_straight`, each with its station and the nearest straight's range.
     - The partial PI polygon is its start point, the derived PIs of the reference PIs inside the extent with their
       curves, cant and transitions, and its end point. Its profile is the whole track's VPIs inside the extent with
       an end VPI at each cut, at the whole track's height there. Its stations start at `from`.
     - A reference edit regenerates the partial track in full over its whole length, with the same extent, and the
       track's span is the whole track. `design.set_parallel_extent` sets or clears the extent in one undoable
       command. The record stores `extent` only when it is set, so a whole track's record is unchanged.
     - A crossover follows the existing junction rules: it solves inside the extent, and outside it
       `junction.outside_track` applies. No junction code depends on the extent.
9. **Ghost readouts (I2)** are computed by the preview, not by kinematics:
   - length, angle, R, A, gradient;
   - the permitted speed: from R, the applied cant and the rule pack's cant deficiency limit,
     v = sqrt(R · (D + I) / 11.8) in km/h with D and I in mm;
   - and its conflicts with the rule pack.

   COYPU's exact speeds come from the background run (D13, D55).
10. **Exchange.** The writer of LandXML (T-169) and later IFC 4.3 export the evaluated elements, plus the PI
    and VPI design where the format can carry it: LandXML's `<CoordGeom>` elements with `<PI>` data, and
    `<ProfAlign>` `<PVI>` with `<CircCurve>`.

## Alternatives rejected

- **An element-chain editor first.** It is precise, but slow to design with. The user chose PIs (D12). It
  stays the Phase 5 fallback for imports a PI design cannot express.
- **Downstream objects keep their absolute stations** after an edit. They would slide along the track by Δ,
  so a platform 5 km away would move because of a curve near the start.
- **Restationing the whole alignment** after every edit, with no Δ. Every downstream frame table and anchor
  would be rebuilt, which breaks the 300 ms commit (D32).

## Consequences

- `design` gains `AlignmentDesign`, its evaluator, its feasibility checks and its derivation from an
  `Alignment`.
- The protocol gains the span-and-Δ delta, the preview and the design commands, and `document` gains its
  table.
- The kernel needs a fast PI solver for each transition type. The Bloss solver is the slowest, and must fit
  the 16 ms preview budget for a 2 km span.
