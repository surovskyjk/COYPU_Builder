# ADR 0018 — Sections, corridors and earthworks

Status: accepted (2026-12-10). It follows the Phase 2 definition's D4, D11, D21, D38 and I6. Tasks T-179
(the backend) and T-180 (the client) carry it out, and T-178's derived tracks are its targets.

## Context

Phase 1 computes earthworks from one fixed formation template (`docs/data-contracts/earthworks.md`):
- it is level across, ignores cant, and is symmetric;
- it has one cut slope and one fill slope;
- it finds daylight by walking samples.

D21 asks for section assemblies that the user edits, both as text and in the app. D38 asks for a catalogue per
mode: heavy rail, tram, trolleybus and roads. P2.M3's exit asks for a double track whose change of section and
correct cant show in 3D, in cross-section and in the volumes.

Assemblies are a long-lived format: projects embed them (ADR 0014), and rule packs and drawings will read
their codes. The format is decided here, before P2.M3.

## Options compared

| Criterion | Fixed parametric templates per mode | Script-driven components | Declarative components with codes and expressions |
|---|---|---|---|
| Cover tram, trolleybus, roads and double track | one template each, by code change | yes | yes |
| User-editable as text and in forms (D5) | parameters only | text only, and unsafe | yes (ADR 0016) |
| Runs no user code | yes | no | yes |
| Downstream use by checks, drawings, IFC | ad hoc | ad hoc | by point and link codes |
| Cost now | low | high | medium |

## Decision

1. **A section is a definition file, `section/1`** (ADR 0016). It holds parameters, components, an optional
   daylight component per side, and optional targets.
   - **A component** has a side (`left`, `right` or `both`, mirrored), an attach point (`axis` or a code of an
     earlier component), a plane, points and links.
   - **The plane** is `track` for parts that roll with cant (ballast bed, sleepers, rails), or `level` for
     parts that stay level or follow their own crossfall (formation, ditches, slopes).
   - **Points** are offsets `(dx, dy)`, given as expressions, with optional codes. **Links** join points and
     carry codes such as `top`, `formation`, `ballast` and `slope`.
   - **Codes are the contract.** Surfaces, volumes, checks, drawings and the IFC mapping read codes, never
     component names.
2. **Cant applies in one place.**
   - `track`-plane components are rotated by `lrs.frames`' roll about the track plane's pivot (ADR 0006).
   - `level` components are not rotated.
   - No section code computes a roll of its own.
3. **Daylight** closes each side:
   - a cut rule: an optional ditch, then a cut slope to the ground;
   - a fill rule: a fill slope, with optional berms;
   - a maximum reach. A side that does not reach the ground within it is reported **open**, not as an error,
     and its volume is computed to the reach.
   - **Per side, benches and toe ditches (amended 2026-12-22, T-257).** The daylight may hold a `left` and a
     `right` block, each with its own cut and fill rule; a side without one uses the shared rule, and the
     start code, reach, sampling and topsoil stay shared. A cut may be benched (`bench_every_m`,
     `bench_width`, optional `bench_slope`): its benches are coded `berm`, as a fill's berms are. A fill may
     have a toe ditch beyond its toe, coded `ditch`, whose area joins the section's cut and fill. The built-in
     sections give their slopes, ditch, berms and topsoil as parameters, so the parameter form and a region's
     overrides edit them; their geometry is unchanged, proven against copies of the earlier files.
4. **Targets.** A component offset may follow another alignment (`target: <role>`). The role is bound when the
   section is assigned, for example `other_track` to a derived parallel track (T-178). The offset is taken at
   the target's projected station, never at the reference station.
   - **Double track (amended 2026-12-22, T-261).** A section may name its other track, `other_track:
     {target, side, spacing}`: the role it follows, the side it lies on, and the length parameter that is
     its spacing. On the right the section is mirrored, every component's `left` and `right` swapped, so one
     file serves either side. The swept section takes `spacing` from the bound track's real offset at each
     station, so every parameter that depends on it follows the real track. The declared spacing is no
     longer the geometry but a check: `earthworks.double_track` warns where the real offset and the
     declared one differ by more than 5 mm, with the run's stations. A design bound only as another's other
     track has no regions of its own; the earthworks and drainage checks report it under the design that
     owns the regions, named, and only when that design has no build.
   - **Point and level targets (amended 2026-12-22, T-260).** A point may also aim at a line by name:
     - `target_offset: {to, side, min?, max?}`. Its `dx` becomes the horizontal distance to the line on
       `side`, clamped by `min` and `max`.
     - `target_level: {to}`. Its `dy` becomes the line's level minus the attach point's level.
     - **What a name is bound to.** A region binds each name to an alignment, or to a polyline source:
       a DXF base map's polylines, or a GeoJSON or shapefile layer's lines. A line without levels serves
       only `target_offset`.
     - **A missing target.** Where a line is missing, the point keeps its untargeted value, and its section
       carries flag 64. `corridor.build` reports each station range once, as the note
       `section.target_missing`.
   - **A slope that ends on a link (amended 2026-12-23, T-303).** `extend_to: {component, link}` on a point
     runs its line on to a link of an earlier component: the ballast, tilted with the track, ends on the
     formation, which stays level.
   - **The formation widens with the cant (amended 2026-12-26, T-317).** `moves_with: {component, point}` moves
     a point outwards by as much as the cant moved the other one: the formation's edge follows the ballast's
     toe, so the path beside the track keeps its straight-track width. It never narrows the formation. The two
     tracks of a double section meet at one shared point.
   - **Shapes that change along the track (amended 2026-12-26, T-320).**
     - **Values.** A region may give a parameter as a table over stations (`parameter_profiles`), linear between its
       points. It is a value of the region, not of the section file, so one file serves many places. The points move with
       the ground when the alignment is edited.
     - **Steps.** A section file may spread a step that comes from the track's own geometry over a length (`ease`). The
       ramp lies outside the stretch that asks for the larger value.
     - **Many stations at once.** Expressions are evaluated for a whole block of stations in arrays, equal to the bit to
       one station alone. This is what makes a value of its own at every station affordable.
     - **One bed or two, wider and raised beds** are written in the section files with ordinary parameters. The
       evaluator got three general rules for it and knows nothing of ballast: `tilt` (how far a line turns with the
       cant), `falls_to` (a line that runs down to another point's level) and `ends_at` (a component cut where it
       meets another). A cut leaves closed links and never removes a key, so surfaces join across a shape's change.
     - Rejected: a component of its own kind for a ballast bed, which would put a rail-only rule into the generic
       evaluator; and separate regions for each shape, which gives a user ten regions for one curve.
   - **Daylight surface (amended 2026-12-22, T-260).** A region's `daylight_surface` names the ground that
     its daylight meets:
     - `stack`, the default, is the terrain stack as before;
     - a terrain source id is that source alone;
     - a design id is that design's built corridor surface (`top`).
     - **No data.** Where the named surface holds no data, the side is open as before, and
       `corridor.section` notes `section.no_surface_data`. A design that is not built yet holds no data.
5. **Regions.**
   - **What a region holds.** A design holds `section_regions`, each with a station range, a section by
     hash, bindings and parameter overrides.
   - **Transitions.** A region may name a transition length, over which numeric parameters vary linearly
     from the previous region's values. A component that exists on only one side of a transition is a
     refusal: the user inserts an explicit region instead.
6. **The corridor sweep** evaluates the section at every spacing station (1 m by default) and at every key
   station: element and region boundaries, the ends of vertical curves and of cant ramps.
   - **Adaptive spacing (amended 2026-12-14, T-205).** The server's build spaces sections by what
     changes: at most 1 m (or the requested spacing, if finer) where the curvature, the cant, the
     section or a structure boundary changes, and in transitions; up to 5 m where nothing changes and
     the ground's cross slope is uniform. Every key station keeps a section at its exact station.
     - Against the 1 m build, the cut and fill per 100 m bin differ by at most 0.5 % of the bin, or of
       1 % of the largest bin when the bin is smaller than that. The daylight lines differ by at most
       0.05 m in plan.
     - `corridor.build {uniform: true}` keeps the 1 m build. The library's `sweep()` defaults to it,
       for the golden tests.
   - **Surfaces** are triangulated by link code between consecutive sections, and served as mesh chunks like
     the track mesh.
   - **`top` is finished ground (I6).** It becomes an analysis surface beside the terrain.
   - **Volumes** are cut and fill by average end area between consecutive sections, per region and in total.
     In a curve an area counts along the path of its centroid (T-309).
     The prismoidal correction and a TIN-to-TIN check are later refinements. They are reported, and they do
     not replace average end area in the MVP.
   - **The sweep is a background job** (ADR 0013 §8), stamped with the revision. An edit rebuilds only the
     sections in its span (§7).
   - **Chunk keys through an edit (amended 2026-12-14, T-205).** A chunk that lies wholly before or after
     the edit's span keeps its key and its mesh, and the client does not fetch it again. A chunk the
     span touches is rebuilt with a new key. After the rebuild, a chunk longer than 2 ×
     `chunk_length_m` is split, and one shorter than 0.5 × is merged with its neighbour.
     - Keys are not saved. A reopened project builds fresh keys, and two equal documents give equal
       keys.
     - The client fetches the chunks a build names. It fetches the whole corridor again only when the
       build lists a key that it neither holds nor names.
7. **The packages.**
   - Evaluation, the sweep, surfaces and volumes live in `coypu_design`, which is pure: it parses text that it
     is handed.
   - The built-in sections are package data of `coypu_design`. The server reads them and hands them over.
   - Projects embed every section they use, by hash, in the `definition` table (ADR 0014).
8. **Catalogues per mode (D38).** These are built in:
   - `heavy_rail_ballasted_single` and `heavy_rail_ballasted_double`;
   - `tram_embedded` and `tram_grass`;
   - `trolleybus_road`.

   Their dimensions are generic textbook values, documented in the files. No operator standard is named,
   and national catalogues are user data.
9. **Phase 1 compatibility.** A `section/1` file reproduces Phase 1's template. On a design with regions,
   `alignment.ground_profile` takes its cut and fill from the corridor when one is built, and says so in a
   `basis` field (`template` or `corridor`).
10. **Station variables and a broken fill (amended 2026-12-22, T-262).**
    - A section's expressions may read `cant_side`, `curve_side` and `cant_m`, the evaluated station's cant
      side, curve hand and signed cant, and since T-320 `curve_radius` and the other track's two (`data-contracts/sections.md`). They come from `lrs.frames`, the one
      place the cant's roll is applied, so a section reads the same side the track plane tilts to. They are 0
      without a station.
    - A section that reads none of them is resolved once per region, as before, so every built-in section and
      every golden file is unchanged. One that reads them is resolved per distinct set of values; the sweep's
      reuse compares them in the frame fingerprint, and its quiet test needs no change, as they change only at
      stations it keeps already.
    - A parameter cannot take one of the names, so a file never shadows them.
    - A fill rule may have a break (`break_height`, `lower_slope`) instead of berms: two `slope` links, each
      driven by its own slope and the break height, so a pick on either edits the right parameter.

## Consequences

- Phase 1's earthworks become one section among others, proven equal on Kralupy.
- The client draws sections, surfaces and volumes. It computes none of them (ADR 0001).
- Junction families (Phase 3) will attach to corridors by the same codes. Structures will cut through them,
  and that is Phase 3's ADR.
- A graphical component editor is not part of the MVP: components are edited as text, and parameters in a
  form.
