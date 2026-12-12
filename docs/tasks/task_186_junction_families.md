# T-186 — Junction families and the junction solver (backend domain)

**Milestone:** P3.M0 Junctions. **Depends on:** T-171 (params: the loader, schemas and caps), T-172/T-173
(alignment designs), T-178 Part A (derived tracks, used as a crossover's second track).
**ADRs:** 0020 (junction families), 0015 (alignment designs), 0016 (definition files), 0006 (LRS, topology).

## Context

ADR 0020 decides the model. A junction is solved from three things:
- a family (a `junction/1` definition file);
- a placement (its tracks, a station, a hand and a direction);
- the evaluated alignments of those tracks.

The solve returns three things:
- generated legs, as alignment designs;
- one topology node with its routes;
- the components in the main track's LRS.

This task is the pure domain half. Storage, commands, the derived network and meshing are T-187, and the
placement tool is T-188. Both are written against the contract below.

## Deliverables

- `backend/packages/design/src/coypu_design/junctions/`, a new subpackage. `design` stays pure: it parses text
  that the server hands it, and never opens a file. It contains:
  - `schema.py` and `junction_1.schema.json`: the `junction/1` schema, loaded through `coypu_params` with
    T-171's caps;
  - `family.py`: `JunctionFamily`, `load_family`, and the derived quantities (`alpha`, `t`, the minimum
    spacings);
  - `solve.py`: `solve`, `JunctionPlacement`, `JunctionSolution`, `GeneratedLeg`, `JunctionNode`, and the
    per-kind solvers;
  - `components.py`: rails and bearers in the main track's LRS;
  - `network.py`: `apply_junctions(network, solutions)`, which cuts links at junction nodes. Tests use it, and
    T-187 builds the derived network with it;
  - `catalogue/*.yaml`: the synthetic families listed under contract 7, as package data.
- Tests:
  - `backend/tests/test_junction_families.py`;
  - `backend/tests/test_junction_solve.py`;
  - `backend/tests/test_junction_components.py`;
  - `backend/tests/test_junction_topology.py`.
- `docs/data-contracts/junctions.md`, new: the schema, the geometry with a figure in ASCII or SVG, and the
  solution's fields.

No protocol, server, document or client change.

## Contract

1. **`load_family(text: str) -> JunctionFamily`.** It refuses a bad family with `FamilyError(key, args)`,
   where `key` is a stable message key and `args` its values (the T-163 Part B convention).
   - **Fields:**
     - `name`, `kind`, `mode`, `gauge_m`;
     - `radius_m` (R), `crossing_ratio` (n, so `α = atan(1/n)`), `a_m`, `b_m`, `switch_length_m`;
     - `bearer`: `{spacing_m, width_m, overhang_m, length_step_m, max_length_m}`;
     - `rail`: `{head_width_m, name}`;
     - for a `turnout`: optional `curved: {min_main_radius_m, min_leg_radius_m}`;
     - for a `crossover` or `scissors`: `turnout`, the name of a turnout family, which the caller resolves and
       passes in;
     - for a `diamond` or a slip: `angle: {ratio, tolerance_deg}` or `angle: {min_deg, max_deg}`, and for
       slips `slip_radius_m`;
     - `source_hash`, the SHA-256 of the text, filled by the loader.
   - **Refusals:**
     - `n ≤ 1`;
     - `R ≤ 0`;
     - `a < t` or `b < t`, where `t = R·tan(α/2)`;
     - an unknown kind;
     - a crossover without `turnout`;
     - a bearer spacing ≤ 0;
     - every T-171 cap (size, anchors, version, parameter count).
2. **`solve(family, placement, tracks, *, turnout_family=None) -> JunctionSolution`.** It is pure and
   deterministic. It raises `JunctionInfeasible(key, args)` whenever the junction cannot be placed.
   - `tracks` maps entity id to an evaluated `Alignment`, plus that track's `AlignmentDesign` when it is a
     design.
   - **`JunctionPlacement`** is a frozen dataclass:
     - `kind`;
     - `main`: an entity id;
     - `station`: an absolute station, the start of the turnout, or the crossing point of a diamond or slip;
     - `hand`: `left` or `right`, seen in the direction of travel into the diverging leg;
     - `direction`: `+1` to diverge towards increasing stations, `−1` towards decreasing;
     - `second`: an entity id or `None`, for a crossover, a scissors, a diamond or a slip.
   - **Per-kind geometry, exactly as ADR 0020 §2 describes:**
     - **Turnout.** The arc of `R` through `α` starts `a − t` past the start, then the straight runs to `b`
       past the centre.
     - **Symmetrical turnout.** Two arcs of `±α/2`.
     - **Curved turnout.** Used when the main track is a circular arc over the whole extent `[s, s + a + b]`.
       The legs' curvatures add (`κ_d = κ_t + κ_m`). Allowed only when the family declares `curved` and
       `|Rm| ≥ min_main_radius_m`. A resulting leg radius below `min_leg_radius_m` is refused, naming it.
       - A transition, or a second element inside the extent of any turnout, is refused
         (`junction.main_not_uniform`, naming the stations where it changes).
       - A straight family on a circular main track is the curved case: it is refused unless the family
         declares `curved`.
     - **Crossover between `main` and `second`.**
       - The two tracks must be parallel over the extent: their spacing may vary by no more than 1 mm. The
         spacing `d` is measured, not given.
       - Two turnouts of `turnout_family` with opposite hands. Their centres are `d / tan α` apart along the
         main track.
       - The connecting leg is one generated design: arc `R`, straight, then arc `R`, from the first start to
         the second start. Its two ends lie on the two tracks.
       - Refused when `d / sin α < 2·b` (`junction.tracks_too_close`, with the minimum spacing).
     - **Scissors.** Two crossovers of opposite direction over the same extent. The connecting legs cross
       halfway between the tracks, at the angle `2α`, which gives a `crossing` node there.
     - **Diamond.** At the intersection of `main` and `second` nearest to `station`, solved to 1e-9 m. The
       measured angle must match the family: within `tolerance_deg` of its ratio, or inside `[min_deg,
       max_deg]`. Otherwise `junction.angle_mismatch` gives the measured angle and its ratio `1:n`.
     - **Single and double slips.** A diamond plus slip routes. Each route is an arc of `slip_radius_m`,
       tangent to both tracks. A single slip has one route and a double slip has two, on opposite sides.
   - **`JunctionSolution`** (frozen) holds:
     - `legs: tuple[GeneratedLeg, ...]`;
     - `nodes: tuple[JunctionNode, ...]`;
     - `components: JunctionComponents`;
     - `extent: tuple[tuple[str, float, float], ...]`: the track id and the station range that the junction
       occupies on each track;
     - `warnings: tuple[tuple[str, tuple], ...]`: message key and arguments;
     - `family_hash`.
   - **`GeneratedLeg`** (frozen) holds:
     - `role`: `diverging`, `connecting`, `connecting_2` or `slip_route`;
     - `design: AlignmentDesign`. Its PIs reproduce the geometry exactly when evaluated. Its `locks` mark
       every PI inside the extent. Its `station_start` is 0.
     - `start` and `end`: `(track id or None, station)` for each end that lies on a track.
   - **`JunctionNode`** (frozen) holds:
     - `role`;
     - `kind: JunctionKind`: `turnout`, `crossing` or `slip`;
     - `position`: E, N and H in float64;
     - `on`: the `(track id or leg role, station)` pairs where the node cuts a design;
     - `routes`: pairs of link ends, given as `(track or leg, side)` where `side` is `before` or `after` the
       node.
   - **Determinism:** the same inputs give bit-identical outputs, and the order of `tracks` does not change
     the result.
   - **Warnings:**
     - `junction.reverse_cant`, when a leg curves against the main track's cant (F98);
     - `junction.vertical_curve_in_extent`, when a VPI curve overlaps the extent.
3. **`JunctionComponents`** (frozen). Every coordinate is `(s, y)` in the main track's LRS: `s` an absolute
   station, `y` the offset, left positive.
   - `rails: tuple[RailLine, ...]`. A `RailLine` has a role (`stock`, `switch_blade`, `closure`,
     `crossing_nose`, `wing`, `check`, `through`), a track or leg, and a polyline whose points are at most
     0.25 m apart.
   - `bearers: tuple[Bearer, ...]`. A `Bearer` has `s`, `y_centre`, `length`, `width` and `angle_rad`
     (relative to the main track's normal; 0 is perpendicular).
     - Bearers are spaced by the family's spacing from the start to the end of the switch-and-crossing
       zone, and are perpendicular to the main track.
     - Each bearer is long enough for both legs' rails plus the overhang on each side, rounded up to
       `length_step_m`, and is capped at `max_length_m`. Beyond the cap the bearers split into two
       ordinary sleepers.
   - **Crossing points:**
     - `crossing_points`: the theoretical crossing points, where two rails' gauge faces meet, solved to 1e-9 m;
     - `noses`: the points where each nose starts, a family length past each crossing point.
4. **Mapping a station through an edit.** `remap(placement, edit_span) -> JunctionPlacement` moves the anchor
   station through ADR 0015's span and `Δ` rule, the way derived tracks do. Solving again is the caller's job.
5. **`apply_junctions(network, solutions) -> Network`.**
   - **Cutting links:** cuts each link at the junction nodes, adds each leg's links, and adds each slip node's
     routes in its `Junction.properties["routes"]`.
   - **Determinism:** the same inputs give the same ids. The ids are derived from the junction and leg ids, so
     they are stable across regeneration.
   - **Validity:** `coypu_model.topology.graph.validate` returns `[]` for every kind placed on a valid network.
6. **Performance:** `solve` with components takes at most 5 ms for a turnout and at most 20 ms for a scissors
   or a double slip. Report the median of 50 runs on the Kralupy design.
7. **Catalogue.** These synthetic families, each opening with the synthetic-example comment that the section
   catalogue uses, with round values and no standard's designation:
   - **heavy rail, 1435 mm gauge:**
     - `heavy_rail_turnout_r300_1in9`, with `a = b = t`;
     - `heavy_rail_turnout_r500_1in12`, with `b > t`;
     - `heavy_rail_turnout_r190_1in7_5`, which can be curved;
     - `heavy_rail_symmetrical_r500_1in9`;
     - `heavy_rail_crossover_r300_1in9`;
     - `heavy_rail_scissors_r300_1in9`;
     - `heavy_rail_diamond_1in9`;
     - `heavy_rail_single_slip_1in9_r190`;
     - `heavy_rail_double_slip_1in9_r190`;
   - **tram:**
     - `tram_turnout_r50_1in5`, with grooved-rail names and a 1435 mm gauge;
     - `tram_turnout_r25_1in4_metre`, with a 1000 mm gauge;
     - `tram_street_crossing`, a diamond accepting 30° to 90°;
     - `tram_crossover_r50`.

## Acceptance criteria

1. **Turnout geometry.** On a straight main track, in both hands and both directions, every quantity is checked
   against its closed form:
   - the leg starts on the main track and is tangent to it (position 1e-9 m, heading 1e-12 rad);
   - its curvature is exactly `1/R` over the arc;
   - it ends at `centre + b·(cos α, sin α)` in the track's frame (1e-9 m), with the heading `α`;
   - the spacing between the legs at the end is `b·sin α`.

   The two families with `a = b = t` and `b > t` are both tested.
2. **Curved turnouts.**
   - On a main arc with `Rm = 1200 m`, for both hands, the leg's curvature equals `1/R ± 1/Rm` to 1e-12.
   - The offsets at the end lie within 5 mm of the straight family's offsets.
   - A leg radius below `min_leg_radius_m` is refused, naming the radius.
   - A transition inside the extent is refused, naming the stations.
3. **Crossovers and scissors.**
   - Both ends of the connecting leg lie on their tracks (1e-9 m), and it is tangent to them.
   - The centres are `d / tan α` apart.
   - Too close a spacing is refused, with the minimum spacing.
   - A scissors has its crossing node halfway between the tracks, at the angle `2α` (1e-12).
   - A crossover between Kralupy's derived design and its T-178 parallel track, at 4.0 m spacing on a
     straight stretch, solves.
4. **Diamonds and slips.**
   - The crossing point is the true intersection, against a bisection reference at 1e-9 m.
   - A wrong angle is refused, with the measured ratio.
   - The tram street crossing accepts 35° and refuses 25°.
   - Slip routes are tangent to both tracks with curvature `1/slip_radius` (1e-12).
   - A single slip has 3 routes and a double slip has 4.
5. **Topology.** Every kind is placed on a small synthetic network, a station loop with two tracks plus a
   crossing track. `validate` returns `[]`, and each node has the degree and routes its kind needs. The link
   ids stay the same after a re-solve with an unchanged placement.
6. **Survives a main-track edit.**
   - A turnout on the Kralupy design is solved, a PI upstream is moved by 5 m through T-172's edit, the
     placement is remapped and solved again, and the leg's start lies on the new main track (1e-9).
   - An edit that puts a transition inside the extent raises `junction.main_not_uniform` with stations.
     Nothing else raises.
7. **Components.**
   - Bearers lie on the spacing grid, never overlap, and cover both legs' rails plus the overhang.
   - The crossing points match a bisection reference (1e-9 m).
   - Every rail line is continuous, with gaps ≤ 1e-9 between its consecutive pieces.
   - The components of a turnout on a straight track equal the closed form at three stations.
8. **Families.**
   - Every catalogue file loads, its hash equals the SHA-256 of its text, and it carries the synthetic-example
     comment.
   - Hostile input is refused: each refusal in contract 1, plus a 2 MiB file and an alias bomb.
   - A metre-gauge tram turnout gives rails 1.000 m apart.
9. **Performance**, as in contract 6, measured and reported.
10. **Mutants:**
    - the leg arc started at the start instead of `a − t`;
    - the curvature-addition sign flipped;
    - the crossover centres `d / sin α` apart;
    - the diamond's angle tolerance ignored;
    - a bearer skipped;
    - the slip route count off by one.

    Each must be killed by a named test.

## Out of scope

- Storage, commands, meshing and the derived network in the document (T-187).
- The placement tool and the 3D view (T-188).
- Reverse cant (F98).
- Road intersections.
- Trolleybus wire switches (P3.M2).
- Junction kinematics: running through a slip route.
