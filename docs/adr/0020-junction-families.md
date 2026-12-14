# ADR 0020 — Junction families: parametric geometry, generated legs and one node per junction

Status: accepted (2026-12-11)

Builds on ADR 0006 (one multi-modal LRS model and its topology graph), 0015 (alignment designs and derived
tracks), 0016 (definition files), 0013 (commands and generated entities) and 0018 (sections). Covers D24, D25
and the junction half of D38.

## Context

Phase 3 opens with junctions. P3.M0 asks that:
- each junction type places on a track;
- placing it creates its diverging alignment and its node;
- the network passes `topology.validate`;
- the junction survives an edit of the main track.

D25 names the kinds: simple turnouts, crossovers and scissors crossovers, diamonds with single and double slips,
and curved turnouts. D38 adds tram turnouts and street crossings.

D24 fixes the shape of the answer:
- parametric families with synthetic examples;
- real types in the user's own catalogue files;
- placing one generates its legs, its node, and its components (switch, closure, crossing and bearers).

Phase 1's `Network` (ADR 0006) has nodes, links and `JunctionKind`, but nothing stores or edits it yet.

## Decision

### 1. A family is a definition file, `junction/1`

A family is loaded through the params package (ADR 0016) with T-171's caps. It declares:
- `kind`: one of `turnout`, `symmetrical_turnout`, `crossover`, `scissors`, `diamond`, `single_slip`,
  `double_slip`;
- `mode`;
- `gauge`;
- the geometry parameters: radius `R`, crossing ratio `1:n` (angle `α = atan(1/n)`), the lengths `a` and `b`
  along the legs from the turnout centre, and the switch length;
- for a curved turnout, the main-track radius range it may be bent to;
- for a diamond, the angle it accepts, either the family's own angle with a tolerance or a range for
  built-to-measure tram crossings;
- the bearer layout rule;
- the rail roles and their names.

Built-in families are synthetic examples, with round textbook values. Real types are the user's own files. A
crossover or a scissors family names the turnout family it is built from.

### 2. The geometry of a turnout is fixed by `R`, `α`, `a` and `b`

The diverging leg leaves the main track tangentially at the start of the turnout. It follows a circular arc of
radius `R` through the angle `α`, and then a straight to the end of the turnout.

The turnout centre is where the two legs' tangents intersect:
- it lies `t = R·tan(α/2)` past the start, along the main track;
- `a ≥ t`, and the arc starts `a − t` past the start, so `a = t` gives a turnout whose arc starts at the start;
- `b ≥ t`, so the arc ends inside the turnout;
- the main leg ends `b` past the centre;
- the diverging leg ends `b` from the centre, along the angle `α`.

A symmetrical turnout splits `α` into two arcs of `±α/2` and the same `R`.

**Curved turnouts follow the curvature-addition rule.** A turnout placed on a circular arc of radius `Rm` has a
diverging leg with curvature `κ_d(s) = κ_t(s) + κ_m`, where `κ_t` is the straight family's own curvature. It
starts tangent to the main track, and its offsets stay within millimetres of the straight family's offsets for
practical radii.

This is how turnouts are bent in practice. It also keeps the leg an exact chain of arcs and straights, which the
alignment evaluator already handles.

A leg whose resulting radius falls below the family's minimum is refused, and the refusal names the radius.

### 3. Legs are generated alignment designs, locked where the family owns them

A leg that is not a stretch of an existing track is stored as an alignment design (ADR 0015) with
`data.generated {junction, role}`. This covers:
- a turnout's diverging leg;
- a crossover's connecting leg;
- a slip route.

Its PIs inside the junction's extent are locked to the family geometry. A design beyond the end of the turnout
may continue from the generated leg.

Like derived tracks, generated legs are regenerated whenever their inputs change, and they keep their entity
ids and GUIDs.

Using alignment designs means a leg works with everything that takes a design:
- evaluation, the bands and the profile;
- LandXML export and kinematics;
- section assemblies;
- checks.

### 4. One node per junction, and the network follows the designs

Each junction is one topology node with its `JunctionKind`:
- `turnout` for simple, symmetrical and curved turnouts, and for each of a crossover's or scissors' turnouts;
- `crossing` for a diamond, including the middle of a scissors;
- `slip` for single and double slips.

The node sits at the turnout's start, or at a crossing's intersection point. It records its routes, as pairs of
link ends:
- a turnout has two routes;
- a diamond has two;
- a single slip has three;
- a double slip has four.

A slip route's geometry is a generated design that the node names. Slip routes are not links.

Links are cut from the designs at the junction nodes. The network of a mode is derived from the document's
designs and junctions on demand, and is never edited by hand. `topology.validate` runs on that derived
network.

### 5. A junction is anchored to its main track by station, and is flagged, never lost

A junction stores:
- its family hash;
- its main track and its station;
- its hand, its direction (diverging towards increasing or decreasing stations), and for a crossover or a
  diamond its second track.

After an edit of a track it depends on, the junction is solved again at the same station. The station is mapped
through the edit's span and `Δ`, as the profile and derived tracks map theirs (ADR 0015).

If the solve fails, the junction keeps its last good legs and becomes `flagged` with the reason, as a message
key and its arguments. It is never deleted silently. Examples of a failed solve:
- a transition curve now lies inside the extent of a straight-track family;
- the main radius left the family's range;
- two tracks are now too close for a crossover.

**What follows a junction command (amended 2026-12-13, T-188 integration).** `junction.place`, `junction.set`
and `junction.delete` change the legs, and everything placed on them follows in the same command, in the order
of ADR 0013 §7: the placed objects and generators, then the signals generators, then the structures
(`design_commands.follow_solved`). Their replies carry the changed spans, the corridor ranges and the live
checks, like `design.edit`. A structure on a regenerated leg is carried through the leg's span in proportion,
as a placed object is (ADR 0022). So it never falls off the leg's end.

**The tracks a junction takes (amended 2026-12-14, T-206).**
- A junction takes only designs of its family's mode. `junction.place` refuses a design of another mode with
  `junction.mode_mismatch` before it solves anything. A saved project that holds such a junction opens, and the
  junction is flagged with the same key.
- A junction may take, as its second track, a design that continues from the end of a generated leg
  (`continues`, T-187). The solver joins the leg and the continuation into one track, in the continuation's
  stations, and measures the extent along it. An extent that starts on the leg and ends on the continuation is
  one junction.
- On such a joined track, lines and arcs may change inside the extent, because the solver follows each piece.
  A transition may not. On any other track, a change of element inside the extent is refused
  (`junction.main_not_uniform`).
- The record, the preview and the leg checks split the extent at the join. Each design is then named in its
  own stations, and the mesh exclusion covers both designs.
- A main track is never joined. A continuing design chosen as the main track is measured alone (F120).

### 6. Components are generated in the main track's LRS

The solver returns the components as positions `(s, y)` in the main track's LRS (ADR 0006):
- rail lines by role: stock rail, switch blade, closure rail, crossing nose, wing rail and check rail;
- bearers, as a station, a centre offset, a length and an angle.

Meshing maps them through `lrs.frames`, so the track plane, cant and the rotation pivot apply as they do to
plain track. A slip or a diamond uses its first track's LRS.

A rail's side is found from the centre line of the track it belongs to, projected onto the main track
(amended 2026-12-13, T-188). Only the stretch inside the junction's extent is projected, plus 50 m at each end
(`junction_views._CENTRE_MARGIN_M`). Projecting a whole second track took about 25 s per crossover on the
Kralupy corridor.

Cant in a junction follows the main track. A diverging leg that curves against the main track's cant would need
reverse cant, which F98 cannot represent yet, so the solver emits a warning for it.

### 7. Placement is a pure solve, so the ghost runs at drag rate

`solve(family, placement, tracks)` is pure, and the same function serves the ghost, the commit and the
regeneration. Its budget is 5 ms for a turnout and 20 ms for a scissors, which is what a 30–60 Hz ghost needs
(D32).

## Alternatives considered

| Option | For | Against | Verdict |
|---|---|---|---|
| Legs as raw polylines, outside the alignment model | Simple to generate | No kinematics, LandXML, sections or checks on a diverging track; a second geometry model to keep | Rejected |
| A curved turnout as an offset curve (main track plus the straight turnout's lateral offsets) | Matches the straight turnout's offsets exactly | Neither an arc nor a clothoid: the evaluator, exports and the profile would all need a new element type | Rejected; curvature addition keeps exact arcs, with millimetre offset differences |
| A slip as four turnout nodes | Uses only turnout semantics | A slip is not four turnouts (shared crossings, one movable unit); degree and route checks would be wrong | Rejected; one `slip` node with a route table |
| Junctions edited as network nodes, with legs drawn by hand | Closest to railML's netelements | Legs could disagree with the family; editing a main track would leave junctions stranded | Rejected; the family owns the legs, and the network is derived |
| Placing by world point instead of station | Simpler for diamonds | A station anchor survives edits of the main track (ADR 0015); a world point does not | Station, plus the second track's intersection for diamonds |

## Consequences

- `coypu_design.junctions` (pure) holds the family schema, the solver for every kind, and the components.
  The document, the commands, the derived network and the meshing are server work. The placement tool is
  client work.
- A family file is embedded in the project by hash (ADR 0014's `definition` table), as sections are.
- F98, reverse cant, becomes visible: turnouts curving against the cant emit a warning until F98 is solved.
- Trolleybus wire switches and crossings (D38) are overhead equipment. They belong to P3.M2's systems, not to
  this framework.
